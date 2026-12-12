"""Unit tests for LLMClassifier — Stage 2 intent detection (RAG-502).

Covers IC-001 through IC-004.
"""
from __future__ import annotations

from src.intent.keyword_filter import IntentResult
from src.intent.llm_classifier import ClassifierResult, LLMClassifier


class TestLLMClassifier:
    """IC-001–IC-004: LLM-based intent classifier."""

    # ── IC-001: Valid JSON parsed ───────────────────────────────

    def test_ic_001_valid_json(self, mock_llm_client) -> None:
        """Valid JSON → ClassifierResult."""
        classifier = LLMClassifier(mock_llm_client)
        result = classifier.classify("test query")
        assert isinstance(result, ClassifierResult)
        assert result.needs_search is True
        assert result.refined_query == "test query"
        assert len(result.intent_reason) > 0

    # ── IC-002: Malformed JSON fallback ─────────────────────────

    def test_ic_002_malformed_json_fallback(self, mock_llm_client_malformed) -> None:
        """Malformed JSON → needs_search=True, refined=original."""
        classifier = LLMClassifier(mock_llm_client_malformed)
        result = classifier.classify("my original query")
        assert result.needs_search is True
        assert result.refined_query == "my original query"
        assert result.intent_reason == "Parse fallback"

    # ── IC-003: LLM exception fallback ──────────────────────────

    def test_ic_003_llm_exception_fallback(self, mock_llm_client_error) -> None:
        """LLM raises → needs_search=True."""
        classifier = LLMClassifier(mock_llm_client_error)
        result = classifier.classify("test query")
        assert result.needs_search is True
        assert result.refined_query == "test query"
        assert result.intent_reason == "LLM fallback"

    # ── IC-004: Stage-1 hints forwarded ─────────────────────────

    def test_ic_004_stage1_hints_forwarded(self, mock_llm_client) -> None:
        """Stage-1 hint context included in prompt."""
        classifier = LLMClassifier(mock_llm_client)
        hint = IntentResult("realtime", ("latest news",), 1)
        # classify calls build_user_prompt internally
        prompt = classifier._build_user_prompt("test query", hint)
        assert "Keyword analysis: signal=realtime" in prompt
        assert "matched=[latest news]" in prompt

    # ── Without hints ────────────────────────────────────────────

    def test_classify_without_hint(self, mock_llm_client) -> None:
        """classify works when hint is None."""
        classifier = LLMClassifier(mock_llm_client)
        result = classifier.classify("some query", hint=None)
        assert isinstance(result, ClassifierResult)

    # ── _build_user_prompt without hint ──────────────────────────

    def test_build_user_prompt_no_hint(self) -> None:
        """Prompt without hint does not include keyword analysis."""
        prompt = LLMClassifier._build_user_prompt("hello", None)
        assert "Keyword analysis" not in prompt
        assert "hello" in prompt

    # ── _parse_json handles markdown fences ──────────────────────

    def test_parse_json_markdown_fence(self) -> None:
        """parse_json strips markdown code fences."""
        from src.intent.llm_classifier import LLMClassifier as C
        text = "```json\n{\"needs_search\": true}\n```"
        data = C._parse_json(text)
        assert data is not None
        assert data.get("needs_search") is True

    def test_parse_json_invalid(self) -> None:
        """parse_json returns None for invalid input."""
        from src.intent.llm_classifier import LLMClassifier as C
        assert C._parse_json("not json at all") is None
        assert C._parse_json("") is None
