"""Semantic query cache — embedding-based similarity matching (FR-08).

Extends caching beyond exact-string matches to cover semantically similar
queries. Uses a small local embedding model (``sentence-transformers``)
loaded lazily on first use.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

from src.search.base import SearchResult

logger = logging.getLogger(__name__)

# ── Lazy-loaded embedding model ─────────────────────────────────
_EMBEDDER: Any = None
_EMBEDDER_MODEL_NAME = "all-MiniLM-L6-v2"
_EMBEDDER_UNAVAILABLE = False  # set once the import fails, so we warn only once
_EMBEDDER_LOCK = threading.Lock()
_TOKEN_RX = re.compile(r"[a-z0-9]+")
_MIN_LEXICAL_OVERLAP = 0.6


def _get_embedder() -> Any:
    """Lazy-load and return the sentence-transformers embedding model."""
    global _EMBEDDER, _EMBEDDER_UNAVAILABLE
    if _EMBEDDER is not None or _EMBEDDER_UNAVAILABLE:
        return _EMBEDDER
    with _EMBEDDER_LOCK:
        if _EMBEDDER is not None or _EMBEDDER_UNAVAILABLE:
            return _EMBEDDER
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-untyped]
            logger.info("Loading embedding model '%s' ...", _EMBEDDER_MODEL_NAME)
            _EMBEDDER = SentenceTransformer(_EMBEDDER_MODEL_NAME)
            logger.info("Embedding model loaded.")
        except ImportError:
            logger.warning(
                "sentence-transformers not installed - semantic cache disabled "
                "(install with: pip install \".[semantic]\")."
            )
            _EMBEDDER_UNAVAILABLE = True
    return _EMBEDDER


def _lexical_overlap(a: str, b: str) -> float:
    """Jaccard overlap of word sets - guards against embedding near-misses.

    Sentence embeddings rate "weather in Pune" and "weather in Delhi" as
    near-identical; a differing place name must still be a cache miss.
    """
    ta, tb = set(_TOKEN_RX.findall(a.lower())), set(_TOKEN_RX.findall(b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    if not a or not b:
        return 0.0
    dot = sum(av * bv for av, bv in zip(a, b))
    na = math.sqrt(sum(av * av for av in a))
    nb = math.sqrt(sum(bv * bv for bv in b))
    return dot / (na * nb) if na != 0.0 and nb != 0.0 else 0.0


@dataclass
class SemanticCacheEntry:
    """A single entry in the semantic cache."""
    query_embedding: list[float]
    search_results: list[SearchResult]
    query_text: str = ""
    created_at: float = 0.0
    hits: int = 0


class SemanticCache:
    """Embedding-based semantic cache for search results.

    Args:
        similarity_threshold: Min cosine similarity for a match (default 0.92).
        max_entries: Maximum entries before LRU eviction (default 50).
    """

    def __init__(self, similarity_threshold: float = 0.92, max_entries: int = 50) -> None:
        self._threshold = similarity_threshold
        self._max = max_entries
        self._entries: list[SemanticCacheEntry] = []
        self._lock = threading.RLock()

    def get(self, query: str) -> list[SearchResult] | None:
        """Look up *query* in the semantic cache.

        Returns cached results if cosine similarity >= threshold, else None.
        """
        embedder = _get_embedder()
        if embedder is None:
            return None
        emb = self._embed(query, embedder)
        if emb is None:
            return None

        best_score, best_entry = 0.0, None
        with self._lock:
            for entry in self._entries:
                score = _cosine_similarity(emb, entry.query_embedding)
                if score > best_score and _lexical_overlap(query, entry.query_text) >= _MIN_LEXICAL_OVERLAP:
                    best_score, best_entry = score, entry

        if best_entry is not None and best_score >= self._threshold:
            best_entry.hits += 1
            logger.debug("Semantic cache HIT (score=%.3f)", best_score)
            return best_entry.search_results

        logger.debug("Semantic cache MISS (best=%.3f)", best_score)
        return None

    def put(self, query: str, results: list[SearchResult]) -> None:
        """Store *results* for *query* in the semantic cache."""
        embedder = _get_embedder()
        if embedder is None:
            return
        emb = self._embed(query, embedder)
        if emb is None:
            return
        with self._lock:
            if len(self._entries) >= self._max:
                self._evict_oldest()
            self._entries.append(SemanticCacheEntry(
                query_embedding=emb, search_results=results, query_text=query,
                created_at=time.monotonic(),
            ))

    def invalidate_all(self) -> None:
        """Clear the entire semantic cache."""
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)

    @staticmethod
    def _embed(query: str, embedder: Any) -> list[float] | None:
        try:
            vec = embedder.encode(query)
            return vec.tolist() if hasattr(vec, "tolist") else list(vec)
        except Exception as exc:
            logger.warning("Embedding failed: %s", exc)
            return None

    def _evict_oldest(self) -> None:
        if not self._entries:
            return
        oldest = min(self._entries, key=lambda e: e.created_at)
        self._entries.remove(oldest)
