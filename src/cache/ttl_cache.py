"""TTL-based in-memory cache.

Thread-safe cache that lazily evicts expired entries.  Used to cache
search results and any other repeatable computation.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Generic, TypeVar

from src.exceptions import CacheError

T = TypeVar("T")


@dataclass
class CacheEntry(Generic[T]):
    """Internal cache entry with metadata."""

    value: T
    expires_at: float
    hits: int = 0


class TTLCache(Generic[T]):
    """Thread-safe in-memory cache with time-to-live expiration.

    Entries are evicted lazily (on ``get`` / ``put``).  When the cache
    exceeds ``max_size``, the oldest entries are evicted first.

    Args:
        default_ttl: Default TTL in seconds for new entries.
        max_size:    Maximum number of entries before oldest are evicted.
    """

    def __init__(self, default_ttl: float = 300.0, max_size: int = 256) -> None:
        self._default_ttl = default_ttl
        self._max_size = max_size
        self._store: dict[str, CacheEntry[T]] = {}
        self._lock = threading.RLock()

    # ── Public API ─────────────────────────────────────────────

    def get(self, key: str) -> T | None:
        """Return the cached value for ``key``, or ``None`` if missing/expired.

        Expired entries are removed on access (lazy eviction).
        """
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if time.monotonic() >= entry.expires_at:
                del self._store[key]
                return None
            entry.hits += 1
            return entry.value

    def put(
        self,
        key: str,
        value: T,
        ttl: float | None = None,
    ) -> None:
        """Store ``value`` under ``key`` with an optional TTL.

        Args:
            key:   Cache key (must be hashable as string).
            value: Value to cache.
            ttl:   TTL in seconds (defaults to ``default_ttl``).

        Raises:
            CacheError: If the key is empty (defensive).
        """
        if not key:
            raise CacheError("Cache key must be a non-empty string")

        with self._lock:
            # Evict oldest if at capacity
            if len(self._store) >= self._max_size and key not in self._store:
                self._evict_oldest()

            self._store[key] = CacheEntry(
                value=value,
                expires_at=time.monotonic() + (ttl if ttl is not None else self._default_ttl),
            )

    def invalidate(self, key: str) -> None:
        """Remove a single key from the cache if present."""
        with self._lock:
            self._store.pop(key, None)

    def invalidate_all(self) -> None:
        """Clear the entire cache."""
        with self._lock:
            self._store.clear()

    def __len__(self) -> int:
        """Return the number of entries (expired ones are *not* removed)."""
        with self._lock:
            return len(self._store)

    def __repr__(self) -> str:
        with self._lock:
            return f"{type(self).__name__}(size={len(self._store)}, max={self._max_size})"

    # ── Internal helpers ────────────────────────────────────────

    def _evict_oldest(self) -> None:
        """Remove the single oldest entry (lowest ``expires_at``)."""
        if not self._store:
            return
        oldest_key = min(self._store, key=lambda k: self._store[k].expires_at)
        del self._store[oldest_key]
