# Northwind QA bot

A self-correcting Q&A agent for a fictional B2B SaaS company, Northwind Ordering. It answers sales questions from a Notion help centre, shows its sources and confidence, sends uncertain answers to a human reviewer in Slack, and learns from each approved correction.

All data is fictional.

> Work in progress. The full README (architecture, eval results, next steps) comes in the final build step.

## Project layout

```
northwind_agent/               the agent: one module used by Slack and the web chat
  agent.py                     the five steps: verified check, retrieve, answer, decide, learn
  retrieval.py                 chunking, embeddings and similarity search
  knowledge.py                 reading and writing the two Notion databases
  prompts.py                   versioned system prompts and the answer schema
  slack_ui.py                  Slack messages and the #bot-review flow
  config.py                    thresholds and settings (all overridable in .env)
ask.py                         ask the agent a question from the terminal
run_evals.py                   score the agent on the 50-question eval set
eval_results/                  one folder per eval run (summary, results, report)
slack_bot.py                   the Slack bot (Socket Mode)
slack_app_manifest.yaml        creates the Slack app with the right settings
streamlit_app.py               web app: public chat, review page and dashboard
web/                           the three web pages
notebooks/try_agent.ipynb      try the agent step by step
tests/                         offline tests (no API calls)
knowledge_base/articles.yaml   30 help-centre articles (source of truth for Notion)
evals/eval_set.csv             50 test questions with expected answers
scripts/setup_notion.py        creates the Notion databases and loads the articles
scripts/check_data.py          sanity-checks the knowledge base and eval set
```

## How the agent decides

Every question goes through the same steps:

1. **Verified answers first.** If a reviewer has already approved an answer to a question with similarity of at least 0.85, return it.
2. **Retrieve.** Embed the question and find the 5 most similar article sections, then pass their whole parent articles (up to 4) to Claude. Small chunks match precisely; whole articles give the model full context.
3. **Answer.** Claude must answer only from those sources and return structured output: answer, cited article ids, confidence, whether the sources cover the question, and whether they conflict.
4. **Decide, using two signals.** A model's self-reported confidence is unreliable on its own, so the agent also checks retrieval strength (the similarity of the best-matching section). It escalates if any of these hold: no valid source cited, sources don't cover the question, sources conflict, model confidence below 0.70, or best match below 0.40.
5. **Learn.** Approved answers are written to the Notion "Verified answers" database and used in step 1 from then on.

Cited article ids are checked against the articles actually sent to the model, so the bot can't link to a source it didn't see.

## Setup: Notion

1. **Create an integration.** Go to https://www.notion.so/profile/integrations, click *New integration*, choose your workspace, type *Internal*. Under *Capabilities* tick *Read content*, *Update content* and *Insert content*. Copy the *Internal integration secret*.
2. **Create a parent page** in Notion, for example "Northwind QA bot". Open its ••• menu > *Connections* and add your integration.
3. **Configure.** `cp .env.example .env`, then set `NOTION_TOKEN` and `NOTION_PARENT_PAGE_ID` (the 32-character ID at the end of the page URL).
4. **Install and run.**
   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   python scripts/check_data.py
   python scripts/setup_notion.py
   ```
   Copy the two database IDs it prints into `.env`.
5. **Make it public.** On the parent page click *Share* > *Publish* and publish it to the web, with editing and duplicating turned off. Both databases are then viewable read-only by anyone with the link.

## Setup: Python

The project uses Python 3.12 (very new Python versions may not have installs for the embedding library yet). The easiest way is [uv](https://docs.astral.sh/uv/):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements-dev.txt
```

## Try the agent

Add `ANTHROPIC_API_KEY` to `.env`, then:

```bash
python ask.py --refresh "How much does the Growth plan cost?"   # first run: syncs Notion
python ask.py                                                     # interactive
python ask.py --debug "Does the buyer app work offline?"          # show retrieval scores
python -m pytest tests -q                                         # offline tests
```

Or open `notebooks/try_agent.ipynb` with `jupyter notebook`.

## Setup: Slack

