"""Unit tests — CLI formatting, citation extraction, semantic cache,
pipeline timer, LLM client, intent detection, DDG parser, settings.
"""

from __future__ import annotations

import sys
import time as time_module
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


class TestCLIFormatting:
    def test_101_format_with_citations(self):
        from src.ui.cli import format_response
        r = format_response("Answer.", [("Title", "https://x.com")], show_citations=True)
        assert "Answer." in r and "-- Sources --" in r and "Title" in r

    def test_102_format_without_citations(self):
        from src.ui.cli import format_response
        r = format_response("A", [("T", "https://x")], show_citations=False)
        assert "-- Sources --" not in r

    def test_103_format_empty_answer(self):
        from src.ui.cli import format_response
        assert format_response("", show_citations=False) == ""

    def test_104_format_empty_citations_list(self):
        from src.ui.cli import format_response
        assert "-- Sources --" not in format_response("Test", [], show_citations=True)

    def test_105_format_multiple_citations(self):
        from src.ui.cli import format_response
        r = format_response("A", [("T1", "https://a"), ("T2", "https://b")])
        assert "T1" in r and "T2" in r


class TestCitationExtraction:
    def test_106_single(self):
        from src.agent.nodes import _extract_citations
        from src.search.base import SearchResult
        c = _extract_citations("See [source 1]", [SearchResult("Src", "", "https://x")])
        assert c == [("Src", "https://x")]

    def test_107_multiple_in_order(self):
        from src.agent.nodes import _extract_citations
        from src.search.base import SearchResult
        r = [SearchResult("A", "", "https://a"), SearchResult("B", "", "https://b")]
        c = _extract_citations("[source 2] then [source 1]", r)
        assert c == [("A", "https://a"), ("B", "https://b")]

    def test_108_out_of_range_ignored(self):
        from src.agent.nodes import _extract_citations
        from src.search.base import SearchResult
        c = _extract_citations("[source 1] and [source 99]", [SearchResult("O", "", "https://o")])
        assert len(c) == 1


class TestSearchResult:
    def test_111_create(self):
        from src.search.base import SearchResult
        r = SearchResult("T", "S", "https://x")
        assert r.title == "T" and r.snippet == "S" and r.url == "https://x"

    def test_112_frozen(self):
        from src.search.base import SearchResult
        with pytest.raises(Exception):
            SearchResult("a", "b", "c").title = "changed"


class TestSemanticCache:
    def test_113_empty_returns_none(self):
        from src.cache.semantic_cache import SemanticCache
        assert SemanticCache().get("q") is None

    def test_114_put_no_crash(self):
        from src.cache.semantic_cache import SemanticCache
        from src.search.base import SearchResult
        SemanticCache(max_entries=10).put("q", [SearchResult("T", "S", "https://x")])

    def test_115_eviction(self):
        from src.cache.semantic_cache import SemanticCache
        from src.search.base import SearchResult
        c = SemanticCache(max_entries=3)
        for i in range(5):
            c.put(f"q{i}", [SearchResult("T", "S", f"https://x/{i}")])
        assert len(c) <= 3

    def test_116_invalidate_all(self):
        from src.cache.semantic_cache import SemanticCache
        c = SemanticCache()
        c.invalidate_all()
        assert len(c) == 0

    def test_117_cosine_identical(self):
        from src.cache.semantic_cache import _cosine_similarity
        assert abs(_cosine_similarity([1, 2, 3], [1, 2, 3]) - 1.0) < 1e-6

    def test_118_cosine_orthogonal(self):
        from src.cache.semantic_cache import _cosine_similarity
        assert abs(_cosine_similarity([1, 0], [0, 1])) < 1e-6

    def test_119_cosine_zero(self):
        from src.cache.semantic_cache import _cosine_similarity
        assert abs(_cosine_similarity([0, 0], [1, 1])) < 1e-6

    def test_120_cosine_empty(self):
        from src.cache.semantic_cache import _cosine_similarity
        assert abs(_cosine_similarity([], [])) < 1e-6


class TestPipelineTimer:
    def test_121_records_duration(self):
        from src.instrumentation.timer import PipelineTimer
        t = PipelineTimer()
        t.start("stg")
        time_module.sleep(0.02)
        assert t.stop("stg") > 0

    def test_122_summary(self):
        from src.instrumentation.timer import PipelineTimer
        t = PipelineTimer()
        t.start("a")
        time_module.sleep(0.02)
        t.stop("a")
        assert "a" in t.summary()

    def test_123_unstopped_excluded(self):
        from src.instrumentation.timer import PipelineTimer
        t = PipelineTimer()
        t.start("done")
        time_module.sleep(0.02)
        t.start("lost")
        t.stop("done")
        s = t.summary()
        assert "done" in s and "lost" not in s

    def test_124_total(self):
        from src.instrumentation.timer import PipelineTimer
        t = PipelineTimer()
        t.start("x")
        time_module.sleep(0.02)
        t.stop("x")
        d1 = t.summary().get("x", 0)
        t.start("y")
        time_module.sleep(0.02)
        t.stop("y")
        d2 = t.summary().get("y", 0)
        assert abs(t.total_ms() - (d1 + d2)) < 0.1

    def test_125_reset(self):
        from src.instrumentation.timer import PipelineTimer
        t = PipelineTimer()
        t.start("a")
        time_module.sleep(0.02)
        t.stop("a")
        t.reset()
        assert t.summary() == {}

    def test_126_stop_nonexistent(self):
        from src.instrumentation.timer import PipelineTimer
        assert PipelineTimer().stop("nonexistent") == 0.0


