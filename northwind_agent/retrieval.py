"""Embeddings, chunking and similarity search.

Small-to-big retrieval: we embed small chunks (one per article section) so a
specific question matches the right part of an article, then hand the model the
whole parent article so it has full context.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from .knowledge import Article, KnowledgeBase, VerifiedAnswer


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return one L2-normalised vector per text, shape (n, dim)."""


class FastEmbedEmbedder:
    """Local open-source embeddings (ONNX, no GPU or PyTorch needed)."""

    def __init__(self, model_name: str):
        self.name = model_name
        self._model = None

    def embed(self, texts: list[str]) -> np.ndarray:
        if self._model is None:
            from fastembed import TextEmbedding  # imported lazily: loading takes a few seconds
            self._model = TextEmbedding(self.name)
        vectors = np.array(list(self._model.embed(texts)), dtype=np.float32)
        return normalise(vectors)


def normalise(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.clip(norms, 1e-12, None)


@dataclass
class Chunk:
    article_id: str
    title: str
    section: str
    text: str

    def embedding_text(self) -> str:
        heading = self.title if self.section == "Overview" else f"{self.title}: {self.section}"
        return f"{heading}\n{self.text}"


def chunk_article(article: Article) -> list[Chunk]:
    """One chunk per '## ' section; text before the first heading is 'Overview'."""
    chunks, section, lines = [], "Overview", []

    def flush():
        body = "\n".join(lines).strip()
        if body:
            chunks.append(Chunk(article.id, article.title, section, body))

    for line in article.text.splitlines():
        if line.startswith("## "):
            flush()
            section, lines = line[3:].strip(), []
        else:
            lines.append(line)
    flush()
    return chunks or [Chunk(article.id, article.title, "Overview", article.title)]


@dataclass
class Hit:
    chunk: Chunk
    score: float          # embedding similarity (used as the retrieval-strength signal)
    rank_score: float = 0.0  # hybrid score used for ranking


STOPWORDS = set("""a an and are as at be by can do does for from has have how i if in is it its of on or our
so that the their them there they this to we what when where which who will with you your us""".split())


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:\.[a-z0-9]+)?", text.lower())
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in STOPWORDS]


class KeywordIndex:
    """BM25 keyword scores: catches exact terms (e.g. "payment methods") that embeddings can miss."""

    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.docs = [Counter(tokenize(t)) for t in texts]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.lengths) / max(len(self.docs), 1)
        df = Counter(term for d in self.docs for term in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> np.ndarray:
        terms = set(tokenize(query))
        out = np.zeros(len(self.docs), dtype=np.float32)
        for i, (doc, length) in enumerate(zip(self.docs, self.lengths)):
            for t in terms & doc.keys():
                tf = doc[t]
                out[i] += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * length / self.avg))
        return out / out.max() if out.max() > 0 else out


class ArticleIndex:
    """Vector index over article chunks, cached in data/ so restarts are fast."""

    def __init__(self, kb: KnowledgeBase, chunks: list[Chunk], vectors: np.ndarray):
        self.kb = kb
        self.articles = kb.by_id()
        self.chunks = chunks
        self.vectors = vectors
        self.keywords = KeywordIndex([c.embedding_text() for c in chunks])

    @classmethod
    def build(cls, kb: KnowledgeBase, embedder: Embedder) -> "ArticleIndex":
        chunks = [c for a in kb.articles for c in chunk_article(a)]
        vectors = embedder.embed([c.embedding_text() for c in chunks])
        return cls(kb, chunks, vectors)

    def search(self, query_vector: np.ndarray, k: int, query: str = "",
               keyword_weight: float = 0.0) -> list[Hit]:
        """Rank by embedding similarity, plus keyword (BM25) score if keyword_weight > 0."""
        similarity = self.vectors @ query_vector
        ranking = similarity + keyword_weight * self.keywords.scores(query) if query and keyword_weight else similarity
        top = np.argsort(-ranking)[:k]
        return [Hit(self.chunks[i], float(similarity[i]), float(ranking[i])) for i in top]

    # ---- cache ----
    @staticmethod
    def fingerprint(kb: KnowledgeBase, embedder_name: str) -> str:
        payload = json.dumps([asdict(a) for a in kb.articles], sort_keys=True) + embedder_name
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def save(self, data_dir: Path, embedder_name: str) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.kb.save(data_dir / "kb.json")
        np.save(data_dir / "chunk_vectors.npy", self.vectors)
        meta = {"fingerprint": self.fingerprint(self.kb, embedder_name),
                "chunks": [asdict(c) for c in self.chunks]}
        (data_dir / "chunks.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, data_dir: Path, embedder_name: str) -> "ArticleIndex | None":
        try:
            kb = KnowledgeBase.load(data_dir / "kb.json")
            meta = json.loads((data_dir / "chunks.json").read_text(encoding="utf-8"))
            vectors = np.load(data_dir / "chunk_vectors.npy")
        except (FileNotFoundError, ValueError, KeyError):
            return None
        if meta.get("fingerprint") != cls.fingerprint(kb, embedder_name):
            return None
        return cls(kb, [Chunk(**c) for c in meta["chunks"]], vectors)


class VerifiedIndex:
    """Vector index over reviewer-approved questions."""

    def __init__(self, answers: list[VerifiedAnswer], embedder: Embedder):
        self.answers = answers
        self.vectors = embedder.embed([a.question for a in answers]) if answers else None

    def best_match(self, query_vector: np.ndarray) -> tuple[VerifiedAnswer | None, float]:
        if self.vectors is None:
            return None, 0.0
        scores = self.vectors @ query_vector
        i = int(np.argmax(scores))
        return self.answers[i], float(scores[i])
