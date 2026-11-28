"""Dependency-free BM25 plus an IDF-weighted *coverage* score: the fraction of the question's
information-bearing terms found in a chunk. Used as a deterministic answerability signal."""
from __future__ import annotations
import math
from collections import Counter
from dataclasses import dataclass
from .docs import Chunk
from .textutil import tokenize


@dataclass
class Hit:
    chunk: Chunk
    score: float
    coverage: float


class Index:
    def __init__(self, chunks: list[Chunk], k1=1.5, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.tf = [Counter(tokenize(c.text)) for c in chunks]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        self.df: Counter = Counter()
        for t in self.tf:
            self.df.update(t.keys())
        self.N = len(chunks)

    def idf(self, term: str) -> float:
        n = self.df.get(term, 0)
        return math.log(1 + (self.N - n + 0.5) / (n + 0.5))   # unseen terms get the max idf

    def search(self, query: str, k: int = 4) -> list[Hit]:
        q = list(dict.fromkeys(tokenize(query)))
        if not q or not self.chunks:
            return []
        total_idf = sum(self.idf(t) for t in q)
        hits = []
        for i, tf in enumerate(self.tf):
            score = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    score += self.idf(t) * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if score > 0:
                cov = sum(self.idf(t) for t in q if t in tf) / total_idf
                hits.append(Hit(self.chunks[i], score, cov))
        hits.sort(key=lambda h: -h.score)
        return hits[:k]

    def coverage(self, query: str, k: int = 4) -> float:
        return max((h.coverage for h in self.search(query, k)), default=0.0)
