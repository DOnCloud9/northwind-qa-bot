"""Reading and writing the two Notion databases (with a local YAML fallback)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from .config import ROOT, Settings

NOTION_VERSION = "2022-06-28"
YAML_FILE = ROOT / "knowledge_base" / "articles.yaml"


@dataclass
class Article:
    id: str
    title: str
    category: str
    url: str
    last_updated: str
    text: str  # simple markdown: "## " headings, "- " bullets


@dataclass
class VerifiedAnswer:
    question: str
    answer: str
    sources: str = ""
    status: str = "Approved"
    page_id: str = ""
    url: str = ""


@dataclass
class KnowledgeBase:
    articles: list[Article] = field(default_factory=list)

    def by_id(self) -> dict[str, Article]:
        return {a.id: a for a in self.articles}

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([asdict(a) for a in self.articles], indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "KnowledgeBase":
        return cls([Article(**a) for a in json.loads(path.read_text(encoding="utf-8"))])


# ---------- Notion helpers ----------

def notion_client(settings: Settings):
    from notion_client import Client

    if not settings.notion_token:
        raise RuntimeError("NOTION_TOKEN is not set in .env")
    return Client(auth=settings.notion_token, notion_version=NOTION_VERSION)


def _plain(rich_text: list[dict]) -> str:
    return "".join(rt.get("plain_text", "") for rt in rich_text)


def _prop_text(props: dict, name: str) -> str:
    prop = props.get(name) or {}
    kind = prop.get("type")
    if kind in ("title", "rich_text"):
        return _plain(prop[kind])
    if kind == "select":
        return (prop["select"] or {}).get("name", "")
    if kind == "date":
        return (prop["date"] or {}).get("start", "")
    return ""


def page_url(settings: Settings, page: dict) -> str:
    """Public link if the page is published to the web, otherwise the private Notion link."""
    if page.get("public_url"):
        return page["public_url"]
    if settings.notion_public_domain:
        return f"https://{settings.notion_public_domain}/{page['id'].replace('-', '')}"
    return page["url"]


def _blocks_to_text(notion, page_id: str) -> str:
    from notion_client.helpers import collect_paginated_api

    lines = []
    for block in collect_paginated_api(notion.blocks.children.list, block_id=page_id):
        kind = block["type"]
        body = block.get(kind, {})
        text = _plain(body.get("rich_text", []))
        if not text:
            continue
        if kind.startswith("heading"):
            lines += ["", f"## {text}"]
        elif kind in ("bulleted_list_item", "numbered_list_item", "to_do"):
            lines.append(f"- {text}")
        else:
            lines += ["", text]
    return "\n".join(lines).strip()


def fetch_articles_from_notion(settings: Settings) -> KnowledgeBase:
    from notion_client.helpers import collect_paginated_api

    if not settings.articles_db_id:
        raise RuntimeError("NOTION_ARTICLES_DB_ID is not set in .env")
    notion = notion_client(settings)
    pages = collect_paginated_api(notion.databases.query, database_id=settings.articles_db_id)
    articles = []
    for page in pages:
        props = page["properties"]
        articles.append(Article(
            id=_prop_text(props, "Article ID") or page["id"],
            title=_prop_text(props, "Title"),
            category=_prop_text(props, "Category"),
            url=page_url(settings, page),
            last_updated=_prop_text(props, "Last updated"),
            text=_blocks_to_text(notion, page["id"]),
        ))
    articles.sort(key=lambda a: a.id)
    return KnowledgeBase(articles)


def load_articles_from_yaml() -> KnowledgeBase:
    data = yaml.safe_load(YAML_FILE.read_text(encoding="utf-8"))
    return KnowledgeBase([
        Article(id=a["id"], title=a["title"], category=a["category"],
                url=f"local://{a['id']}", last_updated=str(a["last_updated"]),
                text=a["body"].strip())
        for a in data["articles"]
    ])


def fetch_verified_answers(settings: Settings) -> list[VerifiedAnswer]:
    """Read the Notion 'Verified answers' database. Empty list if not configured."""
    from notion_client.helpers import collect_paginated_api

    if settings.kb_source != "notion" or not settings.verified_db_id:
        return []
    notion = notion_client(settings)
    pages = collect_paginated_api(notion.databases.query, database_id=settings.verified_db_id)
    answers = []
    for page in pages:
        props = page["properties"]
        question = _prop_text(props, "Question").strip()
        answer = _prop_text(props, "Answer").strip()
        if question and answer:
            answers.append(VerifiedAnswer(
                question=question, answer=answer,
                sources=_prop_text(props, "Sources"),
                status=_prop_text(props, "Status") or "Approved",
                page_id=page["id"], url=page_url(settings, page),
            ))
    return answers


def save_verified_answer(settings: Settings, *, question: str, answer: str, sources: str = "",
                         status: str = "Approved", reviewer: str = "", asked_via: str = "Slack",
                         original_confidence: float | None = None) -> str:
    """Add a row to the Notion 'Verified answers' database. Returns the page URL."""
    if not settings.verified_db_id:
        raise RuntimeError("NOTION_VERIFIED_DB_ID is not set in .env")
    notion = notion_client(settings)

    def rt(text: str) -> list[dict]:
        return [{"type": "text", "text": {"content": text[i:i + 2000]}}
                for i in range(0, len(text), 2000)] or []

    props = {
        "Question": {"title": rt(question)},
        "Answer": {"rich_text": rt(answer)},
        "Sources": {"rich_text": rt(sources)},
        "Status": {"select": {"name": status}},
        "Reviewer": {"rich_text": rt(reviewer)},
        "Asked via": {"select": {"name": asked_via}},
    }
    if original_confidence is not None:
        props["Original confidence"] = {"number": round(float(original_confidence), 2)}
    page = notion.pages.create(parent={"database_id": settings.verified_db_id}, properties=props)
    return page_url(settings, page)


# ---------- shared question log (for the dashboard) ----------

def _rt(text: str) -> list[dict]:
    text = text or ""
    return [{"type": "text", "text": {"content": text[i:i + 2000]}} for i in range(0, min(len(text), 2000), 2000)]


def log_question(settings: Settings, r: dict) -> None:
    """Add one row per question to the Notion 'Question log' database."""
    if not settings.log_db_id:
        return
    props = {
        "Question": {"title": _rt(r["question"][:2000])},
        "Answer": {"rich_text": _rt(r.get("answer", ""))},
        "Outcome": {"select": {"name": r["status"]}},
        "Confidence": {"select": {"name": r["confidence_label"]}},
        "Channel": {"select": {"name": r.get("channel") or "CLI"}},
        "Cost USD": {"number": r.get("cost_usd") or 0},
        "Latency s": {"number": r.get("latency_s") or 0},
        "Prompt version": {"rich_text": _rt(r.get("prompt_version", ""))},
    }
    for prop, key in (("Model confidence", "model_confidence"), ("Retrieval score", "retrieval_score")):
        if r.get(key) is not None:
            props[prop] = {"number": round(float(r[key]), 3)}
    notion_client(settings).pages.create(parent={"database_id": settings.log_db_id}, properties=props)


def fetch_question_log(settings: Settings) -> list[dict]:
    """All rows of the Notion 'Question log' database, oldest first."""
    from notion_client.helpers import collect_paginated_api

    if not settings.log_db_id:
        return []
    notion = notion_client(settings)
    rows = []
    for page in collect_paginated_api(notion.databases.query, database_id=settings.log_db_id):
        p = page["properties"]
        num = lambda name: (p.get(name) or {}).get("number")
        rows.append({
            "timestamp": page["created_time"],
            "question": _prop_text(p, "Question"),
            "status": _prop_text(p, "Outcome"),
            "confidence_label": _prop_text(p, "Confidence"),
            "channel": _prop_text(p, "Channel"),
            "cost_usd": num("Cost USD") or 0.0,
            "latency_s": num("Latency s") or 0.0,
            "model_confidence": num("Model confidence"),
            "retrieval_score": num("Retrieval score"),
            "prompt_version": _prop_text(p, "Prompt version"),
        })
    rows.sort(key=lambda r: r["timestamp"])
    return rows
