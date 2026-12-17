"""Ask the agent a question from the terminal.

    python ask.py "How much does the Growth plan cost?"
    python ask.py                 # interactive: keep asking until you type q
    python ask.py --refresh       # re-sync articles from Notion first
    python ask.py --debug "..."   # also show which chunks were retrieved
"""

import argparse
import sys

from northwind_agent import Agent, AgentResult

LABEL_ICON = {"Verified": "✅", "High": "🟢", "Medium": "🟡", "Low": "🔴"}


def show(result: AgentResult, debug: bool = False) -> None:
    print()
    if result.escalated:
        print("🔴 Escalated: this would be sent to a Solutions reviewer.")
        for reason in result.escalation_reasons:
            print(f"   - {reason}")
        if result.reason_if_unsure:
            print(f"   Model says: {result.reason_if_unsure}")
        print("\nDraft answer:")
    else:
        icon = LABEL_ICON.get(result.confidence_label, "")
        print(f"{icon} {result.confidence_label} confidence"
              + (" (verified by a reviewer)" if result.status == "verified" else ""))
    print(result.answer)
    if result.sources:
        print("\nSources:")
        for src in result.sources:
            print(f"  - {src.title}: {src.url}")

    scores = []
    if result.model_confidence is not None:
        scores.append(f"model confidence {result.model_confidence:.2f}")
    if result.retrieval_score is not None:
        scores.append(f"retrieval {result.retrieval_score:.2f}")
    if result.verified_score:
        scores.append(f"verified match {result.verified_score:.2f}")
    print(f"\n[{', '.join(scores)} | {result.latency_s}s | "
          f"{result.input_tokens}+{result.output_tokens} tokens | ${result.cost_usd:.4f}]")

    if debug and result.retrieved:
        print("\nRetrieved chunks:")
        for r in result.retrieved:
            print(f"  {r['score']:.3f}  {r['title']} > {r['section']}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="*")
    parser.add_argument("--refresh", action="store_true", help="re-sync the knowledge base from Notion")
    parser.add_argument("--debug", action="store_true", help="show retrieved chunks and scores")
    args = parser.parse_args()

    agent = Agent()
    print("Loading knowledge base...", file=sys.stderr)
    agent.load(refresh=args.refresh)
    print(f"Ready: {len(agent.index.kb.articles)} articles, "
          f"{len(agent.verified.answers)} verified answers.", file=sys.stderr)

    if args.question:
        show(agent.ask(" ".join(args.question)), args.debug)
        return
    while True:
        try:
            question = input("\nQuestion (q to quit): ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("q", "quit", "exit"):
            break
        if question:
            show(agent.ask(question), args.debug)


if __name__ == "__main__":
    main()
