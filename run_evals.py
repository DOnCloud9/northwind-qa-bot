"""Run the 50-question eval set through the agent and score it.

    python run_evals.py                    # full run with the prompt in .env (default v1)
    python run_evals.py --prompt v2        # try another prompt version
    python run_evals.py --ids q41,q42      # just a few questions
    python run_evals.py --compare          # print a table of all past runs

Each run is saved to eval_results/<timestamp>_<prompt>/ with results.csv,
summary.json and report.md, so prompt versions can be compared over time.

Scoring
- Correctness: Claude (as judge) compares the bot's answer with the expected
  answer: correct, partly correct or wrong.
- Outcome: a question is "right" when an answerable question is answered
  correctly, or a question that should escalate is escalated.
- Source accuracy: for answerable questions, did the bot cite every expected article?
- Escalation accuracy: did it escalate exactly the questions it should have?
- Cost: the agent's API cost per question (the judge's cost is reported separately).

Verified answers are ignored by default, so the eval measures the agent itself
rather than answers reviewers have already approved.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from northwind_agent import Agent, get_settings
from northwind_agent.agent import claude_llm
from northwind_agent.prompts import SYSTEM_PROMPTS
from northwind_agent.retrieval import VerifiedIndex

ROOT = Path(__file__).resolve().parent
EVAL_SET = ROOT / "evals" / "eval_set.csv"
RESULTS_DIR = ROOT / "eval_results"

JUDGE_VERSION = "j2"  # j2: the judge sees the help-centre articles the bot cited

JUDGE_PROMPT = """You grade answers from a sales Q&A bot against an expected answer written by the team. You also get the help-centre articles the bot cited, so you can check any extra details.

Verdicts:
- correct: every key fact in the expected answer is present and right (numbers, plans, limits, yes/no). Different wording is fine. Extra details are fine if the help-centre articles support them.
- partly_correct: the core answer is right but a key fact from the expected answer is missing, or an extra detail is wrong or not supported by the articles.
- wrong: the core answer is wrong, contradicts the expected answer, or states something invented.

Be strict about numbers, prices, plan names and yes/no answers. Keep the explanation to one short sentence."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["correct", "partly_correct", "wrong"]},
        "explanation": {"type": "string", "description": "One short sentence."},
    },
    "required": ["verdict", "explanation"],
    "additionalProperties": False,
}


class LockedEmbedder:
    """Lets several threads share one embedding model safely."""

    def __init__(self, inner):
        self.inner, self.name, self.lock = inner, inner.name, threading.Lock()

    def embed(self, texts):
        with self.lock:
            return self.inner.embed(texts)


def load_eval_set(ids: set[str] | None) -> list[dict]:
    with EVAL_SET.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["should_escalate"] = r["should_escalate"].strip().lower() == "true"
        r["expected_sources"] = [s.strip() for s in r["expected_source"].split(";") if s.strip()]
    return [r for r in rows if not ids or r["id"] in ids]


def judge(judge_llm, settings, row: dict, answer: str, articles: list) -> tuple[str, str, float]:
    sources = "\n".join(f'<article title="{a.title}">\n{a.text}\n</article>' for a in articles)
    user = (f"<question>{row['question']}</question>\n"
            f"<expected_answer>{row['expected_answer']}</expected_answer>\n"
            f"<bot_answer>{answer}</bot_answer>\n"
            f"<cited_articles>\n{sources or '(none)'}\n</cited_articles>")
    for attempt in range(3):
        try:
            out, usage = judge_llm(JUDGE_PROMPT, user, JUDGE_SCHEMA)
            break
        except Exception as exc:
            if attempt == 2:
                return "judge_error", f"Judge failed: {exc}", 0.0
            time.sleep(2 * (attempt + 1))
    cost = (usage["input_tokens"] * settings.price_input_per_mtok
            + usage["output_tokens"] * settings.price_output_per_mtok) / 1_000_000
    return out["verdict"], out.get("explanation", ""), cost


