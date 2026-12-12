"""Comprehensive tests for DuckDuckGo httpx HTML endpoint search."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

import httpx
import pytest

from src.exceptions import SearchError
from src.search.base import SearchResult
from src.search.duckduckgo import DuckDuckGoSearch, _parse_ddg_html

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


class TestParseDdgHtml:

    def test_001_empty(self):
        assert _parse_ddg_html("") == []

    def test_002_no_results(self):
        assert _parse_ddg_html("<html><body>No results</body></html>") == []

    def test_003_single_result(self):
        h = '<a class="result__a" href="https://ex.com/1">T1</a><a class="result__snippet">S1</a>'
        r = _parse_ddg_html(h)
        assert r[0]["title"] == "T1"
        assert r[0]["snippet"] == "S1"
        assert r[0]["url"] == "https://ex.com/1"

    def test_004_multiple(self):
        h = '<a class="result__a" href="https://ex.com/1">A</a><a class="result__snippet">SA</a><a class="result__a" href="https://ex.com/2">B</a><a class="result__snippet">SB</a>'
        r = _parse_ddg_html(h)
        assert r[0]["title"] == "A" and r[1]["title"] == "B"

    def test_005_html_entities(self):
        h = '<a class="result__a" href="https://x.com">A&amp;B</a><a class="result__snippet">X&amp;Y</a>'
        r = _parse_ddg_html(h)
        assert "&" in r[0]["title"] and "&amp;" not in r[0]["title"]

    def test_006_inner_tags_stripped(self):
        h = '<a class="result__a" href="https://x.com"><b>Bold</b></a><a class="result__snippet"><em>Em</em></a>'
        r = _parse_ddg_html(h)
        assert r[0]["title"] == "Bold" and "<b>" not in r[0]["title"]

    def test_007_utf8(self):
        h = '<a class="result__a" href="https://x.com">Cafe</a><a class="result__snippet">Francais</a>'
        r = _parse_ddg_html(h)
        assert r[0]["title"] == "Cafe" and r[0]["snippet"] == "Francais"

    def test_008_url_entities(self):
        h = '<a class="result__a" href="https://x.com/search?q=a&amp;b">T</a><a class="result__snippet">S</a>'
        r = _parse_ddg_html(h)
        assert "&" in r[0]["url"] and "&amp;" not in r[0]["url"]

    def test_009_mismatched(self):
        h = '<a class="result__a" href="https://ex.com/1">T1</a><a class="result__snippet">S1</a><a class="result__a" href="https://ex.com/2">T2</a>'
        r = _parse_ddg_html(h)
        assert len(r) == 2 and r[1]["snippet"] == ""

    def test_010_fallback_short_filtered(self):
        h = '<a href="https://x.com/1">Hi</a><a href="https://x.com/2">Long enough title here</a>'
        r = _parse_ddg_html(h)
        assert len(r) == 1

    def test_011_fallback_non_http_filtered(self):
        h = '<a href="javascript:void(0)">Click</a><a href="https://real.com/a">Long enough title text</a>'
        r = _parse_ddg_html(h)
        assert len(r) == 1

    def test_012_fallback_max_results(self):
        h = "".join(f'<a href="https://x.com/{i}">Long title {i}</a>' for i in range(20))
        assert len(_parse_ddg_html(h)) <= 8

    def test_013_strip_whitespace(self):
        h = '<a class="result__a" href="https://x.com">  Title  </a><a class="result__snippet">  S  </a>'
        r = _parse_ddg_html(h)
        assert r[0]["title"] == "Title" and r[0]["snippet"] == "S"

    def test_014_malformed_no_crash(self):
        for h in ["<a", ">>>", "{" * 100, ""]:
            assert isinstance(_parse_ddg_html(h), list)

    def test_015_realistic_ddg(self):
        h = '<div class="result"><a class="result__a" rel="nofollow" href="https://ex.com/1">Real</a><a class="result__snippet">Snippet</a></div>'
        r = _parse_ddg_html(h)
        assert len(r) == 1 and "Real" in r[0]["title"]

    def test_016_duplicate_fallback_urls(self):
        h = '<a href="https://x.com/a">Long article about AI</a><a href="https://x.com/a">Same URL</a>'
        assert len(_parse_ddg_html(h)) <= 1

    def test_017_url_fragment(self):
        h = '<a class="result__a" href="https://x.com/p#section">T</a><a class="result__snippet">S</a>'
        assert _parse_ddg_html(h)[0]["url"] == "https://x.com/p#section"

    def test_018_very_long_title(self):
        t = "A" * 500
        h = f'<a class="result__a" href="https://x.com">{t}</a><a class="result__snippet">S</a>'
        assert len(_parse_ddg_html(h)[0]["title"]) == 500

    def test_019_script_excluded(self):
        h = '<script>var x="result__a";</script><a class="result__a" href="https://x.com">Real</a><a class="result__snippet">S</a>'
        assert len(_parse_ddg_html(h)) == 1

    def test_020_newlines_in_html(self):
        h = '<a class="result__a"\nhref="https://x.com">Title</a>\n<a class="result__snippet">Snippet</a>'
        r = _parse_ddg_html(h)
        assert len(r) == 1 and r[0]["title"] == "Title"
class TestDuckDuckGoSearch:

    _MOCK_HTML = '<a class="result__a" href="https://ex.com/1">R1</a><a class="result__snippet">S1</a><a class="result__a" href="https://ex.com/2">R2</a><a class="result__snippet">S2</a><a class="result__a" href="https://ex.com/3">R3</a><a class="result__snippet">S3</a>'

    @pytest.fixture
    def search(self):
        s = DuckDuckGoSearch(timeout=5.0)
        mc = mock.MagicMock()
        mr = mock.MagicMock(status_code=200, text=self._MOCK_HTML)
        mc.post.return_value = mr
        s._client = mc
        yield s, mc

    def test_101_returns_search_results(self, search):
        for r in search[0].search("test"):
            assert isinstance(r, SearchResult)

    def test_102_top_k_2(self, search):
        assert len(search[0].search("test", top_k=2)) == 2

    def test_103_top_k_10(self, search):
        assert len(search[0].search("test", top_k=10)) == 3

    def test_104_top_k_0(self, search):
        assert search[0].search("test", top_k=0) == []

    def test_105_fields_check(self, search):
        r = search[0].search("test", top_k=1)[0]
        assert r.title == "R1" and r.url == "https://ex.com/1" and r.snippet == "S1"

    def test_106_query_passed(self, search):
        s, mc = search
        s.search("my query")
        assert mc.post.call_args[1]["data"]["q"] == "my query"

    def test_107_endpoint(self, search):
        s, mc = search
        s.search("test")
        assert "html.duckduckgo.com" in mc.post.call_args[0][0]

    def test_108_403_error(self, search):
        s, mc = search
        mc.post.return_value = mock.MagicMock(status_code=403, reason_phrase="Forbidden")
        with pytest.raises(SearchError, match="403"):
            s.search("test")

    def test_109_timeout(self, search):
        s, mc = search
        mc.post.side_effect = httpx.TimeoutException("timeout")
        with pytest.raises(SearchError):
            s.search("test")

    def test_110_connect_error(self, search):
        s, mc = search
        mc.post.side_effect = httpx.ConnectError("refused")
        with pytest.raises(SearchError):
            s.search("test")

    def test_111_close(self, search):
        s, mc = search
        s.close()
        mc.close.assert_called_once()

    def test_112_empty_query(self, search):
        s, mc = search
        s.search("")
        assert mc.post.call_args[1]["data"]["q"] == ""

    def test_113_special_chars(self, search):
        for q in ["c++", "C#", "price $50", "a & b"]:
            assert isinstance(search[0].search(q), list)

    def test_114_unicode(self, search):
        for q in ["cafe", "espanol", "zhongwen"]:
            assert isinstance(search[0].search(q), list)

    def test_115_timeout_config(self):
        assert DuckDuckGoSearch(timeout=3.0)._client.timeout.connect == 3.0

    def test_116_user_agent(self):
        h = DuckDuckGoSearch()._client.headers["User-Agent"]
        assert "Chrome/120" in h and "Safari/537.36" in h

    def test_117_follow_redirects(self):
        assert DuckDuckGoSearch()._client.follow_redirects is True

    def test_118_top_k_1(self, search):
        assert len(search[0].search("test", top_k=1)) == 1

    def test_119_multiple_calls(self, search):
        s, _ = search
        assert len(s.search("a")) == 3 and len(s.search("b")) == 3

    def test_120_500_error(self, search):
        s, mc = search
        mc.post.return_value = mock.MagicMock(status_code=500, reason_phrase="Error")
        with pytest.raises(SearchError):
            s.search("test")

    def test_121_rate_limit_429(self, search):
        s, mc = search
        mc.post.return_value = mock.MagicMock(status_code=429, reason_phrase="Too Many Requests")
        with pytest.raises(SearchError):
            s.search("test")

    def test_122_generic_http_error(self, search):
        s, mc = search
        mc.post.side_effect = httpx.HTTPStatusError("503", request=None, response=None)
        with pytest.raises(SearchError):
            s.search("test")


class TestSearchResultClass:

    def test_301_empty(self):
        r = SearchResult("", "", "")
        assert r.title == r.snippet == r.url == ""

    def test_302_unicode(self):
        assert SearchResult("nihongo", "Francais", "https://example.com").title == "nihongo"

    def test_303_long(self):
        assert len(SearchResult("x" * 10000, "", "").title) == 10000

    def test_304_frozen(self):
        with pytest.raises(Exception):
            SearchResult("T", "S", "U").title = "New"

    def test_305_hashable(self):
        assert len({SearchResult("T", "S", "U"), SearchResult("T", "S", "U")}) == 1
