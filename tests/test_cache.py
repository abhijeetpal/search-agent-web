"""Unit tests for TTLCache — in-memory cache (RAG-503).

Covers CA-001 through CA-005.
"""
from __future__ import annotations

import threading
import time

import pytest

from src.cache.ttl_cache import TTLCache
from src.exceptions import CacheError


class TestTTLCache:
    """CA-001–CA-005: TTL-based in-memory cache."""

    # ── CA-001: Cache put/get round-trip ────────────────────────

    def test_ca_001_put_get_round_trip(self) -> None:
        """put(k, v) → get(k) returns v within TTL."""
        cache = TTLCache(default_ttl=60.0, max_size=10)
        cache.put("key1", "value1")
        assert cache.get("key1") == "value1"

    def test_ca_001_object_integrity(self) -> None:
        """Complex objects are preserved through put/get."""
        cache = TTLCache(default_ttl=60.0, max_size=10)
        obj = {"a": [1, 2, 3], "b": {"nested": True}}
        cache.put("obj", obj)
        result = cache.get("obj")
        assert result == obj
        assert result["a"] == [1, 2, 3]

    # ── CA-002: Expired entry returns None ──────────────────────

    def test_ca_002_expired_entry_returns_none(self) -> None:
        """Past TTL returns None (lazy eviction)."""
        cache = TTLCache(default_ttl=0.01, max_size=10)
        cache.put("expire_me", "value")
        time.sleep(0.02)
        assert cache.get("expire_me") is None

    def test_ca_002_expired_entry_removed_from_store(self) -> None:
        """Expired entries are removed from internal store on get()."""
        cache = TTLCache(default_ttl=0.01, max_size=10)
        cache.put("expire_me", "v")
        time.sleep(0.02)
        _ = cache.get("expire_me")  # triggers lazy eviction
        assert "expire_me" not in cache._store

    # ── CA-003: Max_size eviction ───────────────────────────────

    def test_ca_003_max_size_eviction_oldest_removed(self) -> None:
        """Exceeding max_size evicts oldest entry."""
        cache = TTLCache(default_ttl=300.0, max_size=2)
        cache.put("a", 1)
        time.sleep(0.01)
        cache.put("b", 2)
        time.sleep(0.01)
        cache.put("c", 3)  # should evict 'a' (oldest)
        assert cache.get("a") is None  # evicted
        assert cache.get("b") == 2
        assert cache.get("c") == 3

    def test_ca_003_no_eviction_when_same_key_replaced(self) -> None:
        """Replacing existing key does not trigger eviction."""
        cache = TTLCache(default_ttl=300.0, max_size=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("a", 99)  # replace, not new key
        assert cache.get("a") == 99
        assert cache.get("b") == 2

    # ── CA-004: Empty key raises CacheError ─────────────────────

    def test_ca_004_empty_key_raises_error(self) -> None:
        """put('', value) raises CacheError."""
        cache = TTLCache()
        with pytest.raises(CacheError, match="Cache key must be a non-empty string"):
            cache.put("", "value")

    # ── CA-005: Concurrent access ───────────────────────────────

    def test_ca_005_concurrent_access(self) -> None:
        """Threaded get/put does not corrupt state."""
        cache = TTLCache(default_ttl=60.0, max_size=50)

        def _worker(start: int, count: int) -> None:
            for i in range(start, start + count):
                cache.put(f"k{i}", i)
                cache.get(f"k{i}")

        threads = [threading.Thread(target=_worker, args=(i * 100, 100)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # All entries should be accessible
        for i in range(10):
            val = cache.get(f"k{i * 100}")
            # Some entries may have been evicted, but state should be consistent
            assert val is None or val == i * 100

    # ── Edge cases ───────────────────────────────────────────────

    def test_missing_key_returns_none(self) -> None:
        """get() for non-existent key returns None."""
        cache = TTLCache()
        assert cache.get("nonexistent") is None

    def test_repr_displays_size_and_max(self) -> None:
        """__repr__ returns informative string."""
        cache = TTLCache(default_ttl=100.0, max_size=42)
        cache.put("a", 1)
        r = repr(cache)
        assert "size=1" in r
        assert "max=42" in r

    def test_len_counts_entries(self) -> None:
        """__len__ returns current number of entries."""
        cache = TTLCache(max_size=10)
        assert len(cache) == 0
        cache.put("a", 1)
        assert len(cache) == 1
        cache.put("b", 2)
        assert len(cache) == 2

    def test_invalidate_removes_key(self) -> None:
        """invalidate removes a single key."""
        cache = TTLCache()
        cache.put("a", 1)
        cache.put("b", 2)
        cache.invalidate("a")
        assert cache.get("a") is None
        assert cache.get("b") == 2

    def test_invalidate_all_clears(self) -> None:
        """invalidate_all clears the entire cache."""
        cache = TTLCache()
        cache.put("a", 1)
        cache.put("b", 2)
        cache.invalidate_all()
        assert len(cache) == 0
