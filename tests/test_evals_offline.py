"""Offline test of the eval runner, with fake Claude and a fake embedder."""

import json
import re
import sys

import northwind_agent.agent as agent_module
import run_evals
from tests.test_agent_offline import HashEmbedder


def test_full_eval_run(tmp_path, monkeypatch):
    def fake_factory(settings, model=None, max_tokens=1000):
        def call(system, user, schema):
            usage = {"input_tokens": 1000, "output_tokens": 50}
            if "verdict" in schema["properties"]:  # the judge
                return {"verdict": "correct", "explanation": "ok"}, usage
            ids = re.findall(r'<source id="(kb-\d+)"', user)
            question = user.rsplit("Question from a sales rep:", 1)[1]
            unsure = any(w in question for w in ("NetSuite", "offline", "uptime"))
            return {"answer": "An answer.", "source_ids": ids[:1], "confidence": 0.4 if unsure else 0.95,
                    "sources_cover_question": not unsure, "sources_conflict": False,
                    "reason_if_unsure": ""}, usage
        return call

    monkeypatch.setattr(agent_module, "FastEmbedEmbedder", lambda name: HashEmbedder())
    monkeypatch.setattr(agent_module, "claude_llm", fake_factory)
    monkeypatch.setattr(run_evals, "claude_llm", fake_factory)
    monkeypatch.setattr(run_evals, "RESULTS_DIR", tmp_path / "eval_results")
    for key in ("NOTION_TOKEN", "NOTION_LOG_DB_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("KB_SOURCE", "yaml")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("RETRIEVAL_THRESHOLD", "0.0")
    monkeypatch.setattr(sys, "argv", ["run_evals.py", "--workers", "2"])

    run_evals.main()

    run_dir = next((tmp_path / "eval_results").iterdir())
    summary = json.loads((run_dir / "summary.json").read_text())
    assert summary["n"] == 50
    assert summary["correctly_escalated"] == 3          # NetSuite, offline, uptime
    assert summary["missed_escalation"] == 7            # the fake doesn't spot conflicts
    assert summary["correct"] == 40
    assert summary["accuracy"] == round(43 / 50, 3)
    assert summary["escalation_recall"] == 0.3
    assert summary["avg_cost"] > 0 and summary["judge_cost"] > 0
    assert "q41" in (run_dir / "report.md").read_text()  # missed escalation is listed
    assert len((run_dir / "results.csv").read_text().splitlines()) == 51
    assert not (tmp_path / "data" / "answers_log.jsonl").exists()  # evals don't pollute the log