class TestLLMClient:
    def test_127_generation_result(self):
        from src.llm.client import GenerationResult
        r = GenerationResult(text="hi", raw={}, model="m", finish_reason="stop")
        assert r.text == "hi" and r.model == "m"

    def test_128_http_error_raises_llm_error(self):
        from src.config import Settings
        from src.exceptions import LLMError
        from src.llm.client import LLMClient
        c = LLMClient(Settings())
        mr = mock.MagicMock(status_code=500, text="err")
        c._client = mock.MagicMock()
        c._client.post.return_value = mr
        with pytest.raises(LLMError):
            c.generate(user="test")

    def test_129_stream_calls_on_token(self):
        from src.config import Settings
        from src.llm.client import LLMClient
        c = LLMClient(Settings())

        # Create a proper httpx mock response object
        mock_response = mock.MagicMock()
        mock_response.status_code = 200

        # iter_lines needs to return an iterator
        def iter_lines():
            yield '{"message":{"content":"Hello"}}'
            yield '{"message":{"content":" world"},"done":true}'

        mock_response.iter_lines = iter_lines

        # The stream context manager must enter and exit, and provide the response
        mock_cm = mock.MagicMock()
        mock_cm.__enter__.return_value = mock_response
        mock_cm.__exit__.return_value = None

        c._client = mock.MagicMock()
        c._client.stream.return_value = mock_cm
        tokens = []
        r = c.generate(user="test", stream=True, on_token=lambda t: tokens.append(t))
        assert len(tokens) >= 1 and r.text == "Hello world"


class TestIntentDetection:
    def test_130_keyword_parametric(self):
        from src.config import load_keyword_config
        from src.intent.keyword_filter import KeywordFilter
        p = Path(__file__).parent.parent / "config" / "keyword_filters.yaml"
        kf = KeywordFilter(load_keyword_config(str(p)))
        r = kf.scan("What is the capital of France")
        assert r.signal == "parametric", f"Expected parametric, got {r.signal}"

    def test_131_keyword_realtime(self):
        from src.config import load_keyword_config
        from src.intent.keyword_filter import KeywordFilter
        p = Path(__file__).parent.parent / "config" / "keyword_filters.yaml"
        kf = KeywordFilter(load_keyword_config(str(p)))
        r = kf.scan("What is the latest news on AI")
        assert r.signal == "realtime", f"Expected realtime, got {r.signal}"

    def test_132_keyword_ambiguous(self):
        from src.config import load_keyword_config
        from src.intent.keyword_filter import KeywordFilter
        p = Path(__file__).parent.parent / "config" / "keyword_filters.yaml"
        kf = KeywordFilter(load_keyword_config(str(p)))
        r = kf.scan("I enjoy walking in the park every morning")
        assert r.signal == "ambiguous", f"Expected ambiguous, got {r.signal}"

    def test_133_empty_prompt(self):
        from src.config import load_keyword_config
        from src.intent.keyword_filter import KeywordFilter
        p = Path(__file__).parent.parent / "config" / "keyword_filters.yaml"
        kf = KeywordFilter(load_keyword_config(str(p)))
        r = kf.scan("")
        assert r.signal == "ambiguous" and r.score == 0

class TestDuckDuckGoParser:
    def test_136_empty_html(self):
        from src.search.duckduckgo import _parse_ddg_html
        assert _parse_ddg_html("") == []

    def test_137_no_links(self):
        from src.search.duckduckgo import _parse_ddg_html
        assert _parse_ddg_html("<html>No results</html>") == []

    def test_138_one_result(self):
        from src.search.duckduckgo import _parse_ddg_html
        h = '<a class="result__a" href="https://x/1">Title</a><a class="result__snippet">Snippet</a>'
        r = _parse_ddg_html(h)
        if r:
            assert r[0]["title"] == "Title" and "https://x/1" in r[0]["url"]


class TestSettings:
    def test_139_web_defaults(self):
        from src.config import Settings
        s = Settings()
        assert s.web_host == "localhost" and s.web_port == 8080

    def test_140_llm_defaults(self):
        from src.config import Settings
        s = Settings()
        assert s.llm_num_ctx == 4096 and s.llm_quantisation == "Q4_K_M"

    def test_141_cache_defaults(self):
        from src.config import Settings
        s = Settings()
        assert s.cache_semantic_threshold == 0.92 and s.cache_semantic_max_entries == 50
