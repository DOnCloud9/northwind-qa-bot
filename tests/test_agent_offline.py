"""Offline tests: no Notion, no Claude, no model download.

Run with:  python -m pytest tests -q
"""

import hashlib
import re
from dataclasses import replace

import numpy as np
import pytest

from northwind_agent import Agent, get_settings
from northwind_agent.knowledge import Article, VerifiedAnswer, load_articles_from_yaml
from northwind_agent.retrieval import VerifiedIndex, chunk_article, normalise

STOP = {"the", "a", "an", "is", "do", "does", "how", "what", "of", "on", "to", "for", "can",
        "in", "and", "i", "we", "you", "your", "our", "it", "be", "are", "much"}


class HashEmbedder:
    """Bag-of-words hashing embedder: crude but deterministic, good enough for tests."""
    name = "test-hash"

    def embed(self, texts):
        out = np.zeros((len(texts), 1024), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                if word not in STOP:
                    out[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1
        return normalise(out + 1e-6)


def fake_llm(reply):
    calls = []

    def call(system, user, tool):
        calls.append(user)
        return dict(reply), {"input_tokens": 1500, "output_tokens": 100}

    call.calls = calls
    return call


GOOD = {"answer": "Growth costs $299 per month.", "source_ids": ["kb-001"], "confidence": 0.95,
        "sources_cover_question": True, "sources_conflict": False, "reason_if_unsure": ""}


@pytest.fixture
def settings(tmp_path):
    return replace(get_settings(), kb_source="yaml", data_dir=tmp_path,
                   retrieval_threshold=0.2, high_retrieval=0.3)


def make_agent(settings, reply=GOOD):
    agent = Agent(settings, embedder=HashEmbedder(), llm=fake_llm(reply))
    agent.load()
    return agent


def test_chunking_splits_on_headings():
    article = Article("x", "T", "c", "u", "2026-01-01", "Intro line\n\n## Part A\n- one\n\n## Part B\ntext")
    assert [c.section for c in chunk_article(article)] == ["Overview", "Part A", "Part B"]


def test_all_articles_load_and_chunk():
    kb = load_articles_from_yaml()
    assert len(kb.articles) == 30
    assert all(chunk_article(a) for a in kb.articles)


def test_confident_answer(settings):
    agent = make_agent(settings)
    r = agent.ask("How much does the Growth plan cost per month?")
    assert r.status == "answered" and r.confidence_label == "High"
    assert r.sources[0].title == "Plans and pricing overview"
    assert r.cost_usd == pytest.approx((1500 * 2 + 100 * 10) / 1e6)
    assert "kb-001" in agent.llm.calls[0]  # pricing article was sent to the model


def test_retrieval_finds_right_article(settings):
    agent = make_agent(settings)
    r = agent.ask("Which webhook events are available in the API?")
    assert r.retrieved[0]["title"] == "Public API and webhooks"


def test_parent_articles_are_deduplicated(settings):
    agent = make_agent(settings)
    agent.ask("Growth plan price locations users")
    user_msg = agent.llm.calls[0]
    ids = re.findall(r'<source id="(kb-\d+)"', user_msg)
    assert len(ids) == len(set(ids)) <= settings.max_articles


@pytest.mark.parametrize("change, reason", [
    ({"sources_conflict": True}, "disagree"),
    ({"sources_cover_question": False}, "don't fully cover"),
    ({"confidence": 0.5}, "Model confidence"),
    ({"source_ids": ["kb-999"]}, "No source"),  # hallucinated id is dropped
])
def test_escalation_rules(settings, change, reason):
    agent = make_agent(settings, {**GOOD, **change})
    r = agent.ask("How much does the Growth plan cost per month?")
    assert r.escalated and r.confidence_label == "Low"
    assert any(reason in x for x in r.escalation_reasons)


def test_weak_retrieval_escalates_even_if_model_is_confident(settings):
    agent = make_agent(replace(settings, retrieval_threshold=0.99))
    r = agent.ask("How much does the Growth plan cost per month?")
    assert r.escalated and any("Best source match" in x for x in r.escalation_reasons)


def test_medium_label(settings):
    agent = make_agent(settings, {**GOOD, "confidence": 0.75})
    assert agent.ask("How much does the Growth plan cost per month?").confidence_label == "Medium"


def test_verified_answer_is_used_first(settings):
    agent = make_agent(settings)
    agent.verified = VerifiedIndex(
        [VerifiedAnswer("Do you integrate with NetSuite?", "Not yet; it's on the roadmap.", url="https://n/1")],
        agent.embedder)
    r = agent.ask("Do you integrate with NetSuite?")
    assert r.status == "verified" and r.answer.startswith("Not yet")
    assert agent.llm.calls == []  # no Claude call needed


def test_answers_are_logged(settings):
    agent = make_agent(settings)
    agent.ask("How much does the Growth plan cost per month?")
    assert (settings.data_dir / "answers_log.jsonl").read_text().count("\n") == 1


def test_index_cache_round_trip(settings):
    make_agent(settings)
    agent = Agent(settings, embedder=HashEmbedder(), llm=fake_llm(GOOD))
    agent.load()  # should load from cache
    assert len(agent.index.chunks) > 30


def test_notion_blocks_to_text():
    from northwind_agent import knowledge

    def rt(t):
        return {"rich_text": [{"plain_text": t}]}

    blocks = [{"type": "paragraph", **{"paragraph": rt("Intro")}},
              {"type": "heading_3", **{"heading_3": rt("Prices")}},
              {"type": "bulleted_list_item", **{"bulleted_list_item": rt("$89")}}]

    class FakeBlocks:
        class children:
            @staticmethod
            def list(block_id, **kw):
                return {"results": blocks, "has_more": False, "next_cursor": None}

    class FakeNotion:
        blocks = FakeBlocks

    assert knowledge._blocks_to_text(FakeNotion, "p") == "Intro\n\n## Prices\n- $89"


def _with_verified(agent, question="What discount do customers get for paying annually?"):
    agent.verified = VerifiedIndex([VerifiedAnswer(question, "Annual billing saves 15%.", url="https://n/2")],
                                   agent.embedder)
    return agent


def test_close_match_skips_judge(settings):
    judge = fake_llm({"same_question": False})
    agent = _with_verified(Agent(settings, embedder=HashEmbedder(), llm=fake_llm(GOOD), judge=judge))
    agent.load(); _with_verified(agent)
    r = agent.ask("What discount do customers get for paying annually?")
    assert r.status == "verified" and judge.calls == []


@pytest.mark.parametrize("same, expected", [(True, "verified"), (False, "answered")])
def test_reworded_question_uses_judge(settings, same, expected):
    judge = fake_llm({"same_question": same})
    agent = Agent(replace(settings, verified_candidate_threshold=0.1, verified_threshold=0.99),
                  embedder=HashEmbedder(), llm=fake_llm(GOOD), judge=judge)
    agent.load(); _with_verified(agent)
    r = agent.ask("Is there a discount for paying annually?")
    assert len(judge.calls) == 1 and r.status == expected
    assert "<new_question>Is there a discount for paying annually?</new_question>" in judge.calls[0]


def test_unrelated_question_skips_judge(settings):
    judge = fake_llm({"same_question": True})
    agent = Agent(replace(settings, verified_candidate_threshold=0.9), embedder=HashEmbedder(),
                  llm=fake_llm(GOOD), judge=judge)
    agent.load(); _with_verified(agent)
    r = agent.ask("Which webhook events are available?")
    assert judge.calls == [] and r.status != "verified"
