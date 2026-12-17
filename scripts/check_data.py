"""Sanity-check the knowledge base and the eval set before loading them anywhere.

Usage: python scripts/check_data.py
"""

import csv
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
articles = yaml.safe_load((ROOT / "knowledge_base" / "articles.yaml").read_text())["articles"]
with open(ROOT / "evals" / "eval_set.csv", newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

errors = []
titles = {a["title"] for a in articles}
ids = [a["id"] for a in articles]

if not 20 <= len(articles) <= 30:
    errors.append(f"Expected 20-30 articles, found {len(articles)}")
if len(set(ids)) != len(ids):
    errors.append("Duplicate article ids")
if len(titles) != len(articles):
    errors.append("Duplicate article titles")

required = {"question", "expected_answer", "expected_source", "should_escalate"}
if rows and not required <= rows[0].keys():
    errors.append(f"eval_set.csv is missing columns: {required - rows[0].keys()}")
if len(rows) != 50:
    errors.append(f"Expected 50 eval questions, found {len(rows)}")

types = Counter(r["type"] for r in rows)
if types != Counter({"single": 30, "multi": 10, "escalate": 10}):
    errors.append(f"Unexpected question mix: {dict(types)}")

for r in rows:
    if r["should_escalate"] not in ("true", "false"):
        errors.append(f"{r['id']}: should_escalate must be true or false")
    if (r["type"] == "escalate") != (r["should_escalate"] == "true"):
        errors.append(f"{r['id']}: type and should_escalate disagree")
    for src in filter(None, (s.strip() for s in r["expected_source"].split(";"))):
        if src not in titles:
            errors.append(f"{r['id']}: unknown source '{src}'")
    if r["type"] != "escalate" and not r["expected_source"]:
        errors.append(f"{r['id']}: answerable question needs an expected_source")

words = [len(a["body"].split()) for a in articles]
print(f"Articles: {len(articles)} ({min(words)}-{max(words)} words each, {sum(words)} total)")
print(f"Categories: {dict(Counter(a['category'] for a in articles))}")
print(f"Eval questions: {len(rows)} {dict(types)}")
used = {s.strip() for r in rows for s in r["expected_source"].split(";") if s.strip()}
print(f"Articles used as an expected source: {len(used)}/{len(articles)}")

if errors:
    print("\nProblems:")
    for e in errors:
        print(f"  - {e}")
    sys.exit(1)
print("\nAll checks passed.")
