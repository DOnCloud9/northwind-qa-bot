"""Slack message formatting and the #bot-review flow.

Shared by the Slack bot and the web chat: both post escalations to the same
review channel with the same Approve and Edit buttons. The Slack bot process
handles the button clicks.
"""

from __future__ import annotations

import json
import logging
import re

from .agent import AgentResult, Source

log = logging.getLogger("northwind.slack")

LABEL_ICON = {"Verified": "✅", "High": "🟢", "Medium": "🟡", "Low": "🔴"}
VALUE_LIMIT = 1900  # Slack allows 2000 characters in a button value


# ---------- answers to the rep ----------

def sources_mrkdwn(sources: list[Source]) -> str:
    return " · ".join(f"<{s.url}|{s.title}>" for s in sources if s.url)


def answer_blocks(result: AgentResult) -> list[dict]:
    if result.status == "verified":
        heading = "✅ *Verified by a reviewer*"
    else:
        heading = f"{LABEL_ICON.get(result.confidence_label, '')} *{result.confidence_label} confidence*"
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": f"{heading}\n{result.answer}"}}]
    if result.sources and result.status != "verified":
        blocks.append({"type": "context", "elements": [
            {"type": "mrkdwn", "text": f"*Sources:* {sources_mrkdwn(result.sources)}"}]})
    return blocks


def escalated_reply_text() -> str:
    return ("🧑‍💼 I'm not confident enough to answer this one, so I've sent it to a "
            "Solutions reviewer. You'll get the verified answer here in this thread.")


def verified_reply_blocks(user_id: str | None, answer: str, sources: list[Source]) -> list[dict]:
    mention = f"<@{user_id}> " if user_id else ""
    blocks = [{"type": "section", "text": {"type": "mrkdwn",
               "text": f"{mention}✅ *Verified by a reviewer*\n{answer}"}}]
    if sources:
        blocks.append({"type": "context", "elements": [
            {"type": "mrkdwn", "text": f"*Sources:* {sources_mrkdwn(sources)}"}]})
    return blocks


# ---------- the review request ----------

def pack_review(result: AgentResult, origin: dict) -> str:
    """Everything the Approve/Edit handlers need, stored in the button value."""
    question, draft = result.question[:500], result.answer
    while True:
        value = json.dumps({
            "q": question, "d": draft, "s": [s.article_id for s in result.sources],
            "c": result.model_confidence, "o": origin,
        }, separators=(",", ":"))
        if len(value) <= VALUE_LIMIT:
            return value
        draft = draft[: max(0, len(draft) - (len(value) - VALUE_LIMIT) - 5)].rstrip() + "…"


def unpack_review(value: str) -> dict:
    return json.loads(value)


def origin_text(origin: dict) -> str:
    if origin.get("type") == "slack":
        return f"Asked by <@{origin['user']}> in <#{origin['channel']}>"
    return "Asked in the public web chat"


def review_blocks(result: AgentResult, origin: dict, *, decided: str | None = None,
                  final_answer: str | None = None) -> list[dict]:
    """The #bot-review message. With `decided`, the buttons are replaced by the outcome."""
    reasons = "\n".join(f"• {r}" for r in result.escalation_reasons) or "• Flagged for review"
    if result.reason_if_unsure:
        reasons += f"\n• _Model says:_ {result.reason_if_unsure}"
    scores = []
    if result.model_confidence is not None:
        scores.append(f"model confidence {result.model_confidence:.2f}")
    if result.retrieval_score is not None:
        scores.append(f"best source match {result.retrieval_score:.2f}")

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "Review needed"}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": origin_text(origin)}]},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*Question*\n{result.question}"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*Draft answer*\n{result.answer}"}},
    ]
    if result.sources:
        blocks.append({"type": "section", "text": {"type": "mrkdwn",
                       "text": f"*Sources*\n{sources_mrkdwn(result.sources)}"}})
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Why it was flagged*\n{reasons}"}})
    if scores:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": " · ".join(scores)}]})

    if decided:
        if final_answer and final_answer != result.answer:
            blocks.append({"type": "section", "text": {"type": "mrkdwn",
                           "text": f"*Edited answer*\n{final_answer}"}})
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": decided}]})
    else:
        value = pack_review(result, origin)
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "action_id": "review_approve", "style": "primary",
             "text": {"type": "plain_text", "text": "Approve"}, "value": value},
            {"type": "button", "action_id": "review_edit",
             "text": {"type": "plain_text", "text": "Edit"}, "value": value},
        ]})
    return blocks


def post_for_review(client, channel_id: str, result: AgentResult, origin: dict) -> dict:
    """Post an escalated answer to the review channel. `client` is a slack_sdk WebClient."""
    return client.chat_postMessage(
        channel=channel_id,
        text=f"Review needed: {result.question}",
        blocks=review_blocks(result, origin),
        unfurl_links=False,
    )


def result_from_review(data: dict, sources: list[Source]) -> AgentResult:
    """Rebuild enough of an AgentResult from a button value to redraw the message."""
    return AgentResult(question=data["q"], answer=data["d"], status="escalated",
                       confidence_label="Low", sources=sources, model_confidence=data.get("c"))


def edit_modal(value: str, review_channel: str, review_ts: str) -> dict:
    data = unpack_review(value)
    return {
        "type": "modal",
        "callback_id": "review_edit_submit",
        "title": {"type": "plain_text", "text": "Edit answer"},
        "submit": {"type": "plain_text", "text": "Save and send"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "private_metadata": json.dumps({"value": value, "channel": review_channel, "ts": review_ts}),
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Question*\n{data['q']}"}},
            {"type": "input", "block_id": "answer",
             "label": {"type": "plain_text", "text": "Verified answer"},
             "element": {"type": "plain_text_input", "action_id": "text", "multiline": True,
                         "initial_value": data["d"]}},
        ],
    }


class ReviewChannel:
    """Finds the review channel by name (or ID) and joins it, once."""

    def __init__(self, name_or_id: str):
        self.wanted = name_or_id.lstrip("#")
        self.id: str | None = None

    def get(self, client) -> str:
        if self.id:
            return self.id
        if re.fullmatch(r"[CG][A-Z0-9]{8,}", self.wanted):
            self.id = self.wanted
        else:
            cursor = None
            while self.id is None:
                page = client.conversations_list(types="public_channel", exclude_archived=True,
                                                 limit=1000, cursor=cursor)
                for ch in page["channels"]:
                    if ch["name"] == self.wanted:
                        self.id = ch["id"]
                        break
                cursor = page.get("response_metadata", {}).get("next_cursor")
                if not cursor:
                    break
            if self.id is None:
                raise RuntimeError(f"Couldn't find a public channel called #{self.wanted}. Create it in Slack first.")
        try:
            client.conversations_join(channel=self.id)
        except Exception as exc:  # already a member, or a private channel the bot was invited to
            log.debug("conversations_join: %s", exc)
        return self.id
