"""BM25 keyword search and Reciprocal Rank Fusion (RRF).

FAISS finds chunks with similar *meaning*; BM25 finds chunks with the same
*words* (good for exact terms like "Premium", "APR", "lounge"). RRF combines
the two rankings by rank position, so their very different score scales
don't need to be calibrated against each other.
"""
import re

from rank_bm25 import BM25Okapi

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "be", "to", "of", "in", "on", "for", "and", "or",
    "do", "does", "i", "my", "me", "you", "your", "we", "it", "can", "how", "what", "when",
    "which", "who", "there", "get", "with", "at", "by", "from", "this", "that", "any",
}


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"\w+", text.lower()) if t not in STOPWORDS]


class BM25Index:
    def __init__(self, texts: list[str]):
        self.texts = texts
        self._bm25 = BM25Okapi([tokenize(t) for t in texts]) if texts else None

    def ranked(self, query: str) -> list[int]:
        """Chunk indices ordered best-first (only chunks sharing at least one word)."""
        if not self._bm25:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        return [i for i in order if scores[i] > 0]


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[int]:
    """Merge several best-first rankings: score(doc) = sum of 1 / (k + rank)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, start=1):
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda d: scores[d], reverse=True)
