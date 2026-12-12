"""Stage 2 intent detection — LLM-based intent classifier.

For ambiguous (or realtime-hint) queries, ``LLMClassifier`` invokes the
local Ollama model with a structured JSON prompt to decide whether the
query needs web search and to optionally produce a refined query.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from src.intent.keyword_filter import IntentResult
from src.llm.client import LLMClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClassifierResult:
    """Result of a Stage 2 (LLM) intent classification.

    Attributes:
        needs_search:  ``True`` → real-time / verifiable context needed.
        refined_query: Optimised search query (may equal the original).
        intent_reason: Human-readable explanation (for debug / logging).
    """

    needs_search: bool
    refined_query: str
    intent_reason: str


_CLASSIFICATION_SYSTEM_PROMPT = (
    "You are an intent classifier. Given a user query, decide whether it "
    "requires real-time or verifiable factual information from the web, or "
    "can be answered from parametric (static) knowledge. "
    "If earlier conversation turns are provided, rewrite follow-up questions "
    "into a standalone search query (resolve pronouns and omitted subjects). "
    "Respond ONLY with valid JSON: "
    '{"needs_search": bool, "refined_query": str, "reason": str}.'
)


class LLMClassifier:
    """Uses the local LLM to classify ambiguous queries.

    Args:
        llm_client: An ``LLMClient`` instance connected to Ollama.
    """

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    def classify(
        self,
        prompt: str,
        hint: IntentResult | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> ClassifierResult:
        """Classify the intent of a user query using the LLM.

        Args:
            prompt: The raw user query.
            hint:   Optional Stage-1 result (provides matched phrases
                    to help the LLM understand context).
            history: Optional earlier ``{"role","content"}`` turns, used to
                    turn follow-ups into standalone search queries.

        Returns:
            A ``ClassifierResult`` with the classification decision.

        Note:
            If the LLM returns malformed JSON, the classifier falls back
            to *conservative* defaults: ``needs_search=True`` (better to
            search than hallucinate), ``refined_query=prompt``.
        """
        user_prompt = self._build_user_prompt(prompt, hint, history)

        try:
            raw = self._llm.generate(
                system=_CLASSIFICATION_SYSTEM_PROMPT,
                user=user_prompt,
                json_mode=True,
                max_tokens=160,  # the JSON verdict is tiny; never let it ramble
            )
        except Exception:
            logger.warning("LLM classifier call failed — falling back to search", exc_info=True)
            return ClassifierResult(needs_search=True, refined_query=prompt, intent_reason="LLM fallback")

        data = self._parse_json(raw.text)
        if data is None:
            logger.warning(
                "LLM classifier returned malformed JSON — falling back to search. "
                "Raw: %.200s",
                raw.text,
            )
            return ClassifierResult(needs_search=True, refined_query=prompt, intent_reason="Parse fallback")

        return ClassifierResult(
            needs_search=bool(data.get("needs_search", True)),
            refined_query=str(data.get("refined_query", prompt) or prompt),
            intent_reason=str(data.get("reason", "")),
        )

    # ── Internal helpers ───────────────────────────────────────────

    @staticmethod
    def _build_user_prompt(
        prompt: str,
        hint: IntentResult | None,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        """Build the user message with optional keyword/history context."""
        lines: list[str] = []
        if history:
            lines.append("Earlier conversation:")
            for turn in history[-4:]:
                lines.append(f"  {turn.get('role', 'user')}: {str(turn.get('content', ''))[:200]}")
        lines.append(f"User query: {prompt}")

        if hint is not None and hint.matched_phrases:
            matched = ", ".join(hint.matched_phrases)
            lines.append(f"Keyword analysis: signal={hint.signal}, matched=[{matched}]")

        lines.append(
            "Decide: does this query need a web search to answer accurately?"
        )
        return "\n".join(lines)

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any] | None:
        """Best-effort JSON extraction from LLM output.

        Strips markdown code fences, then attempts ``json.loads``.
        Returns ``None`` on parse failure.
        """
        cleaned = text.strip()

        # Remove markdown code fences if present
        if cleaned.startswith("```"):
            # Find the first { or [
            start = cleaned.find("{")
            if start == -1:
                return None
            cleaned = cleaned[start:]
            end = cleaned.rfind("}")
            if end == -1:
                return None
            cleaned = cleaned[: end + 1]

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return None
