"""Performance / latency tests (RAG-505).

Covers PERF-001 through PERF-006.
"""
from __future__ import annotations

import time

import pytest

from src.cache.ttl_cache import TTLCache
from src.config import load_keyword_config
from src.intent.keyword_filter import KeywordFilter


# PERF-001: Keyword filter < 1 ms
class TestPerfKeywordFilter:
    """PERF-001: KeywordFilter.scan() < 1 ms."""

    def test_perf_001_keyword_filter_latency(self) -> None:
        """100 mixed prompts average < 1 ms per scan."""
        cfg = load_keyword_config()
        kf = KeywordFilter(cfg)

        prompts = [
            "what is the capital of France",
            "latest news on AI",
            "stock price of AAPL",
            "tell me about black holes",
            "define photosynthesis",
            "who wrote the theory of relativity",
            "what is the meaning of life",
            "how does the stock market work",
            "what does quantum mean",
            "weather in London today",
        ] * 10  # 100 total

        times: list[float] = []
        for p in prompts:
            t0 = time.perf_counter()
            kf.scan(p)
            times.append(time.perf_counter() - t0)

        avg_ms = (sum(times) / len(times)) * 1000
        assert avg_ms < 1.0, f"Average scan took {avg_ms:.3f} ms (expected < 1 ms)"


# PERF-002: Cache get < 10 ms
class TestPerfCache:
    """PERF-002: Cache get latency."""

    def test_perf_002_cache_get_latency(self) -> None:
        """1000-entry cache average get < 10 ms."""
        cache = TTLCache(default_ttl=300.0, max_size=2000)
        for i in range(1000):
            cache.put(f"k{i}", f"v{i}")

        times: list[float] = []
        for i in range(1000):
            t0 = time.perf_counter()
            cache.get(f"k{i}")
            times.append(time.perf_counter() - t0)

        avg_ms = (sum(times) / len(times)) * 1000
        assert avg_ms < 10.0, f"Average get took {avg_ms:.3f} ms (expected < 10 ms)"


# PERF-004: Budget enforcement
class TestPerfBudget:
    """PERF-004: Latency budget enforcement."""

    def test_perf_004_budget_enforcement(self) -> None:
        """An exceeded budget is logged but never silently skips a needed search.

        (Skipping made answers fall back to stale model memory whenever the
        model was cold; the search itself is bounded by its own timeout.)
        """
        from unittest import mock

        from src.agent.nodes import configure_deps, execute_search
        from src.search.base import SearchResult

        provider = mock.Mock()
        provider.search.side_effect = lambda q, top_k=5: (
            __import__("time").sleep(0.1) or [SearchResult("x", "y", "z")]
        )
        configure_deps(search_provider=provider)

        state = {
            "user_prompt": "test",
            "refined_query": "test",
            "search_results": [],
            "search_error": "",
            "start_time": time.monotonic() - 20,  # 20 seconds ago → over 15 s budget
            "latency_budget_ms": 15_000,
        }
        result = execute_search(state)
        assert result.get("search_error") == ""
        assert len(result.get("search_results")) == 1
        provider.search.assert_called_once()


# PERF-006: Streaming time-to-first-token
class TestPerfStreaming:
    """PERF-006: Streaming time-to-first-token."""

    @pytest.mark.slow
    def test_perf_006_streaming_first_token(self) -> None:
        """Time to first on_token callback < 1 s."""
        from unittest import mock

        import httpx

        from src.config import Settings
        from src.llm.client import LLMClient

        chunks = [
            b'{"message":{"content":"Hello "}}\n',
            b'{"message":{"content":"world"}}\n',
            b'{"done":true,"done_reason":"stop"}\n',
        ]

        with mock.patch.object(httpx, "Client") as mock_cls:
            instance = mock.MagicMock()
            instance.stream.return_value.__enter__.return_value = mock.MagicMock(
                status_code=200,
                iter_lines=lambda: chunks,
            )
            mock_cls.return_value = instance

            tokens: list[str] = []
            client = LLMClient(Settings())
            t0 = time.perf_counter()
            client.generate(user="Hi", stream=True, on_token=tokens.append)
            elapsed = time.perf_counter() - t0
            # Should be well under 1 s for mocked response
            assert elapsed < 1.0
            assert len(tokens) > 0
