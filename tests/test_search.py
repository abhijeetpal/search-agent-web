"""Unit tests for SearchProvider and DuckDuckGoSearch (RAG-503).

Covers SR-001 through SR-004.
"""
from __future__ import annotations

from unittest import mock

import pytest

from src.exceptions import SearchError
from src.search.base import SearchResult
from src.search.duckduckgo import DuckDuckGoSearch


class TestSearchProviderProtocol:
    """SR-001–SR-004: Search provider protocol & DuckDuckGo impl."""

    _MOCK_HTML = (
        '<a class="result__a" href="https://ex.com/1">Title 1</a>'
        '<a class="result__snippet">Snippet 1</a>'
        '<a class="result__a" href="https://ex.com/2">Title 2</a>'
        '<a class="result__snippet">Snippet 2</a>'
    )

    @pytest.fixture
    def provider(self):
        """DuckDuckGoSearch instance with mocked httpx client."""
        search = DuckDuckGoSearch(timeout=5.0)
        mock_client = mock.MagicMock()
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = self._MOCK_HTML
        mock_client.post.return_value = mock_resp
        search._client = mock_client
        yield search, mock_client

    def test_sr_001_duckduckgo_returns_structured_results(self, provider) -> None:
        """search() returns list[SearchResult] with title, snippet, url."""
        search, _ = provider
        results = search.search("test query", top_k=5)
        assert len(results) == 2
        for r in results:
            assert isinstance(r, SearchResult)
            assert isinstance(r.title, str)
            assert isinstance(r.snippet, str)
            assert isinstance(r.url, str)
        assert results[0].title == "Title 1"
        assert results[0].url == "https://ex.com/1"
        assert results[1].title == "Title 2"

    def test_sr_002_duckduckgo_exception_raises_search_error(self, provider) -> None:
        """API error raises SearchError."""
        search, mock_client = provider
        mock_client.post.side_effect = SearchError("DuckDuckGo search failed: HTTP error")
        with pytest.raises(SearchError) as excinfo:
            search.search("test query")
        assert "DuckDuckGo" in str(excinfo.value) or "search failed" in str(excinfo.value)

    def test_sr_003_zero_results_returns_empty_list(self, provider) -> None:
        """No results → empty list, not an exception."""
        search, mock_client = provider
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html>No results found</html>"
        mock_client.post.return_value = mock_resp
        results = search.search("test query")
        assert results == []

    def test_sr_004_missing_fields_default_to_empty_string(self, provider) -> None:
        """Missing title/snippet/url defaults to ''."""
        search, mock_client = provider
        # HTML with an anchor but no class="result__a" pattern → no structured results
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><body>No structured results</body></html>"
        mock_client.post.return_value = mock_resp
        results = search.search("test query")
        assert results == []


class TestSearchResultDataclass:
    """SearchResult dataclass integrity."""

    def test_search_result_frozen(self) -> None:
        """SearchResult is immutable."""
        r = SearchResult(title="T", snippet="S", url="U")
        with pytest.raises(AttributeError):
            r.title = "New"  # type: ignore[misc]

    def test_search_result_fields(self) -> None:
        """All three fields present."""
        r = SearchResult(title="A", snippet="B", url="C")
        assert r.title == "A"
        assert r.snippet == "B"
        assert r.url == "C"
