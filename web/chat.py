"""Public web chat: the same agent as the Slack bot."""

import os

import streamlit as st

from northwind_agent import AgentResult
from web.shared import MAX_QUESTION_CHARS, check_limits, escalate, get_agent

LABELS = {
    "Verified": ("✅", "Verified by a reviewer"),
    "High": ("🟢", "High confidence"),
    "Medium": ("🟡", "Medium confidence"),
    "Low": ("🔴", "Sent to a reviewer"),
}
EXAMPLES = [
    "How much does the Growth plan cost?",
    "A supplier on Growth needs 7 locations. What will they pay per month?",
    "How long is the free trial?",
    "Do you integrate with NetSuite?",
]

st.title("Northwind Ordering · Sales Q&A")
help_centre = os.getenv("NOTION_PUBLIC_URL")
source = f"[help centre in Notion]({help_centre})" if help_centre else "help centre in Notion"
st.caption(
    f"A demo AI agent for a **fictional** B2B company. It answers sales questions from a {source}, "
    "says how confident it is, and sends anything uncertain to a human reviewer instead of "
    "guessing. Approved answers are reused next time."
)

agent = get_agent()
messages = st.session_state.setdefault("messages", [])


def render(result: AgentResult, key: str) -> None:
    icon, text = LABELS.get(result.confidence_label, ("", result.confidence_label))
    if result.escalated:
        st.markdown(f"{icon} **{text}.** I'm not confident enough to answer this one, so I've sent "
                    "it to a Solutions reviewer. Once they approve an answer (in Slack or on the "
                    "**Review** page), ask again or press the button below.")
        with st.expander("Why it was flagged, and the unverified draft"):
            for reason in result.escalation_reasons:
                st.markdown(f"- {reason}")
            if result.reason_if_unsure:
                st.markdown(f"- *Model says:* {result.reason_if_unsure}")
            st.markdown("**Draft (not verified):**")
            st.markdown(f"> {result.answer}")
        st.button("Check for a verified answer", key=f"check-{key}",
                  on_click=ask, args=(result.question, True))
    else:
        st.markdown(f"{icon} **{text}**")
        st.markdown(result.answer)
        if result.sources and result.status != "verified":
            st.markdown("Sources: " + " · ".join(f"[{s.title}]({s.url})" for s in result.sources))

    details = [f"{result.latency_s}s", f"${result.cost_usd:.4f}"]
    if result.model_confidence is not None:
        details.insert(0, f"model confidence {result.model_confidence:.2f}")
    if result.retrieval_score is not None:
        details.insert(1, f"best source match {result.retrieval_score:.2f}")
    if result.status == "verified" and result.verified_score:
        details.insert(0, f"matched a verified question ({result.verified_score:.2f})")
    st.caption(" · ".join(details))


def ask(question: str, recheck: bool = False) -> None:
    question = question.strip()[:MAX_QUESTION_CHARS]
    if not question:
        return
    limit = check_limits()
    if not recheck:
        messages.append({"role": "user", "content": question})
    if limit:
        messages.append({"role": "assistant", "content": limit})
        return
    if recheck:
        agent.refresh_verified()
    try:
        result = agent.ask(question, channel="Web chat")
    except Exception as exc:
        print(f"[web] Agent failed: {exc}")
        messages.append({"role": "assistant", "content": "Sorry, something went wrong. Please try again."})
        return
    if recheck and result.escalated:
        messages.append({"role": "assistant", "content":
                         "No reviewer has approved an answer to that yet. Try again in a minute."})
        return
    if result.escalated:
        escalate(result)
    messages.append({"role": "assistant", "result": result})


if not messages:
    st.markdown("**Try one of these:**")
    cols = st.columns(2)
    for i, example in enumerate(EXAMPLES):
        cols[i % 2].button(example, key=f"example-{i}", on_click=ask, args=(example,),
                           use_container_width=True)

for i, message in enumerate(messages):
    with st.chat_message(message["role"]):
        if "result" in message:
            render(message["result"], str(i))
        else:
            st.markdown(message["content"])

if question := st.chat_input("Ask about Northwind's plans, pricing, integrations or features"):
    with st.spinner("Looking that up…"):
        ask(question)
    st.rerun()
