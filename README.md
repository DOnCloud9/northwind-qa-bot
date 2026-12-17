# Northwind QA bot

A self-correcting Q&A agent for sales teams. It answers questions from a Notion help centre, shows its sources and how confident it is, sends anything uncertain to a human reviewer instead of guessing, and reuses every approved correction.

**[Try the live demo](https://northwind-demo.streamlit.app/)** · **[Browse the help centre in Notion](https://simple-comfort-e70.notion.site/Northwind-Q-A-bot-439cc77f554780728f8cef443f16ab8c)** · **[Watch the 1-minute walkthrough](https://www.loom.com/share/2ea3323cadab44918d12419801e8229d)**

Northwind Ordering is a fictional B2B SaaS company. All articles, prices and questions are made up.

## The problem

Sales reps need fast, correct answers during customer calls. A bot that answers confidently but wrongly is worse than no bot: a rep who quotes the wrong price or promises an integration that doesn't exist creates real cost. So the goal isn't a bot that answers everything. It's a bot that **knows when it doesn't know**, asks a human, and gets better from each correction.

## What it does

- **Answers in Slack** (mention the bot or DM it) and in a **public web chat**, using the same agent.
- **Cites its sources:** every answer links to the Notion articles it used, with a confidence label (High / Medium).
- **Escalates instead of guessing:** low-confidence questions go to `#bot-review` in Slack (and a web Review page) with the draft answer, its sources and the reason it was flagged, plus Approve and Edit buttons.
- **Learns from reviewers:** approved answers are saved to a Notion "Verified answers" database and reused for the same question next time, even when it's worded differently.
- **Is measured:** a 50-question eval suite scores accuracy, source citations, escalation decisions and cost, and a dashboard tracks live usage.

## Architecture

```mermaid
flowchart LR
    rep["Sales rep in Slack"] --> bot["Slack bot (Socket Mode)"]
    visitor["Visitor"] --> web["Web chat (Streamlit)"]
    bot --> agent["northwind_agent"]
    web --> agent
    agent -->|"1. check first"| verified[("Notion: Verified answers")]
    agent -->|"2. hybrid search"| index["Index of the Notion help centre"]
    agent -->|"3. structured answer"| claude["Claude Sonnet 5.5"]
    agent --> decide{"4. Confident?"}
    decide -->|yes| answer["Answer + sources + confidence"]
    decide -->|no| review["#bot-review in Slack or web Review page"]
    review -->|"5. Approve / Edit"| verified
    agent --> log[("Notion: Question log")] --> dashboard["Dashboard"]
```

Every question goes through the same steps:

1. **Verified answers first.** If a reviewer has approved an answer to a very similar question (embedding similarity ≥ 0.85), reuse it. For looser matches (0.65 to 0.85), a small, cheap model (Claude Haiku) checks whether the approved answer really fits the new question, so "Is there a discount for paying yearly?" reuses the answer to "What discount do customers get for paying annually?" without wrongly reusing it for "Is there a discount for nonprofits?".
2. **Retrieve.** Hybrid search (embeddings plus BM25 keyword scoring) finds the 6 best-matching article sections, then passes up to 5 whole parent articles to the model. Small chunks match precisely; whole articles give full context.
3. **Answer.** Claude answers only from those sources and returns structured JSON: the answer, cited article ids, confidence, whether the sources cover the question, and whether they conflict.
4. **Decide, using more than one signal.** A model's self-reported confidence isn't reliable on its own. The agent escalates if any of these hold: no valid source cited, the sources don't cover the question, the sources conflict, model confidence below 0.70, or the best source match below 0.30. Cited ids are checked against the articles actually sent, so the bot can't link to a source it didn't see.
5. **Learn.** Reviewer approvals are written to Notion and used in step 1 from then on. Every correction is also logged with its original draft, for the next round of prompt changes.

## Evals

The eval set has 50 questions: 30 answerable from one article, 10 that need two articles combined, and 10 the help centre doesn't answer or contradicts itself on. The knowledge base deliberately includes 4 contradictions (an out-of-date Sales FAQ, for example) and 6 gaps, so the bot has something to be unsure about.

A question is scored **right** when an answerable question is answered and judged correct by Claude against the expected answer, or when a question that should escalate is escalated. The judge also sees the articles the bot cited, so true extra details aren't penalised. Reviewer-approved answers are ignored during evals, so the score measures the agent itself.

```bash
python run_evals.py                 # all 50 questions with the current prompt
python run_evals.py --prompt v2     # compare another prompt version
python run_evals.py --compare       # table of all past runs
```

### Results

| Run | Right outcome | Judged correct | Escalation accuracy | Over-escalated | Missed escalations | Cost / question | Avg time |
|---|---|---|---|---|---|---|---|
| Prompt v1, embeddings only | 82% | 85% | 90% | 4 | 1 | $0.0053 | 2.4s |
| Prompt v1, hybrid retrieval, judge sees sources | 92% | 95% | 94% | 3 | 0 | $0.0056 | 2.5s |
| Prompt v2, "answer only what was asked" | 86% | 83% | 98% | 1 | 0 | $0.0058 | 1.9s |
| **Prompt v3, complete but focused (default)** | **94%** | **95%** | **96%** | 2 | **0** | $0.0065 | 2.1s |

Full reports for each run are in [`eval_results/`](eval_results/).

What each round taught me:

- **v1 → hybrid retrieval.** Two misses were retrieval, not reasoning: "Which payment methods do you accept?" never reached the billing article. Adding keyword (BM25) scoring to the embedding search fixed it. The first judge also penalised extra details it couldn't check, so it now sees the cited articles.
- **Retrieval similarity is a weak signal.** Questions the help centre can't answer scored 0.37 to 0.61, overlapping answerable ones. The model's own "do the sources cover this?" judgement catches gaps; the similarity threshold (now 0.30) is only a safety net for off-topic questions.
- **v2 overcorrected.** Telling the model to answer only what was asked cut unnecessary escalations from 3 to 1, but it started dropping caveats reps need ("not on Starter" without saying which plan has it). Brevity and completeness pull against each other.
- **v3 balances them:** include conditions from the same sources that change the answer, nothing unrelated. No wrong answers and no missed escalations: its only failures are being over-careful, which is the right way for a sales bot to fail.

With 50 questions, one question is 2 points, so runs vary by a question or two.

## Design decisions

- **Notion as the knowledge base and the shared store.** The help centre, verified answers and question log all live in Notion, so a non-technical team can read and edit everything. The articles are also kept in [`knowledge_base/articles.yaml`](knowledge_base/articles.yaml) in the repo, so the knowledge base is version-controlled and can be rebuilt with one command.
- **Local embeddings.** A small open-source model (all-MiniLM-L6-v2 via fastembed) runs on CPU with no extra API key or per-query cost. Notion is synced into a local index at start-up and with `/northwind-refresh`, not called on every question.
- **Structured output.** Claude returns JSON against a fixed schema, so the decision logic reads fields, not free text.
- **Versioned prompts.** Prompts are never edited in place; each change is a new version, so eval runs stay comparable.
- **Cost controls on the public demo:** 20 questions per visitor session and 300 per day across all visitors.

## Run it yourself

<details>
<summary>Setup steps</summary>

### Python

Python 3.12, installed with [uv](https://docs.astral.sh/uv/):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements-dev.txt
cp .env.example .env   # then fill it in as you go
```

### Notion

1. Create an internal integration at https://www.notion.so/profile/integrations with read, update and insert content. Copy the secret into `NOTION_TOKEN`.
2. Create a parent page, connect the integration to it (••• > Connections), and put its ID in `NOTION_PARENT_PAGE_ID`.
3. Run `python scripts/check_data.py`, then `python scripts/setup_notion.py`. This creates the "Northwind Help Centre", "Verified answers" and "Question log" databases and loads the 30 articles. Copy the database IDs it prints into `.env`.
4. Optional: publish the parent page to the web (read-only) and set `NOTION_PUBLIC_URL` and `NOTION_PUBLIC_DOMAIN`, so source links work for everyone.

### Claude

Add `ANTHROPIC_API_KEY`, then try it:

```bash
python ask.py --refresh "How much does the Growth plan cost?"
python ask.py --debug "Does the buyer app work offline?"   # shows retrieval scores
python -m pytest tests -q                                  # offline tests, no API calls
```

### Slack

1. Create a public channel called `#bot-review`.
2. At https://api.slack.com/apps, choose *Create New App* > *From a manifest* and paste [`slack_app_manifest.yaml`](slack_app_manifest.yaml).
3. Under *Basic Information* > *App-Level Tokens*, generate a token with `connections:write` and put it in `SLACK_APP_TOKEN`.
4. Install the app to the workspace and put the *Bot User OAuth Token* in `SLACK_BOT_TOKEN`.
5. Run `python slack_bot.py`.

### Web app

Set `REVIEWER_PASSCODE`, then run `streamlit run streamlit_app.py`. To deploy on Streamlit Community Cloud, point it at `streamlit_app.py` with Python 3.12 and paste the same settings into *Secrets* as `KEY = "value"` lines.

</details>

**Hosting.** The public demo is the web chat on Streamlit Community Cloud. The Slack bot uses Socket Mode, so it needs no public URL and can run on any always-on host; a [Railway](https://railway.com) config ([`railway.json`](railway.json)) is included. For this demo it runs locally.

## Project layout

```
northwind_agent/               the agent: one module used by Slack and the web chat
  agent.py                     the five steps: verified check, retrieve, answer, decide, learn
  retrieval.py                 chunking, embeddings, BM25 keyword scoring, similarity search
  knowledge.py                 reading and writing the Notion databases
  prompts.py                   versioned system prompts and the answer schema
  slack_ui.py                  Slack messages and the #bot-review flow
  config.py                    thresholds and settings (all overridable in .env)
slack_bot.py                   the Slack bot (Socket Mode)
streamlit_app.py, web/         web app: public chat, review page and dashboard
run_evals.py                   score the agent on the eval set
evals/eval_set.csv             50 questions with expected answers
eval_results/                  one folder per eval run (summary, results, report)
knowledge_base/articles.yaml   30 help-centre articles (source of truth for Notion)
scripts/                       Notion setup and data checks
tests/                         offline tests (no API calls)
```

## What I'd build next

- **Multi-step retrieval.** "Do Growth customers get margin reports, and what would that cost?" still escalates: the price lives in a different article than the one the question points to. The agent should read "it's a paid add-on", then look up the add-on's price.
- **Corrections become eval cases.** Every reviewer edit is already logged with the original draft. Turning each one into a test question would make the eval set grow with real usage.
- **Thresholds tuned from data.** Use the question log and reviewer decisions to set the confidence and similarity thresholds, instead of starting values.
- **Flag stale and conflicting articles.** Most escalations come from an out-of-date FAQ. The bot could report which articles cause the most conflicts, so the content team fixes the source, not just the answer.
- **Persistent review queue.** Web escalations are held in memory and reset when the app restarts (Slack keeps its own copy). A small database would fix that.
