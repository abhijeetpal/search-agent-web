"""Integration tests for the full agent pipeline (RAG-504)."""
from __future__ import annotations

import time
from unittest import mock

import pytest

from src.agent.nodes import (
    build_context,
    configure_deps,
    execute_search,
    route_intent,
    synthesize_answer,
)
from src.cache.ttl_cache import TTLCache
from src.exceptions import SearchError
from src.search.base import SearchResult


def _initial(prompt: str = "test") -> dict:
    return {
        "user_prompt": prompt,
        "kw_signal": "", "kw_matched_phrases": [],
        "needs_search": None, "refined_query": "", "intent_reason": "",
        "query_used": "", "search_results": [], "search_error": "",
        "context_block": "", "answer": "", "citations": [],
        "start_time": time.monotonic(), "latency_budget_ms": 15_000,
    }


def _mock_search(results: list | None = None):
    provider = mock.Mock()
    provider.search.return_value = results or [
        SearchResult("R1", "S1", "https://1"), SearchResult("R2", "S2", "https://2"),
    ]
    return provider


def _error_search():
    provider = mock.Mock()
    provider.search.side_effect = SearchError("Simulated failure")
    return provider


class TestRouteIntentNode:
    @pytest.fixture(autouse=True)
    def clear(self):
        configure_deps(keyword_filter=None, llm_classifier=None, llm_client=None)

    def test_ag_001_parametric_skips_search(self, keyword_filter) -> None:
        configure_deps(keyword_filter=keyword_filter)
        r = route_intent(_initial("what is the capital of France"))
        assert r.get("needs_search") is False

    def test_ag_001_answer_populated(self, keyword_filter, mock_llm_client) -> None:
        configure_deps(keyword_filter=keyword_filter, llm_client=mock_llm_client)
        s = _initial("what is the capital of France")
        s.update(route_intent(s))
        s.update(build_context(s))
        a = synthesize_answer(s)
        assert len(a.get("answer", "")) > 0


class TestExecuteSearchNode:
    def test_ag_002_returns_results(self) -> None:
        configure_deps(search_provider=_mock_search(), cache=TTLCache(max_size=10))
        s = _initial(); s["refined_query"] = "test"
        r = execute_search(s)
        assert len(r.get("search_results", [])) > 0

    def test_ag_003_cache_hit_skips_live(self) -> None:
        cache = TTLCache(max_size=10)
        cache.put("search:test", [SearchResult("C", "C", "https://c")])
        provider = mock.Mock()
        configure_deps(search_provider=provider, cache=cache)
        s = _initial(); s["refined_query"] = "test"
        r = execute_search(s)
        assert len(r.get("search_results", [])) == 1
        provider.search.assert_not_called()

    def test_ag_008_search_error_graceful(self) -> None:
        from src.cache.ttl_cache import TTLCache
        configure_deps(search_provider=_error_search(), cache=TTLCache())
        s = _initial(); s["refined_query"] = "test"; s["search_results"] = []
        r = execute_search(s)
        assert r.get("search_error") != ""

    def test_ag_008b_cache_error_proceeds(self) -> None:
        bad = mock.Mock(); bad.get.side_effect = Exception("corrupt")
        configure_deps(search_provider=_mock_search(), cache=bad)
        s = _initial(); s["refined_query"] = "test"
        r = execute_search(s)
        assert len(r.get("search_results", [])) > 0

    def test_ag_008c_rate_limit(self) -> None:
        configure_deps(search_provider=_error_search())
        s = _initial(); s["refined_query"] = "test"
        r = execute_search(s)
        assert "search_error" in r

    def test_empty_query(self) -> None:
        configure_deps(search_provider=_mock_search())
        s = _initial(); s["refined_query"] = ""; s["user_prompt"] = ""
        r = execute_search(s)
        assert r.get("query_used") == ""
        assert r.get("search_results") == []


class TestBuildContextNode:
    def test_ag_004_formatted(self) -> None:
        s = _initial()
        s["search_results"] = [SearchResult("T1","S1","https://1"), SearchResult("T2","S2","https://2")]
        r = build_context(s)
        assert "Source 1" in r["context_block"] and "Source 2" in r["context_block"]

    def test_ag_005_no_results(self) -> None:
        r = build_context(_initial())
        assert "No search results retrieved" in r["context_block"]

    def test_ag_005_with_error(self) -> None:
        s = _initial(); s["search_error"] = "timeout"
        r = build_context(s)
        assert "unavailable" in r["context_block"].lower()


class TestSynthesizeAnswerNode:
    def test_ag_006_grounded(self, mock_llm_client) -> None:
        configure_deps(llm_client=mock_llm_client)
        s = _initial("q")
        s["search_results"] = [SearchResult("R","S","https://x")]
        s["context_block"] = "Source 1: R"
        r = synthesize_answer(s)
        assert len(r.get("answer","")) > 0 and len(r.get("citations",[])) > 0

    def test_ag_010_llm_failure(self, mock_llm_client_error) -> None:
        configure_deps(llm_client=mock_llm_client_error)
        s = _initial("q"); s["context_block"] = "ctx"
        r = synthesize_answer(s)
        assert "error" in r["answer"].lower()


def test_ag_007_citation_extraction() -> None:
    from src.agent.nodes import _extract_citations
    results = [SearchResult("A","X","https://a"), SearchResult("B","Y","https://b")]
    c = _extract_citations("See [source 1] and [source 2]", results)
    assert len(c) == 2
    assert c[0] == ("A","https://a")


def test_ag_009_no_citations() -> None:
    from src.agent.nodes import _extract_citations
    assert _extract_citations("no markers", [SearchResult("A","X","https://a")]) == []


def test_ag_011_offline_parametric(keyword_filter, mock_llm_client) -> None:
    configure_deps(keyword_filter=keyword_filter, llm_client=mock_llm_client, search_provider=None)
    s = _initial("what is the capital of France")
    s.update(route_intent(s))
    assert s.get("needs_search") is False
    s.update(build_context(s))
    a = synthesize_answer(s)
    assert len(a.get("answer","")) > 0
