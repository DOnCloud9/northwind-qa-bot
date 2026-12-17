"""Northwind QA Slack bot (Socket Mode: no public URL needed).

    python slack_bot.py

Reps ask by @mentioning the bot in a channel or by sending it a direct message.
Uncertain answers go to the review channel with Approve and Edit buttons;
approved answers are saved to Notion "Verified answers" and sent to the rep.
Type /northwind-refresh in Slack to re-sync the knowledge base from Notion.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timezone

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from northwind_agent import Agent, Source
from northwind_agent import slack_ui as ui

log = logging.getLogger("northwind.slack")
MENTION = re.compile(r"<@[A-Z0-9]+>")


def display_name(client, user_id: str) -> str:
    try:
        profile = client.users_info(user=user_id)["user"]["profile"]
        return profile.get("display_name") or profile.get("real_name") or user_id
    except Exception:
        return user_id


def log_correction(agent: Agent, record: dict) -> None:
    path = agent.settings.data_dir / "corrections.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    record["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def handle_question(agent: Agent, client, review: ReviewChannel, *, text: str, channel: str,
                    user: str, thread_ts: str) -> None:
    question = MENTION.sub("", text or "").strip()
    if not question:
        client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                text="Hi! Ask me anything about Northwind Ordering's plans, pricing, integrations or features.")
        return

    placeholder = client.chat_postMessage(channel=channel, thread_ts=thread_ts, text="🔎 Looking that up…")
    try:
        result = agent.ask(question, channel="Slack")
    except Exception:
        log.exception("Agent failed")
        client.chat_update(channel=channel, ts=placeholder["ts"],
                           text="Sorry, something went wrong while answering. Please try again.")
        return

    if not result.escalated:
        client.chat_update(channel=channel, ts=placeholder["ts"], text=result.answer,
                           blocks=ui.answer_blocks(result))
        return

    origin = {"type": "slack", "channel": channel, "thread_ts": thread_ts, "user": user}
    try:
        ui.post_for_review(client, review.get(client), result, origin)
    except Exception as exc:
        log.exception("Couldn't post to the review channel")
        client.chat_update(channel=channel, ts=placeholder["ts"],
                           text=f"I wasn't confident enough to answer, and I couldn't reach the review channel ({exc}).")
        return
    client.chat_update(channel=channel, ts=placeholder["ts"], text=ui.escalated_reply_text())


def complete_review(agent: Agent, client, *, value: str, final_answer: str, status: str,
                    reviewer_id: str, review_channel: str, review_ts: str) -> None:
    """Save to Notion, tell the original asker, and close the review message."""
    data = ui.unpack_review(value)
    articles = agent.index.articles if agent.index else {}
    sources = [Source(a.id, a.title, a.url) for i in data["s"] if (a := articles.get(i))]
    origin = data["o"]
    reviewer = display_name(client, reviewer_id)

    notion_url = agent.save_verified_answer(
        question=data["q"], answer=final_answer, sources=sources, status=status,
        reviewer=reviewer, asked_via="Slack" if origin.get("type") == "slack" else "Web chat",
        original_confidence=data.get("c"),
    )
    log_correction(agent, {"question": data["q"], "draft": data["d"], "final": final_answer,
                           "status": status, "reviewer": reviewer,
                           "source_ids": data["s"], "model_confidence": data.get("c")})

    if origin.get("type") == "slack":
        client.chat_postMessage(channel=origin["channel"], thread_ts=origin["thread_ts"],
                                text=f"Verified answer: {final_answer}",
                                blocks=ui.verified_reply_blocks(origin.get("user"), final_answer, sources),
                                unfurl_links=False)

    verb = "Approved" if status == "Approved" else "Edited and approved"
    decided = f"✅ {verb} by <@{reviewer_id}> · <{notion_url}|saved to Verified answers>"
    client.chat_update(channel=review_channel, ts=review_ts, text=f"{verb}: {data['q']}",
                       blocks=ui.review_blocks(ui.result_from_review(data, sources), origin,
                                               decided=decided, final_answer=final_answer))


def build_app(agent: Agent, bot_token: str, review_channel: str, verify_token: bool = True) -> App:
    app = App(token=bot_token, token_verification_enabled=verify_token)
    review = ui.ReviewChannel(review_channel)

    @app.event("app_mention")
    def on_mention(event, client):
        handle_question(agent, client, review, text=event.get("text", ""), channel=event["channel"],
                        user=event.get("user", ""), thread_ts=event.get("thread_ts") or event["ts"])

    @app.event("message")
    def on_message(event, client):
        # Direct messages only; ignore edits, joins and the bot's own messages.
        if event.get("channel_type") != "im" or event.get("subtype") or event.get("bot_id"):
            return
        handle_question(agent, client, review, text=event.get("text", ""), channel=event["channel"],
                        user=event.get("user", ""), thread_ts=event.get("thread_ts") or event["ts"])

    @app.action("review_approve")
    def on_approve(ack, body, client):
        ack()
        value = body["actions"][0]["value"]
        try:
            complete_review(agent, client, value=value, final_answer=ui.unpack_review(value)["d"],
                            status="Approved", reviewer_id=body["user"]["id"],
                            review_channel=body["channel"]["id"], review_ts=body["message"]["ts"])
        except Exception as exc:
            log.exception("Approve failed")
            client.chat_postEphemeral(channel=body["channel"]["id"], user=body["user"]["id"],
                                      text=f"Couldn't save that answer: {exc}")

    @app.action("review_edit")
    def on_edit(ack, body, client):
        ack()
        client.views_open(trigger_id=body["trigger_id"],
                          view=ui.edit_modal(body["actions"][0]["value"], body["channel"]["id"],
                                             body["message"]["ts"]))

    @app.view("review_edit_submit")
    def on_edit_submit(ack, body, client, view):
        answer = view["state"]["values"]["answer"]["text"]["value"].strip()
        if not answer:
            ack(response_action="errors", errors={"answer": "The answer can't be empty."})
            return
        ack()
        meta = json.loads(view["private_metadata"])
        original = ui.unpack_review(meta["value"])["d"]
        try:
            complete_review(agent, client, value=meta["value"], final_answer=answer,
                            status="Approved" if answer == original else "Edited",
                            reviewer_id=body["user"]["id"], review_channel=meta["channel"],
                            review_ts=meta["ts"])
        except Exception as exc:
            log.exception("Edit failed")
            client.chat_postEphemeral(channel=meta["channel"], user=body["user"]["id"],
                                      text=f"Couldn't save that answer: {exc}")

    @app.command("/northwind-refresh")
    def on_refresh(ack, respond):
        ack("Re-syncing the knowledge base from Notion…")
        try:
            count = agent.refresh_knowledge_base()
            verified = agent.refresh_verified()
            respond(f"✅ Knowledge base refreshed: {count} articles, {verified} verified answers.")
        except Exception as exc:
            log.exception("Refresh failed")
            respond(f"Refresh failed: {exc}")

    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    bot_token, app_token = os.getenv("SLACK_BOT_TOKEN"), os.getenv("SLACK_APP_TOKEN")
    if not bot_token or not app_token:
        sys.exit("Set SLACK_BOT_TOKEN (xoxb-…) and SLACK_APP_TOKEN (xapp-…) in .env")

    agent = Agent()
    print("Loading knowledge base…")
    agent.load()
    print(f"Ready: {len(agent.index.kb.articles)} articles, {len(agent.verified.answers)} verified answers.")
    agent.embedder.embed(["warm up"])  # load the embedding model now, not on the first question

    app = build_app(agent, bot_token, os.getenv("SLACK_REVIEW_CHANNEL", "bot-review"))
    print("Slack bot running. Press Ctrl+C to stop.")
    SocketModeHandler(app, app_token).start()


if __name__ == "__main__":
    main()
