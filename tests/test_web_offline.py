"""Offline tests for the Streamlit pages (fake embedder and fake Claude, no network)."""

import json
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import northwind_agent.agent as agent_module
from tests.test_agent_offline import GOOD, HashEmbedder, fake_llm


@pytest.fixture
def web_env(tmp_path, monkeypatch):
    state = {"reply": dict(GOOD)}

    def llm_factory(settings, model=None, max_tokens=1000):
        if model and "haiku" in model:
            return fake_llm({"same_question": False})
        def call(system, user, schema):
            reply = dict(state["reply"])
            if reply["source_ids"] == ["kb-001"]:  # cite the first article actually provided
                reply["source_ids"] = re.findall(r'<source id="(kb-\d+)"', user)[:1]
            return reply, {"input_tokens": 1500, "output_tokens": 100}
        return call

    monkeypatch.setattr(agent_module, "FastEmbedEmbedder", lambda name: HashEmbedder())
    monkeypatch.setattr(agent_module, "claude_llm", llm_factory)
    for key in ("NOTION_TOKEN", "SLACK_BOT_TOKEN", "NOTION_LOG_DB_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("KB_SOURCE", "yaml")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RETRIEVAL_THRESHOLD", "0.2")
    monkeypatch.setenv("HIGH_RETRIEVAL", "0.3")
    monkeypatch.setenv("REVIEWER_PASSCODE", "letmein")
    import streamlit as st
    st.cache_resource.clear()
    st.cache_data.clear()
    return state, tmp_path


ROOT = Path(__file__).resolve().parent.parent


def run(page):
    at = AppTest.from_file(str(ROOT / page), default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def test_chat_answers_example_question(web_env):
    at = run("web/chat.py")
    at.button(key="example-0").click().run()
    text = " ".join(m.value for m in at.markdown)
    assert "confidence**" in text and "Sources:" in text
    assert at.session_state["questions_used"] == 1


def test_chat_escalation_queues_for_review(web_env):
    state, _ = web_env
    state["reply"] = {**GOOD, "sources_conflict": True, "confidence": 0.4}
    at = run("web/chat.py")
    at.chat_input[0].set_value("What discount do customers get for paying annually?").run()
    assert not at.exception
    assert any("Sent to a reviewer" in m.value for m in at.markdown)
    assert at.button(key="check-1")  # "Check for a verified answer"


def test_session_limit(web_env, monkeypatch):
    monkeypatch.setattr("web.shared.SESSION_LIMIT", 1)
    at = run("web/chat.py")
    at.button(key="example-0").click().run()
    at.chat_input[0].set_value("Another question").run()
    assert any("demo limit" in m.value for m in at.markdown)


def test_review_page_needs_passcode(web_env):
    at = run("web/review.py")
    at.text_input[0].set_value("wrong")
    at.button[0].click().run()
    assert at.error and "isn't right" in at.error[0].value
    at.text_input[0].set_value("letmein")
    at.button[0].click().run()
    assert any("Nothing to review" in i.value for i in at.info)


def test_review_page_saves_and_closes_item(web_env, monkeypatch):
    state, tmp = web_env
    state["reply"] = {**GOOD, "sources_conflict": True, "confidence": 0.4}
    saved = []
    monkeypatch.setattr(agent_module.Agent, "save_verified_answer",
                        lambda self, **kw: saved.append(kw) or "https://notion.so/v")
    from northwind_agent.retrieval import VerifiedIndex
    monkeypatch.setattr(agent_module.Agent, "refresh_verified",
                        lambda self: setattr(self, "verified", VerifiedIndex([], self.embedder)) or 0)

    chat = run("web/chat.py")
    chat.chat_input[0].set_value("What discount do customers get for paying annually?").run()

    review = run("web/review.py")
    review.session_state["reviewer"] = True
    review.run()
    review.text_area[0].set_value("Annual billing saves 15% on Starter and Growth.")
    review.button(key=[b.key for b in review.button if b.key.startswith("edit-")][0]).click().run()
    assert saved and saved[0]["status"] == "Edited" and saved[0]["asked_via"] == "Web chat"
    assert any("Nothing to review" in i.value for i in review.info) or review.success
    assert "Edited" in (tmp / "corrections.jsonl").read_text()


def test_dashboard_with_and_without_data(web_env):
    _, tmp = web_env
    at = run("web/dashboard.py")
    assert any("No questions yet" in i.value for i in at.info)

    rows = [{"timestamp": f"2026-12-1{d}T10:00:00+00:00", "question": f"q{i}", "status": s,
             "confidence_label": "High", "channel": c, "cost_usd": 0.005, "latency_s": 3.0}
            for i, (d, s, c) in enumerate([(7, "answered", "Slack"), (7, "escalated", "Slack"),
                                           (8, "verified", "Web chat"), (8, "answered", "Web chat")])]
    (tmp / "answers_log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    import streamlit as st
    st.cache_data.clear()
    at = run("web/dashboard.py")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Questions asked"] == "4" and metrics["Escalation rate"] == "25%"
    assert metrics["Answered from verified"] == "25%"
