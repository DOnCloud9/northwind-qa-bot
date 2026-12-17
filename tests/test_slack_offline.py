"""Offline tests for the Slack flow, with a fake Slack client. No network."""

import json
from dataclasses import replace

import pytest

import slack_bot
from northwind_agent import Agent, get_settings
from northwind_agent import slack_ui as ui
from tests.test_agent_offline import GOOD, HashEmbedder, fake_llm


class FakeClient:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def method(**kwargs):
            self.calls.append((name, kwargs))
            if name == "conversations_list":
                return {"channels": [{"name": "bot-review", "id": "CREVIEW123"}], "response_metadata": {}}
            if name == "users_info":
                return {"user": {"profile": {"display_name": "diya"}}}
            return {"ts": f"{len(self.calls)}.000", "ok": True}
        return method

    def named(self, name):
        return [kw for n, kw in self.calls if n == name]


@pytest.fixture
def make_agent(tmp_path):
    def make(reply=GOOD):
        settings = replace(get_settings(), kb_source="yaml", data_dir=tmp_path,
                           retrieval_threshold=0.2, high_retrieval=0.3)
        agent = Agent(settings, embedder=HashEmbedder(), llm=fake_llm(reply))
        agent.load()
        agent.saved = []

        def save(**kwargs):
            agent.saved.append(kwargs)
            return "https://notion.so/verified-1"
        agent.save_verified_answer = save
        return agent
    return make


def ask(agent, client, text="<@UBOT> How much does the Growth plan cost per month?"):
    slack_bot.handle_question(agent, client, ui.ReviewChannel("bot-review"),
                              text=text, channel="CSALES", user="UREP", thread_ts="111.1")


def test_confident_answer_replaces_placeholder(make_agent):
    client = FakeClient()
    ask(make_agent(), client)
    assert client.named("chat_postMessage")[0]["text"].startswith("🔎")
    update = client.named("chat_update")[0]
    assert "High confidence" in update["blocks"][0]["text"]["text"]
    assert client.named("conversations_list") == []  # nothing sent for review


def test_mention_is_stripped(make_agent):
    agent, client = make_agent(), FakeClient()
    ask(agent, client)
    assert "<@UBOT>" not in agent.llm.calls[0]


def test_escalation_posts_to_review_channel(make_agent):
    client = FakeClient()
    ask(make_agent({**GOOD, "sources_conflict": True}), client)
    review = [m for m in client.named("chat_postMessage") if m["channel"] == "CREVIEW123"]
    assert len(review) == 1
    buttons = review[0]["blocks"][-1]["elements"]
    assert [b["action_id"] for b in buttons] == ["review_approve", "review_edit"]
    assert "sent it to a Solutions reviewer" in client.named("chat_update")[0]["text"]
    assert client.named("conversations_join")[0]["channel"] == "CREVIEW123"


def review_value(make_agent):
    client = FakeClient()
    ask(make_agent({**GOOD, "sources_conflict": True, "confidence": 0.4}), client)
    review = [m for m in client.named("chat_postMessage") if m["channel"] == "CREVIEW123"][0]
    return review["blocks"][-1]["elements"][0]["value"]


def test_approve_saves_and_replies_to_asker(make_agent):
    agent = make_agent()
    value = review_value(make_agent)
    client = FakeClient()
    slack_bot.complete_review(agent, client, value=value, final_answer=ui.unpack_review(value)["d"],
                              status="Approved", reviewer_id="UREVIEWER",
                              review_channel="CREVIEW123", review_ts="222.2")
    saved = agent.saved[0]
    assert saved["status"] == "Approved" and saved["reviewer"] == "diya"
    assert saved["asked_via"] == "Slack" and saved["original_confidence"] == 0.4
    assert saved["sources"][0].title == "Plans and pricing overview"

    reply = client.named("chat_postMessage")[0]
    assert reply["channel"] == "CSALES" and reply["thread_ts"] == "111.1"
    assert "<@UREP>" in reply["blocks"][0]["text"]["text"]

    closed = client.named("chat_update")[0]
    assert closed["ts"] == "222.2"
    assert not any(b["type"] == "actions" for b in closed["blocks"])  # buttons removed
    assert (agent.settings.data_dir / "corrections.jsonl").exists()


def test_edit_marks_status_and_shows_new_answer(make_agent):
    agent = make_agent()
    value = review_value(make_agent)
    client = FakeClient()
    slack_bot.complete_review(agent, client, value=value, final_answer="Annual billing saves 15%.",
                              status="Edited", reviewer_id="UREVIEWER",
                              review_channel="CREVIEW123", review_ts="222.2")
    assert agent.saved[0]["status"] == "Edited"
    text = json.dumps(client.named("chat_update")[0]["blocks"])
    assert "Edited answer" in text and "Annual billing saves 15%." in text


def test_web_escalation_does_not_reply_in_slack(make_agent):
    agent = make_agent()
    result = agent.ask("How much does the Growth plan cost per month?")
    value = ui.pack_review(replace(result, model_confidence=0.3), {"type": "web"})
    client = FakeClient()
    slack_bot.complete_review(agent, client, value=value, final_answer="x", status="Edited",
                              reviewer_id="U1", review_channel="C1", review_ts="1.1")
    assert agent.saved[0]["asked_via"] == "Web chat"
    assert client.named("chat_postMessage") == []


def test_button_value_fits_slack_limit(make_agent):
    result = make_agent().ask("How much does the Growth plan cost per month?")
    long = replace(result, question="q" * 3000, answer="a" * 5000)
    value = ui.pack_review(long, {"type": "slack", "channel": "C", "thread_ts": "1", "user": "U"})
    assert len(value) <= 2000 and ui.unpack_review(value)["d"].endswith("…")


def test_edit_modal_round_trips_metadata(make_agent):
    value = review_value(make_agent)
    modal = ui.edit_modal(value, "CREVIEW123", "222.2")
    meta = json.loads(modal["private_metadata"])
    assert meta["value"] == value and len(modal["private_metadata"]) <= 3000


def test_manifest_matches_handlers():
    import yaml
    manifest = yaml.safe_load(open("slack_app_manifest.yaml"))
    assert manifest["settings"]["socket_mode_enabled"] is True
    assert set(manifest["settings"]["event_subscriptions"]["bot_events"]) == {"app_mention", "message.im"}
    assert manifest["features"]["slash_commands"][0]["command"] == "/northwind-refresh"


def test_app_registers_all_handlers(make_agent):
    app = slack_bot.build_app(make_agent(), "xoxb-fake", "bot-review", verify_token=False)
    assert len(app._listeners) == 6  # mention, DM, approve, edit, edit submit, refresh
