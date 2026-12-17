"""All tunable settings in one place. Every value can be overridden in .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value not in (None, "") else default


def _int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    # Claude
    anthropic_api_key: str | None
    model: str
    price_input_per_mtok: float   # USD per million input tokens
    price_output_per_mtok: float  # USD per million output tokens
    prompt_version: str

    # Notion
    notion_token: str | None
    articles_db_id: str | None
    verified_db_id: str | None
    log_db_id: str | None     # optional shared question log, read by the dashboard
    kb_source: str  # "notion" or "yaml" (local file, for offline testing)
    notion_public_domain: str | None  # e.g. yourname.notion.site, for public source links

    # Retrieval
    embedding_model: str
    top_k_chunks: int
    keyword_weight: float  # weight of BM25 keyword score in ranking (0 = embeddings only)
    max_articles: int

    # Decision thresholds
    verified_threshold: float      # question similarity to reuse a verified answer straight away
    verified_candidate_threshold: float  # above this (but below the line above), ask a small model
    judge_model: str               # small model that decides "is this the same question?"
    judge_price_input_per_mtok: float
    judge_price_output_per_mtok: float
    confidence_threshold: float    # model's own confidence needed to answer without review
    retrieval_threshold: float     # best-chunk similarity needed to answer without review
    high_confidence: float         # model confidence for a "High" label
    high_retrieval: float          # best-chunk similarity for a "High" label
    verified_refresh_seconds: int  # how often to re-read verified answers from Notion

    data_dir: Path


def get_settings() -> Settings:
    token = os.getenv("NOTION_TOKEN") or None
    return Settings(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        # Claude Sonnet 5.5 list prices; update if you change model.
        price_input_per_mtok=_float("PRICE_INPUT_PER_MTOK", 2.0),
        price_output_per_mtok=_float("PRICE_OUTPUT_PER_MTOK", 10.0),
        prompt_version=os.getenv("PROMPT_VERSION", "v3"),
        notion_token=token,
        articles_db_id=os.getenv("NOTION_ARTICLES_DB_ID") or None,
        verified_db_id=os.getenv("NOTION_VERIFIED_DB_ID") or None,
        log_db_id=os.getenv("NOTION_LOG_DB_ID") or None,
        kb_source=os.getenv("KB_SOURCE", "notion" if token else "yaml"),
        notion_public_domain=(os.getenv("NOTION_PUBLIC_DOMAIN") or "").replace("https://", "").strip("/") or None,
        embedding_model=os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        top_k_chunks=_int("TOP_K_CHUNKS", 6),
        keyword_weight=_float("KEYWORD_WEIGHT", 0.3),
        max_articles=_int("MAX_ARTICLES", 5),
        verified_threshold=_float("VERIFIED_THRESHOLD", 0.85),
        verified_candidate_threshold=_float("VERIFIED_CANDIDATE_THRESHOLD", 0.65),
        judge_model=os.getenv("JUDGE_MODEL", "claude-haiku-5-5"),
        # Claude Haiku 5.5 list prices (prompts under 100k tokens)
        judge_price_input_per_mtok=_float("JUDGE_PRICE_INPUT_PER_MTOK", 0.10),
        judge_price_output_per_mtok=_float("JUDGE_PRICE_OUTPUT_PER_MTOK", 0.50),
        confidence_threshold=_float("CONFIDENCE_THRESHOLD", 0.70),
        # Evals showed similarity barely separates covered from uncovered questions
        # (gaps scored 0.37-0.61), so this is a safety net for off-topic questions.
        retrieval_threshold=_float("RETRIEVAL_THRESHOLD", 0.30),
        high_confidence=_float("HIGH_CONFIDENCE", 0.85),
        high_retrieval=_float("HIGH_RETRIEVAL", 0.55),
        verified_refresh_seconds=_int("VERIFIED_REFRESH_SECONDS", 60),
        data_dir=Path(os.getenv("DATA_DIR", ROOT / "data")),
    )
