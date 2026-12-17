"""Metrics dashboard: usage, escalations, cost and eval accuracy."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from northwind_agent import knowledge
from northwind_agent.config import ROOT
from web.shared import get_agent

# Fixed categorical order (validated default palette, slots 1-3): never re-coloured by rank.
OUTCOME_COLORS = {"answered": "#257de0", "verified": "#00b894", "escalated": "#f47230"}
OUTCOME_NAMES = {"answered": "Answered", "verified": "Verified answer reused", "escalated": "Escalated"}

st.title("Dashboard")
agent = get_agent()


@st.cache_data(ttl=60, show_spinner="Loading the question log…")
def load_log() -> tuple[pd.DataFrame, str]:
    s = agent.settings
    if s.log_db_id and s.kb_source == "notion":
        rows, where = knowledge.fetch_question_log(s), "Notion question log (Slack + web chat)"
    else:
        path = s.data_dir / "answers_log.jsonl"
        rows = [json.loads(line) for line in path.open()] if path.exists() else []
        where = "local log on this server"
    df = pd.DataFrame(rows)
    if not df.empty:
        if "channel" not in df:
            df["channel"] = "CLI"
        df["channel"] = df["channel"].fillna("").replace("", "CLI")
        df = df[df["channel"] != "Eval"]
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, format="ISO8601")
    return df, where


@st.cache_data(ttl=300)
def load_evals() -> pd.DataFrame:
    rows = []
    for path in sorted(Path(ROOT / "eval_results").glob("*/summary.json")):
        rows.append(json.loads(path.read_text()))
    return pd.DataFrame(rows)


df, where = load_log()
agent.refresh_verified()
verified_count = len(agent.verified.answers)

# ---------- headline numbers ----------
if df.empty:
    st.info("No questions yet. Ask something in the chat or in Slack, then come back.")
else:
    total = len(df)
    escalated = int((df["status"] == "escalated").sum())
    reused = int((df["status"] == "verified").sum())
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Questions asked", f"{total:,}")
    c2.metric("Escalation rate", f"{escalated / total:.0%}", help="Share sent to a human reviewer")
    c3.metric("Answered from verified", f"{reused / total:.0%}",
              help="Share answered by reusing a reviewer-approved answer")
    c4.metric("Avg cost per answer", f"${df['cost_usd'].mean():.4f}")
    c5.metric("Verified answers", verified_count, help="Rows in the Notion \"Verified answers\" database")
    st.caption(f"Source: {where}. Avg response time {df['latency_s'].mean():.1f}s.")

    # ---------- questions per day by outcome ----------
    st.subheader("Questions per day")
    daily = (df.assign(day=df["timestamp"].dt.strftime("%Y-%m-%d"))
               .pivot_table(index="day", columns="status", values="question", aggfunc="count", fill_value=0))
    order = [o for o in OUTCOME_COLORS if o in daily.columns]
    daily = daily[order].rename(columns=OUTCOME_NAMES)
    st.bar_chart(daily, color=[OUTCOME_COLORS[o] for o in order], y_label="Questions", x_label="")

    # ---------- by channel ----------
    st.subheader("By channel")
    by_channel = df.groupby("channel").agg(
        questions=("question", "count"),
        escalation_rate=("status", lambda s: (s == "escalated").mean()),
        avg_cost=("cost_usd", "mean"),
        avg_latency=("latency_s", "mean"),
    )
    st.dataframe(by_channel, column_config={
        "questions": "Questions",
        "escalation_rate": st.column_config.NumberColumn("Escalation rate", format="percent"),
        "avg_cost": st.column_config.NumberColumn("Avg cost", format="$%.4f"),
        "avg_latency": st.column_config.NumberColumn("Avg time (s)", format="%.1f"),
    })

# ---------- evals ----------
st.subheader("Eval accuracy")
evals = load_evals()
if evals.empty:
    st.info("No eval runs yet. Run `python run_evals.py` to score the agent on the 50-question test set.")
else:
    latest = evals.iloc[-1]
    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Correct (latest run)", f"{latest['accuracy']:.0%}")
    e2.metric("Right source cited", f"{latest['source_accuracy']:.0%}")
    e3.metric("Escalation accuracy", f"{latest['escalation_accuracy']:.0%}")
    e4.metric("Avg cost per question", f"${latest['avg_cost']:.4f}")
    st.caption(f"Latest run: prompt {latest['prompt_version']}, {latest['timestamp'][:16].replace('T', ' ')} UTC, "
               f"{int(latest['n'])} questions.")
    st.dataframe(evals[["timestamp", "prompt_version", "accuracy", "source_accuracy",
                        "escalation_accuracy", "avg_cost"]].iloc[::-1],
                 hide_index=True, column_config={
                     "timestamp": "Run", "prompt_version": "Prompt",
                     "accuracy": st.column_config.NumberColumn("Correct", format="percent"),
                     "source_accuracy": st.column_config.NumberColumn("Right source", format="percent"),
                     "escalation_accuracy": st.column_config.NumberColumn("Escalation accuracy", format="percent"),
                     "avg_cost": st.column_config.NumberColumn("Avg cost", format="$%.4f"),
                 })

# ---------- recent questions ----------
if not df.empty:
    st.subheader("Recent questions")
    recent = df.sort_values("timestamp", ascending=False).head(25)
    st.dataframe(recent[["timestamp", "channel", "question", "status", "confidence_label", "cost_usd"]],
                 hide_index=True, column_config={
                     "timestamp": st.column_config.DatetimeColumn("When (UTC)", format="D MMM, HH:mm"),
                     "channel": "Channel", "question": "Question", "status": "Outcome",
                     "confidence_label": "Confidence",
                     "cost_usd": st.column_config.NumberColumn("Cost", format="$%.4f"),
                 })
