"""Review page: approve or edit escalated web-chat questions without Slack.

Protected by a shared passcode (REVIEWER_PASSCODE). Escalations are also posted
to #bot-review in Slack; whichever is used first wins.
"""

import json
import os
from datetime import datetime, timezone

import streamlit as st

from northwind_agent import slack_ui as ui
from web.shared import get_agent, get_slack, review_queue

st.title("Review queue")
st.caption("Questions the bot wasn't sure about. Approve the draft or edit it; the answer is saved "
           "to the Notion \"Verified answers\" database and reused for the same question next time.")

passcode = os.getenv("REVIEWER_PASSCODE")
if not passcode:
    st.warning("Reviewing on the web is turned off. Set REVIEWER_PASSCODE to turn it on.")
    st.stop()

if not st.session_state.get("reviewer"):
    with st.form("login"):
        entered = st.text_input("Reviewer passcode", type="password")
        if st.form_submit_button("Unlock"):
            if entered == passcode:
                st.session_state["reviewer"] = True
                st.rerun()
            st.error("That passcode isn't right.")
    st.stop()

agent = get_agent()
agent.refresh_verified()
items = review_queue().open_items(agent)

if not items:
    st.info("Nothing to review. Ask the chat something it can't answer (for example "
            "\"How long is the free trial?\"), then come back here.")
    st.stop()


def decide(item_id: str, answer: str) -> None:
    item = review_queue().items[item_id]
    answer = answer.strip()
    if not answer:
        st.session_state["review_error"] = "The answer can't be empty."
        return
    result = item.result
    status = "Approved" if answer == result.answer else "Edited"
    url = agent.save_verified_answer(question=result.question, answer=answer, sources=result.sources,
                                     status=status, reviewer="Web reviewer", asked_via="Web chat",
                                     original_confidence=result.model_confidence)
    item.decided = status
    path = agent.settings.data_dir / "corrections.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"question": result.question, "draft": result.answer, "final": answer,
                            "status": status, "reviewer": "Web reviewer",
                            "source_ids": [s.article_id for s in result.sources],
                            "model_confidence": result.model_confidence,
                            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
    client, _ = get_slack()
    if client and item.slack_ts:  # close the matching #bot-review message
        try:
            verb = "Approved" if status == "Approved" else "Edited and approved"
            client.chat_update(channel=item.slack_channel, ts=item.slack_ts,
                               text=f"{verb}: {result.question}",
                               blocks=ui.review_blocks(result, {"type": "web"}, final_answer=answer,
                                                       decided=f"✅ {verb} on the web review page · "
                                                               f"<{url}|saved to Verified answers>"))
        except Exception as exc:
            print(f"[web] Couldn't update the Slack message: {exc}")
    st.session_state["review_done"] = f"Saved: \"{result.question}\""


if done := st.session_state.pop("review_done", None):
    st.success(done)
if error := st.session_state.pop("review_error", None):
    st.error(error)

for item in items:
    r = item.result
    with st.container(border=True):
        st.markdown(f"**{r.question}**")
        st.caption(f"Asked {item.created:%d %b, %H:%M} UTC · "
                   + " · ".join(r.escalation_reasons or ["Flagged for review"]))
        if r.reason_if_unsure:
            st.markdown(f"*Model says:* {r.reason_if_unsure}")
        if r.sources:
            st.markdown("Sources: " + " · ".join(f"[{s.title}]({s.url})" for s in r.sources))
        answer = st.text_area("Answer (edit if needed)", value=r.answer, key=f"answer-{item.id}", height=120)
        left, right = st.columns(2)
        left.button("Approve draft", key=f"approve-{item.id}", type="primary", use_container_width=True,
                    on_click=decide, args=(item.id, r.answer))
        right.button("Save my edit", key=f"edit-{item.id}", use_container_width=True,
                     on_click=lambda i=item.id: decide(i, st.session_state[f"answer-{i}"]))
