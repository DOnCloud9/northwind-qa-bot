"""The agent: the same five steps for every question.

1. Check verified answers first (embedding similarity >= VERIFIED_THRESHOLD).
2. Retrieve the most relevant chunks from the knowledge base.
3. Ask Claude for a structured answer, grounded only in those sources.
4. Decide: answer, or escalate to a human reviewer. Two signals, not one:
   the model's own confidence AND retrieval strength (best chunk similarity).
5. Learn: approved answers are saved to Notion "Verified answers" (step 3 wires
   this to Slack; save_verified_answer() works already).
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Callable

from . import knowledge
from .config import Settings, get_settings
from .knowledge import KnowledgeBase
from .prompts import (ANSWER_SCHEMA, SAME_QUESTION_PROMPT, SAME_QUESTION_SCHEMA, SYSTEM_PROMPTS,
                      build_same_question_message, build_user_message)
from .retrieval import ArticleIndex, Embedder, FastEmbedEmbedder, Hit, VerifiedIndex

# An LLM call: (system prompt, user message, JSON schema) -> (parsed JSON dict, usage dict)
LLMCall = Callable[[str, str, dict], tuple[dict, dict]]


@dataclass
class Source:
    article_id: str
    title: str
    url: str


@dataclass
class AgentResult:
    question: str
    answer: str
    status: str                 # "verified" | "answered" | "escalated"
    confidence_label: str       # "Verified" | "High" | "Medium" | "Low"
    sources: list[Source] = field(default_factory=list)
    model_confidence: float | None = None
    retrieval_score: float | None = None
    verified_score: float | None = None
    escalation_reasons: list[str] = field(default_factory=list)
    reason_if_unsure: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    model: str = ""
    prompt_version: str = ""
    retrieved: list[dict] = field(default_factory=list)  # for debugging and evals
    channel: str = ""            # "Slack" | "Web chat" | "CLI" | "Eval"
    timestamp: str = ""

    @property
    def escalated(self) -> bool:
        return self.status == "escalated"

    def to_dict(self) -> dict:
        return asdict(self)


def claude_llm(settings: Settings, model: str | None = None, max_tokens: int = 1000) -> LLMCall:
    import anthropic

    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set in .env")
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    def call(system: str, user: str, schema: dict) -> tuple[dict, dict]:
        response = client.messages.create(
            model=model or settings.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": schema}},
        )
        if response.stop_reason == "max_tokens":
            raise RuntimeError(f"Claude's reply was cut off at max_tokens={max_tokens}")
        text = next(b.text for b in response.content if b.type == "text")
        usage = {"input_tokens": response.usage.input_tokens,
                 "output_tokens": response.usage.output_tokens}
        return json.loads(text), usage

    return call


class Agent:
    def __init__(self, settings: Settings | None = None, embedder: Embedder | None = None,
                 llm: LLMCall | None = None, judge: LLMCall | None = None, log_answers: bool = True):
        self.settings = settings or get_settings()
        self.embedder = embedder or FastEmbedEmbedder(self.settings.embedding_model)
        self._llm = llm
        self._judge = judge
        self.log_answers = log_answers
        self.index: ArticleIndex | None = None
        self.verified: VerifiedIndex | None = None
        self._verified_loaded_at = 0.0
        self._log_lock = threading.Lock()
        self._log_pool = ThreadPoolExecutor(max_workers=1)  # Notion logging off the hot path

    # ---------- knowledge base ----------

    def load(self, refresh: bool = False) -> None:
        """Load the article index from cache, or sync from Notion and rebuild it."""
        s = self.settings
        if not refresh:
            self.index = ArticleIndex.load(s.data_dir, self.embedder.name)
        if self.index is None:
            self.refresh_knowledge_base()
        self.refresh_verified()

    def refresh_knowledge_base(self) -> int:
        """Sync articles from Notion (or the local YAML) and rebuild the index."""
        s = self.settings
        if s.kb_source == "notion":
            kb = knowledge.fetch_articles_from_notion(s)
        else:
            kb = knowledge.load_articles_from_yaml()
        self.index = ArticleIndex.build(kb, self.embedder)
        self.index.save(s.data_dir, self.embedder.name)
        return len(kb.articles)

    def refresh_verified(self) -> int:
        answers = knowledge.fetch_verified_answers(self.settings)
        self.verified = VerifiedIndex(answers, self.embedder)
        self._verified_loaded_at = time.monotonic()
        return len(answers)

    def save_verified_answer(self, question: str, answer: str, sources: list[Source] | str = "",
                             **kwargs) -> str:
        """Write a reviewed answer to Notion and make it available immediately."""
        if not isinstance(sources, str):
            sources = "\n".join(f"{src.title}: {src.url}" for src in sources)
        url = knowledge.save_verified_answer(self.settings, question=question, answer=answer,
                                             sources=sources, **kwargs)
        self.refresh_verified()
        return url

    @property
    def judge(self) -> LLMCall:
        if self._judge is None:
            self._judge = claude_llm(self.settings, model=self.settings.judge_model, max_tokens=50)
        return self._judge

    def is_same_question(self, question: str, match) -> tuple[bool, float]:
        """Ask a small model whether a verified answer fits a reworded question. Returns (same, cost)."""
        s = self.settings
        out, usage = self.judge(SAME_QUESTION_PROMPT,
                                build_same_question_message(question, match.question, match.answer),
                                SAME_QUESTION_SCHEMA)
        cost = (usage["input_tokens"] * s.judge_price_input_per_mtok
                + usage["output_tokens"] * s.judge_price_output_per_mtok) / 1_000_000
        return bool(out.get("same_question")), cost

    @property
    def llm(self) -> LLMCall:
        if self._llm is None:
            self._llm = claude_llm(self.settings)
        return self._llm

    # ---------- answering ----------

    def ask(self, question: str, channel: str = "CLI") -> AgentResult:
        start = time.monotonic()
        s = self.settings
        if self.index is None:
            self.load()
        if time.monotonic() - self._verified_loaded_at > s.verified_refresh_seconds:
            try:
                self.refresh_verified()  # pick up approvals made by other processes
            except Exception as exc:  # Notion hiccup: keep the old list rather than fail
                print(f"[agent] Could not refresh verified answers: {exc}")

        question = question.strip()
        query_vector = self.embedder.embed([question])[0]

        # Step 1: verified answers first. A close match is reused straight away;
        # a looser match (reworded question) is checked by a small, cheap model.
        match, verified_score = self.verified.best_match(query_vector)
        use_verified, judge_cost = False, 0.0
        if match and verified_score >= s.verified_threshold:
            use_verified = True
        elif match and verified_score >= s.verified_candidate_threshold:
            try:
                use_verified, judge_cost = self.is_same_question(question, match)
            except Exception as exc:  # if the check fails, fall through to a normal answer
                print(f"[agent] Same-question check failed: {exc}")
        if use_verified:
            sources = [Source("verified", "Verified answers", match.url)] if match.url else []
            result = AgentResult(
                question=question, answer=match.answer, status="verified",
                confidence_label="Verified", sources=sources, verified_score=verified_score,
                cost_usd=round(judge_cost, 6), model=s.model, prompt_version=s.prompt_version,
            )
            return self._finish(result, start, channel)

        # Step 2: retrieve chunks, then expand to whole parent articles
        hits = self.index.search(query_vector, s.top_k_chunks, query=question,
                                 keyword_weight=s.keyword_weight)
        retrieval_score = max((h.score for h in hits), default=0.0)
        articles = self._parent_articles(hits)

        # Step 3: structured answer from Claude
        system = SYSTEM_PROMPTS[s.prompt_version]
        output, usage = self.llm(system, build_user_message(question, articles), ANSWER_SCHEMA)
        model_conf = min(max(float(output.get("confidence", 0.0)), 0.0), 1.0)
        provided = {a.id: a for a in articles}
        cited = [provided[i] for i in output.get("source_ids", []) if i in provided]
        sources = [Source(a.id, a.title, a.url) for a in cited]

        # Step 4: decide, using two signals
        reasons = []
        if not cited:
            reasons.append("No source was cited")
        if output.get("sources_cover_question") is False:
            reasons.append("The sources don't fully cover the question")
        if output.get("sources_conflict"):
            reasons.append("The sources disagree")
        if model_conf < s.confidence_threshold:
            reasons.append(f"Model confidence {model_conf:.2f} is below {s.confidence_threshold:.2f}")
        if retrieval_score < s.retrieval_threshold:
            reasons.append(f"Best source match {retrieval_score:.2f} is below {s.retrieval_threshold:.2f}")

        if reasons:
            status, label = "escalated", "Low"
        elif model_conf >= s.high_confidence and retrieval_score >= s.high_retrieval:
            status, label = "answered", "High"
        else:
            status, label = "answered", "Medium"

        cost = judge_cost + (usage["input_tokens"] * s.price_input_per_mtok
                             + usage["output_tokens"] * s.price_output_per_mtok) / 1_000_000
        result = AgentResult(
            question=question, answer=output.get("answer", "").strip(), status=status,
            confidence_label=label, sources=sources, model_confidence=model_conf,
            retrieval_score=retrieval_score, verified_score=verified_score,
            escalation_reasons=reasons, reason_if_unsure=output.get("reason_if_unsure", ""),
            input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
            cost_usd=round(cost, 6), model=s.model, prompt_version=s.prompt_version,
            retrieved=[{"article_id": h.chunk.article_id, "title": h.chunk.title,
                        "section": h.chunk.section, "score": round(h.score, 3)} for h in hits],
        )
        return self._finish(result, start, channel)

    def _parent_articles(self, hits: list[Hit]):
        seen, articles = set(), []
        for hit in hits:
            if hit.chunk.article_id not in seen:
                seen.add(hit.chunk.article_id)
                articles.append(self.index.articles[hit.chunk.article_id])
            if len(articles) >= self.settings.max_articles:
                break
        return articles

    def _finish(self, result: AgentResult, start: float, channel: str) -> AgentResult:
        result.latency_s = round(time.monotonic() - start, 2)
        result.timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        result.channel = channel
        if self.log_answers:
            record = result.to_dict()
            log = self.settings.data_dir / "answers_log.jsonl"
            log.parent.mkdir(parents=True, exist_ok=True)
            with self._log_lock, log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            if self.settings.log_db_id and self.settings.kb_source == "notion":
                self._log_pool.submit(self._log_to_notion, record)
        return result

    def _log_to_notion(self, record: dict) -> None:
        try:
            knowledge.log_question(self.settings, record)
        except Exception as exc:
            print(f"[agent] Could not write to the Notion question log: {exc}")