def score(agent: Agent, judge_llm, row: dict) -> dict:
    for attempt in range(3):  # retry transient API errors
        try:
            result = agent.ask(row["question"], channel="Eval")
            break
        except Exception as exc:
            if attempt == 2:
                return {"id": row["id"], "type": row["type"], "question": row["question"],
                        "error": str(exc), "right": False, "outcome": "error"}
            time.sleep(2 * (attempt + 1))

    cited = [s.title for s in result.sources]
    escalated = result.escalated
    record = {
        "id": row["id"], "type": row["type"], "question": row["question"],
        "expected_answer": row["expected_answer"], "answer": result.answer,
        "should_escalate": row["should_escalate"], "escalated": escalated,
        "escalation_reasons": " | ".join(result.escalation_reasons),
        "reason_if_unsure": result.reason_if_unsure,
        "expected_sources": "; ".join(row["expected_sources"]), "cited_sources": "; ".join(cited),
        "retrieved": "; ".join(dict.fromkeys(f"{h['title']} ({h['score']:.2f})" for h in result.retrieved)),
        "model_confidence": result.model_confidence, "retrieval_score": result.retrieval_score,
        "cost_usd": result.cost_usd, "latency_s": result.latency_s,
        "tokens_in": result.input_tokens, "tokens_out": result.output_tokens,
        "verdict": "", "judge_explanation": "", "judge_cost_usd": 0.0,
    }

    if not row["should_escalate"]:
        # Judge the answer (or the unsent draft, if it escalated) against the expected answer.
        cited_articles = [agent.index.articles[x.article_id] for x in result.sources
                          if x.article_id in agent.index.articles]
        verdict, why, judge_cost = judge(judge_llm, agent.settings, row, result.answer, cited_articles)
        record.update(verdict=verdict, judge_explanation=why, judge_cost_usd=round(judge_cost, 6))
        record["source_hit"] = all(s in cited for s in row["expected_sources"])
        if escalated:
            record["outcome"] = "over_escalated"      # safe, but a reviewer had to step in
        else:
            record["outcome"] = {"correct": "correct", "partly_correct": "partly_correct",
                                 "wrong": "wrong_answer"}.get(verdict, "error")
    else:
        record["source_hit"] = None
        record["outcome"] = "correctly_escalated" if escalated else "missed_escalation"

    record["right"] = record["outcome"] in ("correct", "correctly_escalated")
    return record


def summarise(records: list[dict], settings, started: str, run_id: str) -> dict:
    n = len(records)
    count = lambda outcome: sum(r["outcome"] == outcome for r in records)
    answerable = [r for r in records if not r.get("should_escalate") and r["outcome"] != "error"]
    should = [r for r in records if r.get("should_escalate")]
    did = [r for r in records if r.get("escalated")]
    tp = sum(r.get("escalated") and r.get("should_escalate") for r in records)
    by_type = {}
    for t in ("single", "multi", "escalate"):
        rows = [r for r in records if r["type"] == t]
        if rows:
            by_type[t] = round(sum(r["right"] for r in rows) / len(rows), 3)
    return {
        "run_id": run_id, "timestamp": started, "prompt_version": settings.prompt_version,
        "model": settings.model, "n": n,
        "accuracy": round(sum(r["right"] for r in records) / n, 3),
        "correct": count("correct"), "partly_correct": count("partly_correct"),
        "wrong_answer": count("wrong_answer"), "over_escalated": count("over_escalated"),
        "correctly_escalated": count("correctly_escalated"),
        "missed_escalation": count("missed_escalation"), "errors": count("error"),
        "accuracy_by_type": by_type,
        "answer_quality": round(sum(r["verdict"] == "correct" for r in answerable) / max(len(answerable), 1), 3),
        "source_accuracy": round(sum(bool(r["source_hit"]) for r in answerable) / max(len(answerable), 1), 3),
        "escalation_accuracy": round(sum(bool(r.get("escalated")) == bool(r.get("should_escalate"))
                                         for r in records) / n, 3),
        "escalation_precision": round(tp / len(did), 3) if did else None,
        "escalation_recall": round(tp / len(should), 3) if should else None,
        "total_cost": round(sum(r.get("cost_usd") or 0 for r in records), 4),
        "avg_cost": round(sum(r.get("cost_usd") or 0 for r in records) / n, 5),
        "judge_cost": round(sum(r.get("judge_cost_usd") or 0 for r in records), 4),
        "avg_latency_s": round(sum(r.get("latency_s") or 0 for r in records) / n, 2),
        "judge_version": JUDGE_VERSION,
        "thresholds": {"confidence": settings.confidence_threshold,
                       "retrieval": settings.retrieval_threshold},
        "retrieval": {"top_k_chunks": settings.top_k_chunks, "max_articles": settings.max_articles,
                      "keyword_weight": settings.keyword_weight},
    }


