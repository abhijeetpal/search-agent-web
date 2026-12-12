"""Unit tests for KeywordFilter — Stage 1 intent detection (RAG-502).

Covers KW-001 through KW-012.
"""
from __future__ import annotations

import re

import pytest

from src.config import KeywordFilterConfig
from src.intent.keyword_filter import IntentResult, KeywordFilter


class TestKeywordFilter:
    """KW-001–KW-012: Keyword/regex pre-filter (Stage 1)."""

    def test_kw_001_realtime_exact_phrase(self, keyword_filter: KeywordFilter) -> None:
        """Real-time exact phrase triggers 'realtime' signal."""
        result = keyword_filter.scan("what is the latest news on AI")
        assert result.signal == "realtime"
        assert len(result.matched_phrases) >= 1
        assert result.score >= 1

    def test_kw_002_realtime_single_word(self, keyword_filter: KeywordFilter) -> None:
        """Real-time single word triggers 'realtime'."""
        result = keyword_filter.scan("stock price of AAPL")
        assert result.signal == "realtime"
        assert result.score >= 1

    def test_kw_003_parametric_exact_phrase(self, keyword_filter: KeywordFilter) -> None:
        """Parametric phrase >= min_matches → 'parametric'."""
        result = keyword_filter.scan("what is the capital of France")
        assert result.signal == "parametric"
        assert result.score >= 1

    def test_kw_004_parametric_single_word(self, keyword_filter: KeywordFilter) -> None:
        """Parametric single word triggers 'parametric'."""
        result = keyword_filter.scan("explain gravity")
        assert result.signal == "parametric"

    def test_kw_005_ambiguous_no_match(self, keyword_filter: KeywordFilter) -> None:
        """No keyword match returns 'ambiguous'."""
        result = keyword_filter.scan("xyzzy zork midgaard")
        assert result.signal == "ambiguous"
        assert len(result.matched_phrases) == 0
        assert result.score == 0

    @pytest.mark.parametrize("blank", ["", "   ", "\t\n", "\r\n"])
    def test_kw_006_empty_prompt(self, keyword_filter: KeywordFilter, blank: str) -> None:
        """Empty/blank prompt yields 'ambiguous'."""
        result = keyword_filter.scan(blank)
        assert result.signal == "ambiguous"
        assert result.score == 0

    def test_kw_007_wildcard_phrase(self, keyword_filter: KeywordFilter) -> None:
        """Wildcard '*' matches any single token."""
        result = keyword_filter.scan("what does quantum mean")
        assert result.score >= 1

    @pytest.mark.parametrize("prompt", [
        "WHAT IS THE CAPITAL OF FRANCE",
        "What Is The Capital Of France",
        "what is the capital of france",
    ])
    def test_kw_008_case_insensitivity(
        self, keyword_filter: KeywordFilter, prompt: str,
    ) -> None:
        """All matching is case-insensitive."""
        assert keyword_filter.scan(prompt).signal == "parametric"

    def test_kw_009_realtime_priority(self, keyword_filter: KeywordFilter) -> None:
        """When both match, realtime wins."""
        result = keyword_filter.scan("what is the latest news on AI")
        assert result.signal == "realtime"

    def test_kw_011_malformed_regex(self) -> None:
        """Invalid regex pattern raises re.error."""
        with pytest.raises(re.error):
            KeywordFilter(KeywordFilterConfig(parametric_regex_patterns=("[invalid",)))

    def test_kw_012_min_matches_threshold(self) -> None:
        """Below min_matches → ambiguous (not parametric)."""
        cfg = KeywordFilterConfig(
            parametric_single_words=("define", "meaning"),
            min_matches=3,
        )
        kf = KeywordFilter(cfg)
        result = kf.scan("define meaning of life")
        assert result.signal == "ambiguous"

    # ── IntentResult dataclass tests ─────────────────────────────

    def test_intent_result_defaults(self) -> None:
        """IntentResult default values."""
        r = IntentResult("realtime")
        assert r.matched_phrases == ()
        assert r.score == 0

    def test_intent_result_frozen(self) -> None:
        """IntentResult is immutable."""
        r = IntentResult("parametric", ("define",), 1)
        with pytest.raises(AttributeError):
            r.signal = "realtime"  # type: ignore[misc]

    def test_intent_result_full_constructor(self) -> None:
        """IntentResult accepts all fields."""
        r = IntentResult("realtime", ("news", "latest"), 2)
        assert r.signal == "realtime"
        assert r.matched_phrases == ("news", "latest")
        assert r.score == 2
    def test_kw_010_regex_pattern(self, keyword_filter: KeywordFilter) -> None:
        """Regex patterns in config match correctly."""
        result = keyword_filter.scan("who wrote the theory of relativity")
        assert result.signal == "parametric"
