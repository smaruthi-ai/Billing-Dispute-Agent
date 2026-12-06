"""
RAG over the governed policy corpus.

  1. Chunk = one policy section with metadata (doc_id, version, effective dates, source).
  2. Filter FIRST by effective date (as_of = case date) so superseded policy is never retrieved.
  3. Rank with hybrid scoring: BM25 (lexical) + an optional dense scorer (Strategy pattern).
     Ships pure-Python BM25 so it runs offline; inject an embedding scorer
     (e.g. pgvector / FAISS + a sentence-embedding model) for production.
  4. Every chunk carries a citation id "DOC_ID@version#section" that answers must quote.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional, Protocol

DEFAULT_CORPUS = Path(__file__).parent / "corpus" / "policies.json"
STOP = set("a an and are as at be by for from if in is it its may must not of on or the this to we with".split())


@dataclass(frozen=True)
class Chunk:
    cite_id: str
    doc_id: str
    version: str
    title: str
    heading: str
    text: str
    source: str
    effective_from: date
    effective_to: Optional[date]

    def in_force(self, as_of: date) -> bool:
        return self.effective_from <= as_of and (self.effective_to is None or as_of <= self.effective_to)


class DenseScorer(Protocol):
    def __call__(self, query: str, chunks: list[Chunk]) -> list[float]: ...


def tokenize(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP]


def load_corpus(path: Path = DEFAULT_CORPUS) -> list[Chunk]:
    chunks = []
    for d in json.loads(path.read_text()):
        for s in d["sections"]:
            chunks.append(Chunk(
                cite_id=f"{d['doc_id']}@{d['version']}#{s['heading'].lower().replace(' ', '-')}",
                doc_id=d["doc_id"], version=d["version"], title=d["title"], heading=s["heading"],
                text=s["text"], source=d["source"],
                effective_from=date.fromisoformat(d["effective_from"]),
                effective_to=date.fromisoformat(d["effective_to"]) if d["effective_to"] else None))
    return chunks


class PolicyRetriever:
    def __init__(self, chunks: list[Chunk], dense: Optional[DenseScorer] = None,
                 dense_weight: float = 0.5, k1: float = 1.5, b: float = 0.75):
        self.chunks, self.dense, self.w, self.k1, self.b = chunks, dense, dense_weight, k1, b
        self._docs = [tokenize(f"{c.title} {c.heading} {c.text}") for c in chunks]
        self._avgdl = sum(map(len, self._docs)) / len(self._docs)
        df = Counter(t for d in self._docs for t in set(d))
        n = len(self._docs)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def _bm25(self, q: list[str], i: int) -> float:
        d, tf = self._docs[i], Counter(self._docs[i])
        return sum(self._idf.get(t, 0) * tf[t] * (self.k1 + 1) /
                   (tf[t] + self.k1 * (1 - self.b + self.b * len(d) / self._avgdl)) for t in q)

    def search(self, query: str, as_of: date, k: int = 3) -> list[tuple[Chunk, float]]:
        q = tokenize(query)
        live = [i for i, c in enumerate(self.chunks) if c.in_force(as_of)]
        lex = {i: self._bm25(q, i) for i in live}
        top = max(lex.values(), default=0) or 1
        scores = {i: lex[i] / top for i in live}
        if self.dense:
            dense = self.dense(query, [self.chunks[i] for i in live])
            scores = {i: (1 - self.w) * scores[i] + self.w * s for i, s in zip(live, dense)}
        ranked = sorted(live, key=lambda i: scores[i], reverse=True)[:k]
        return [(self.chunks[i], round(scores[i], 3)) for i in ranked if scores[i] > 0]


def format_context(hits: list[tuple[Chunk, float]]) -> str:
    """What the LLM sees: policy text as data, each chunk tagged with its citation id."""
    return "\n".join(f'<policy cite="{c.cite_id}" title="{c.title}">{c.text}</policy>' for c, _ in hits)
