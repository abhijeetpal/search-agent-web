"""Shared test fixtures and mocks for the RAG agent test suite."""
from __future__ import annotations

import pytest

from src.cache.ttl_cache import TTLCache
from src.config import Settings, load_keyword_config
from src.intent.keyword_filter import KeywordFilter
from src.search.base import SearchResult


@pytest.fixture
def settings() -> Settings:
    """Default application settings."""
    return Settings()


@pytest.fixture
def keyword_filter(settings) -> KeywordFilter:
    """KeywordFilter seeded from the real YAML config."""
    cfg = load_keyword_config(settings.keyword_filters_path)
    return KeywordFilter(cfg)


@pytest.fixture
def mock_search_provider():
    """Returns 3 fake SearchResult objects."""
    class _MockSearch:
        def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
            return [
                SearchResult(title="Result 1", snippet="First snippet", url="https://ex.com/1"),
                SearchResult(title="Result 2", snippet="Second snippet", url="https://ex.com/2"),
                SearchResult(title="Result 3", snippet="Third snippet", url="https://ex.com/3"),
            ]
    return _MockSearch()


@pytest.fixture
def mock_search_provider_empty():
    """Returns empty result list."""
    class _MockEmptySearch:
        def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
            return []
    return _MockEmptySearch()


@pytest.fixture
def mock_search_provider_error():
    """Raises SearchError on every call."""
    from src.exceptions import SearchError
    class _MockErrorSearch:
        def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
            raise SearchError("Simulated search failure: rate limited")
    return _MockErrorSearch()


@pytest.fixture
def mock_llm_client():
    """Returns canned classification + answer."""
    from src.llm.client import GenerationResult
    class _MockLLM:
        def generate(self, system="", user="", stream=False, json_mode=False, on_token=None, **_kw):
            if json_mode:
                return GenerationResult(
                    text='{"needs_search": true, "refined_query": "test query", "reason": "test reason"}',
                    raw={}, model="test-model", finish_reason="stop",
                )
            return GenerationResult(
                text="This is a test answer based on [source 1].",
                raw={}, model="test-model", finish_reason="stop",
            )
    return _MockLLM()


@pytest.fixture
def mock_llm_client_classify_no_search():
    """Returns classification with needs_search=False."""
    from src.llm.client import GenerationResult
    class _MockLLM:
        def generate(self, system="", user="", stream=False, json_mode=False, on_token=None, **_kw):
            return GenerationResult(
                text='{"needs_search": false, "refined_query": "", "reason": "simple knowledge"}',
                raw={}, model="test", finish_reason="stop",
            )
    return _MockLLM()


@pytest.fixture
def mock_llm_client_malformed():
    """Returns malformed JSON (to test fallback)."""
    from src.llm.client import GenerationResult
    class _MockLLM:
        def generate(self, system="", user="", stream=False, json_mode=False, on_token=None, **_kw):
            return GenerationResult(
                text="this is not valid json at all",
                raw={}, model="test", finish_reason="stop",
            )
    return _MockLLM()


@pytest.fixture
def mock_llm_client_error():
    """Raises an exception to test LLM failure path."""
    from src.exceptions import LLMError
    class _MockLLM:
        def generate(self, system="", user="", stream=False, json_mode=False, on_token=None, **_kw):
            raise LLMError("Connection refused to Ollama")
    return _MockLLM()


@pytest.fixture
def mock_cache():
    """TTLCache with short TTL for testing."""
    return TTLCache(default_ttl=1.0, max_size=10)


@pytest.fixture
def mock_cache_with_data():
    """Pre-populated TTLCache with 2 entries."""
    cache = TTLCache(default_ttl=300.0, max_size=10)
    cache.put("search:test query", [
        SearchResult(title="Cached 1", snippet="Cached snippet", url="https://cached.com/1"),
    ])
    return cache

@pytest.fixture(autouse=True)
def _no_ddg_pacing(monkeypatch):
    """Skip DuckDuckGo politeness sleeps in unit tests (they are tested explicitly)."""
    from src.search import duckduckgo
    monkeypatch.setattr(duckduckgo, "_MIN_INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(duckduckgo, "_RETRY_BACKOFF_SECONDS", (0.0, 0.0))