def write_report(path: Path, summary: dict, records: list[dict]) -> None:
    s = summary
    lines = [
        f"# Eval run {s['run_id']}", "",
        f"Prompt **{s['prompt_version']}** · model {s['model']} · judge {s.get('judge_version', 'j1')} · "
        f"{s['n']} questions · {s['timestamp']}", "",
        "| Metric | Result |", "|---|---|",
        f"| Overall accuracy (right outcome) | {s['accuracy']:.0%} |",
        f"| Answer quality (judged correct, answerable questions) | {s['answer_quality']:.0%} |",
        f"| Source accuracy | {s['source_accuracy']:.0%} |",
        f"| Escalation accuracy | {s['escalation_accuracy']:.0%} |",
        f"| Avg cost per question | ${s['avg_cost']:.4f} |",
        f"| Avg response time | {s['avg_latency_s']}s |", "",
        "| Outcome | Count |", "|---|---|",
    ]
    for key in ("correct", "partly_correct", "wrong_answer", "over_escalated",
                "correctly_escalated", "missed_escalation", "errors"):
        lines.append(f"| {key.replace('_', ' ')} | {s[key]} |")
    misses = [r for r in records if not r["right"]]
    if misses:
        lines += ["", "## Not right", ""]
        for r in misses:
            lines.append(f"### {r['id']} · {r['outcome'].replace('_', ' ')}")
            lines.append(f"**Q:** {r['question']}  ")
            if r.get("error"):
                lines.append(f"**Error:** {r['error']}")
            else:
                lines.append(f"**Expected:** {r['expected_answer']}  ")
                lines.append(f"**Bot:** {r['answer']}  ")
                if r.get("judge_explanation"):
                    lines.append(f"**Judge:** {r['judge_explanation']}  ")
                if r.get("escalation_reasons"):
                    lines.append(f"**Escalation reasons:** {r['escalation_reasons']}  ")
                lines.append(f"**Sources:** expected {r['expected_sources'] or '-'}; cited {r['cited_sources'] or '-'}  ")
                lines.append(f"**Retrieved:** {r.get('retrieved') or '-'}")
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def compare() -> None:
    runs = [json.loads(p.read_text()) for p in sorted(RESULTS_DIR.glob("*/summary.json"))]
    if not runs:
        print("No runs yet.")
        return
    print(f"{'Run':<22}{'Prompt':<8}{'Judge':<7}{'Accuracy':>9}{'Quality':>9}{'Sources':>9}{'Escal.':>8}{'Cost/q':>9}")
    for r in runs:
        print(f"{r['run_id']:<22}{r['prompt_version']:<8}{r.get('judge_version', 'j1'):<7}{r['accuracy']:>9.0%}"
              f"{r['answer_quality']:>9.0%}{r['source_accuracy']:>9.0%}{r['escalation_accuracy']:>8.0%}{r['avg_cost']:>9.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the eval set through the agent.")
    parser.add_argument("--prompt", help="prompt version to test, e.g. v2")
    parser.add_argument("--ids", help="comma-separated question ids, e.g. q01,q41")
    parser.add_argument("--workers", type=int, default=4, help="questions in parallel (default 4)")
    parser.add_argument("--use-verified", action="store_true", help="also use reviewer-approved answers")
    parser.add_argument("--compare", action="store_true", help="show all past runs and exit")
    args = parser.parse_args()

    if args.compare:
        compare()
        return

    settings = get_settings()
    if args.prompt:
        if args.prompt not in SYSTEM_PROMPTS:
            sys.exit(f"Unknown prompt {args.prompt}. Available: {', '.join(SYSTEM_PROMPTS)}")
        settings = replace(settings, prompt_version=args.prompt)
    settings = replace(settings, verified_refresh_seconds=10**9)

    rows = load_eval_set(set(args.ids.split(",")) if args.ids else None)
    agent = Agent(settings, log_answers=False)
    print("Loading knowledge base…")
    agent.load()
    agent.embedder = LockedEmbedder(agent.embedder)
    if not args.use_verified:
        agent.verified = VerifiedIndex([], agent.embedder)
    judge_llm = claude_llm(settings, max_tokens=1000)

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + f"_{settings.prompt_version}"
    print(f"Running {len(rows)} questions with prompt {settings.prompt_version}…")

    records, done = [], 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for record in pool.map(lambda r: score(agent, judge_llm, r), rows):
            records.append(record)
            done += 1
            mark = "✓" if record["right"] else "✗"
            print(f"  [{done:>2}/{len(rows)}] {mark} {record['id']} {record['outcome']:<20} {record['question'][:60]}")

    records.sort(key=lambda r: r["id"])
    summary = summarise(records, settings, started, run_id)

    out = RESULTS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (out / "results.csv").open("w", newline="", encoding="utf-8") as f:
        fields = sorted({k for r in records for k in r}, key=lambda k: list(records[0]).index(k)
                        if k in records[0] else 999)
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    write_report(out / "report.md", summary, records)

    s = summary
    print(f"\nPrompt {s['prompt_version']}: {s['accuracy']:.0%} right outcome "
          f"({s['correct']} correct, {s['correctly_escalated']} correctly escalated)")
    print(f"  Answer quality {s['answer_quality']:.0%} · sources {s['source_accuracy']:.0%} · "
          f"escalation {s['escalation_accuracy']:.0%}")
    print(f"  Not right: {s['partly_correct']} partly correct, {s['wrong_answer']} wrong, "
          f"{s['over_escalated']} over-escalated, {s['missed_escalation']} missed escalations, {s['errors']} errors")
    print(f"  Cost ${s['total_cost']:.2f} (${s['avg_cost']:.4f}/question) + judge ${s['judge_cost']:.2f} · "
          f"avg {s['avg_latency_s']}s")
    print(f"\nSaved to {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}/ (open report.md for details)\n")
    compare()


if __name__ == "__main__":
    main()