1. Create a free Slack workspace for the demo, and a public channel called `#bot-review`.
2. Go to https://api.slack.com/apps > *Create New App* > *From a manifest*, pick the workspace, choose YAML and paste `slack_app_manifest.yaml`. Click *Create*.
3. *Basic Information* > *App-Level Tokens* > *Generate Token and Scopes*: name it `socket`, add the `connections:write` scope, generate. Copy the `xapp-` token into `SLACK_APP_TOKEN`.
4. *Install App* > *Install to Workspace* > *Allow*. Copy the *Bot User OAuth Token* (`xoxb-`) into `SLACK_BOT_TOKEN`.
5. Run `python slack_bot.py` and keep it running.

In Slack, @mention the bot in any channel (invite it first with `/invite @Northwind QA`) or send it a direct message. Uncertain answers go to `#bot-review`; Approve or Edit saves the answer to Notion and replies to the rep in their thread. `/northwind-refresh` re-syncs the knowledge base after you edit articles in Notion.

## Run the web app

```bash
python scripts/setup_notion.py --skip-articles   # once: creates the "Question log" database
streamlit run streamlit_app.py
```

- **Chat**: anyone can ask questions. Uncertain ones are posted to `#bot-review` in Slack and to the Review page.
- **Review**: approve or edit escalated web questions without Slack (needs `REVIEWER_PASSCODE`).
- **Dashboard**: questions asked, escalation rate, reuse of verified answers, cost per answer, eval accuracy.

Every question from Slack and the web is logged to the Notion "Question log", so the dashboard shows both. Each visitor can ask 20 questions per visit and the whole demo 300 per day, to cap API cost.

## Evals

```bash
python run_evals.py                 # all 50 questions with the current prompt
python run_evals.py --prompt v2     # compare another prompt version
python run_evals.py --compare       # table of all past runs
```

Each question is scored on its outcome: an answerable question must be answered and judged correct by Claude against the expected answer; a question the knowledge base can't answer (or contradicts itself on) must be escalated. The runner also checks that the expected articles were cited, measures escalation accuracy, and records cost and response time. Reviewer-approved answers are ignored, so the eval measures the agent itself.

### Results

| Run | Right outcome | Judged correct | Escalation accuracy | Over-escalated | Missed escalations | Cost / question | Avg time |
|---|---|---|---|---|---|---|---|
| Prompt v1, embeddings only | 82% | 85% | 90% | 4 | 1 | $0.0053 | 2.4s |
| Prompt v1, hybrid retrieval, judge sees sources | 92% | 95% | 94% | 3 | 0 | $0.0056 | 2.5s |
| Prompt v2, "answer only what was asked" | 86% | 83% | 98% | 1 | 0 | $0.0058 | 1.9s |
| **Prompt v3, complete but focused (default)** | **94%** | **95%** | **96%** | 2 | **0** | $0.0065 | 2.1s |

What each round taught me:

- **v1 → hybrid retrieval.** Two misses were retrieval, not reasoning: "Which payment methods do you accept?" never reached the billing article. Adding keyword (BM25) scoring to the embedding search fixed it. The first judge also penalised extra details it couldn't check, so it now sees the cited articles.
- **Retrieval similarity is a weak signal.** Questions the help centre can't answer scored 0.37-0.61, overlapping answerable ones. The model's own "do the sources cover this?" judgement catches gaps; the similarity threshold (now 0.30) is only a safety net for off-topic questions.
- **v2 overcorrected.** Telling the model to answer only what was asked cut unnecessary escalations from 3 to 1, but it started dropping caveats reps need ("not on Starter" without saying which plan has it). Brevity and completeness pull against each other.
- **v3 balances them:** include conditions from the same sources that change the answer, nothing unrelated. No wrong answers and no missed escalations: its only failures are being over-careful, which is the right way for a sales bot to fail.

With 50 questions, one question is 2 points, so runs vary by a question or two.

**Known limit:** "Do Growth customers get margin reports, and what would that cost?" still escalates. The price lives in a different article than the one the question points to. Fixing it needs multi-step retrieval (read "it's a paid add-on", then look up the add-on's price).

## Deliberate gaps and contradictions

The knowledge base contains four contradictions (annual discount, trial length, API availability, QuickBooks sync interval) and six gaps (NetSuite, historical order migration, uptime SLA, offline mode, multi-currency price lists, data retention after cancellation). They are listed at the top of `articles.yaml`, and the last 10 eval questions test that the bot escalates them instead of guessing.
