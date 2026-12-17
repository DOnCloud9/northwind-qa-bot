"""Create the two Notion databases and load the Northwind knowledge base.

Usage:
    python scripts/setup_notion.py            # create databases (if needed) and load articles
    python scripts/setup_notion.py --dry-run  # parse the knowledge base only, no Notion calls
    python scripts/setup_notion.py --skip-articles  # only create missing databases

Needs in .env:
    NOTION_TOKEN            internal integration secret
    NOTION_PARENT_PAGE_ID   the page the databases are created under (shared with the integration)
Optional (set after the first run so re-runs update instead of creating new databases):
    NOTION_ARTICLES_DB_ID
    NOTION_VERIFIED_DB_ID
    NOTION_LOG_DB_ID        (Question log, read by the dashboard)

Re-running is safe: each article is matched by its Article ID, the old page is
archived and a fresh one is created from articles.yaml.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ARTICLES_FILE = ROOT / "knowledge_base" / "articles.yaml"
NOTION_VERSION = "2022-06-28"
MAX_TEXT = 2000  # Notion's limit per rich-text object
PAUSE = 0.35  # stay under Notion's ~3 requests/second


def load_articles() -> list[dict]:
    data = yaml.safe_load(ARTICLES_FILE.read_text(encoding="utf-8"))
    articles = data["articles"]
    for a in articles:
        for key in ("id", "title", "category", "last_updated", "body"):
            if key not in a:
                sys.exit(f"Article {a.get('id', '?')} is missing '{key}'")
    return articles


def rich_text(text: str) -> list[dict]:
    return [
        {"type": "text", "text": {"content": text[i : i + MAX_TEXT]}}
        for i in range(0, len(text), MAX_TEXT)
    ] or [{"type": "text", "text": {"content": ""}}]


def body_to_blocks(body: str) -> list[dict]:
    """Turn the simple markdown in articles.yaml into Notion blocks."""
    blocks, paragraph = [], []

    def flush():
        if paragraph:
            text = " ".join(paragraph)
            blocks.append({"object": "block", "type": "paragraph",
                           "paragraph": {"rich_text": rich_text(text)}})
            paragraph.clear()

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            flush()
        elif line.startswith("## "):
            flush()
            blocks.append({"object": "block", "type": "heading_3",
                           "heading_3": {"rich_text": rich_text(line[3:])}})
        elif line.startswith("- "):
            flush()
            blocks.append({"object": "block", "type": "bulleted_list_item",
                           "bulleted_list_item": {"rich_text": rich_text(line[2:])}})
        else:
            paragraph.append(line)
    flush()
    return blocks


def create_articles_db(notion, parent_id: str, categories: list[str]) -> str:
    db = notion.databases.create(
        parent={"type": "page_id", "page_id": parent_id},
        title=rich_text("Northwind Help Centre"),
        icon={"type": "emoji", "emoji": "📚"},
        properties={
            "Title": {"title": {}},
            "Article ID": {"rich_text": {}},
            "Category": {"select": {"options": [{"name": c} for c in categories]}},
            "Last updated": {"date": {}},
        },
    )
    return db["id"]


def create_verified_db(notion, parent_id: str) -> str:
    db = notion.databases.create(
        parent={"type": "page_id", "page_id": parent_id},
        title=rich_text("Verified answers"),
        icon={"type": "emoji", "emoji": "✅"},
        properties={
            "Question": {"title": {}},
            "Answer": {"rich_text": {}},
            "Sources": {"rich_text": {}},
            "Status": {"select": {"options": [
                {"name": "Approved", "color": "green"},
                {"name": "Edited", "color": "blue"},
            ]}},
            "Reviewer": {"rich_text": {}},
            "Asked via": {"select": {"options": [
                {"name": "Slack", "color": "purple"},
                {"name": "Web chat", "color": "orange"},
            ]}},
            "Original confidence": {"number": {"format": "number"}},
            "Created": {"created_time": {}},
        },
    )
    return db["id"]


def create_log_db(notion, parent_id: str) -> str:
    db = notion.databases.create(
        parent={"type": "page_id", "page_id": parent_id},
        title=rich_text("Question log"),
        icon={"type": "emoji", "emoji": "📈"},
        properties={
            "Question": {"title": {}},
            "Answer": {"rich_text": {}},
            "Outcome": {"select": {"options": [
                {"name": "answered", "color": "blue"},
                {"name": "verified", "color": "green"},
                {"name": "escalated", "color": "orange"},
            ]}},
            "Confidence": {"select": {"options": [
                {"name": n} for n in ("Verified", "High", "Medium", "Low")]}},
            "Channel": {"select": {"options": [
                {"name": n} for n in ("Slack", "Web chat", "CLI")]}},
            "Model confidence": {"number": {"format": "number"}},
            "Retrieval score": {"number": {"format": "number"}},
            "Cost USD": {"number": {"format": "dollar"}},
            "Latency s": {"number": {"format": "number"}},
            "Prompt version": {"rich_text": {}},
            "Created": {"created_time": {}},
        },
    )
    return db["id"]


def upsert_article(notion, db_id: str, article: dict) -> str:
    existing = notion.databases.query(
        database_id=db_id,
        filter={"property": "Article ID", "rich_text": {"equals": article["id"]}},
    )["results"]
    for page in existing:
        notion.pages.update(page_id=page["id"], archived=True)
        time.sleep(PAUSE)

    page = notion.pages.create(
        parent={"database_id": db_id},
        properties={
            "Title": {"title": rich_text(article["title"])},
            "Article ID": {"rich_text": rich_text(article["id"])},
            "Category": {"select": {"name": article["category"]}},
            "Last updated": {"date": {"start": str(article["last_updated"])}},
        },
        children=body_to_blocks(article["body"]),
    )
    return page["url"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="parse only, no Notion calls")
    parser.add_argument("--skip-articles", action="store_true",
                        help="only create missing databases; leave the articles alone")
    args = parser.parse_args()

    articles = load_articles()
    categories = sorted({a["category"] for a in articles})
    print(f"Loaded {len(articles)} articles in {len(categories)} categories.")

    if args.dry_run:
        for a in articles:
            print(f"  {a['id']}  {a['title']}  ({len(body_to_blocks(a['body']))} blocks)")
        return

    load_dotenv(ROOT / ".env")
    token = os.getenv("NOTION_TOKEN")
    parent_id = os.getenv("NOTION_PARENT_PAGE_ID")
    if not token:
        sys.exit("NOTION_TOKEN is not set. Copy .env.example to .env and fill it in.")

    from notion_client import APIResponseError, Client

    notion = Client(auth=token, notion_version=NOTION_VERSION)
    articles_db = os.getenv("NOTION_ARTICLES_DB_ID")
    verified_db = os.getenv("NOTION_VERIFIED_DB_ID")
    log_db = os.getenv("NOTION_LOG_DB_ID")
    created = []

    try:
        if not articles_db or not verified_db or not log_db:
            if not parent_id:
                sys.exit("NOTION_PARENT_PAGE_ID is not set, so the databases can't be created.")
        if not articles_db:
            articles_db = create_articles_db(notion, parent_id, categories)
            created.append(f"NOTION_ARTICLES_DB_ID={articles_db}")
            print(f"Created 'Northwind Help Centre' database: {articles_db}")
        if not verified_db:
            verified_db = create_verified_db(notion, parent_id)
            created.append(f"NOTION_VERIFIED_DB_ID={verified_db}")
            print(f"Created 'Verified answers' database: {verified_db}")

        if not log_db:
            log_db = create_log_db(notion, parent_id)
            created.append(f"NOTION_LOG_DB_ID={log_db}")
            print(f"Created 'Question log' database: {log_db}")

        if args.skip_articles:
            articles = []
        for i, article in enumerate(articles, 1):
            url = upsert_article(notion, articles_db, article)
            print(f"  [{i:>2}/{len(articles)}] {article['title']}  {url}")
            time.sleep(PAUSE)
    except APIResponseError as e:
        hint = ""
        if e.status == 404:
            hint = ("\nHint: share the parent page with your integration "
                    "(page ••• menu > Connections > add your integration).")
        elif e.status == 401:
            hint = "\nHint: NOTION_TOKEN is wrong or was revoked."
        sys.exit(f"Notion API error {e.status}: {e}{hint}")

    print(f"\nDone: {len(articles)} articles loaded." if articles else "\nDone.")
    if created:
        print("\nAdd these lines to your .env so re-runs update the same databases:")
        for line in created:
            print(f"  {line}")


if __name__ == "__main__":
    main()
