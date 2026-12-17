"""Things shared by every page and every visitor of the web app.

Objects made with st.cache_resource live once per server process, so all
visitors share one agent, one Slack client, one review queue and one rate limit.
"""

from __future__ import annotations

import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

import streamlit as st

from northwind_agent import Agent, AgentResult
from northwind_agent import slack_ui as ui

SESSION_LIMIT = int(os.getenv("WEB_SESSION_LIMIT", "20"))   # questions per visitor session
DAILY_LIMIT = int(os.getenv("WEB_DAILY_LIMIT", "300"))      # questions per day, all visitors
MAX_QUESTION_CHARS = 400


@st.cache_resource(show_spinner="Loading the knowledge base…")
def get_agent() -> Agent:
    agent = Agent()
    agent.load()
    agent.embedder.embed(["warm up"])
    return agent


@st.cache_resource
def get_slack():
    """(WebClient, ReviewChannel) or (None, None) if Slack isn't configured."""
    token = os.getenv("SLACK_BOT_TOKEN")
    if not token:
        return None, None
    from slack_sdk import WebClient
    return WebClient(token=token), ui.ReviewChannel(os.getenv("SLACK_REVIEW_CHANNEL", "bot-review"))


# ---------- rate limit ----------

@dataclass
class DailyCounter:
    day: date = field(default_factory=date.today)
    count: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def take(self) -> bool:
        with self.lock:
            if self.day != date.today():
                self.day, self.count = date.today(), 0
            if self.count >= DAILY_LIMIT:
                return False
            self.count += 1
            return True


@st.cache_resource
def daily_counter() -> DailyCounter:
    return DailyCounter()


def check_limits() -> str | None:
    """Return a message if this question would go over a limit, else None."""
    used = st.session_state.get("questions_used", 0)
    if used >= SESSION_LIMIT:
        return (f"You've reached the demo limit of {SESSION_LIMIT} questions per visit. "
                "Thanks for trying it! Refresh the page later to ask more.")
    if not daily_counter().take():
        return "The demo has reached its daily question limit. Please try again tomorrow."
    st.session_state["questions_used"] = used + 1
    return None


# ---------- review queue ----------

@dataclass
class PendingReview:
    id: str
    result: AgentResult
    created: datetime
    slack_channel: str | None = None
    slack_ts: str | None = None
    decided: str | None = None  # set once approved or edited


@dataclass
class ReviewQueue:
    items: dict[str, PendingReview] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, result: AgentResult) -> PendingReview:
        item = PendingReview(uuid.uuid4().hex[:8], result, datetime.now(timezone.utc))
        with self.lock:
            self.items[item.id] = item
        return item

    def open_items(self, agent: Agent) -> list[PendingReview]:
        """Undecided items, skipping questions already approved elsewhere (e.g. in Slack)."""
        verified = {a.question.strip().lower() for a in agent.verified.answers}
        with self.lock:
            for item in self.items.values():
                if not item.decided and item.result.question.strip().lower() in verified:
                    item.decided = "Approved in Slack"
            return sorted((i for i in self.items.values() if not i.decided),
                          key=lambda i: i.created, reverse=True)


@st.cache_resource
def review_queue() -> ReviewQueue:
    return ReviewQueue()


def escalate(result: AgentResult) -> PendingReview:
    """Queue an escalated web question for review, and post it to #bot-review in Slack."""
    item = review_queue().add(result)
    client, channel = get_slack()
    if client:
        try:
            channel_id = channel.get(client)
            posted = ui.post_for_review(client, channel_id, result, {"type": "web"})
            item.slack_channel, item.slack_ts = channel_id, posted["ts"]
        except Exception as exc:
            print(f"[web] Couldn't post to Slack: {exc}")
    return item
