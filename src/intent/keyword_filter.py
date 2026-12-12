"""Stage 1 intent detection — keyword/regex pre-filter.

Provides ``KeywordFilter`` which rapidly classifies user queries
as *parametric*, *realtime*, or *ambiguous* using pure string
and regex matching — no LLM invocation required.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.config import KeywordFilterConfig


@dataclass(frozen=True)
class IntentResult:
    """Result of a Stage 1 (keyword-filter) scan.

    Attributes:
        signal:          ``"parametric"``, ``"realtime"``, or ``"ambiguous"``.
        matched_phrases: The keyword / regex patterns that matched.
        score:           Number of matched signals (for threshold logic).
    """

    signal: str
    matched_phrases: tuple[str, ...] = ()
    score: int = 0


# Time-bound words that make a real-time reading unambiguous.  A query such as
# "how does the stock market work" matches the real-time word "stock" but is a
# general-knowledge question; it only counts as real-time when one of these
# strong words (or phrases) is also present.
_DEFAULT_STRONG_WORDS = (
    "latest", "today", "tonight", "tomorrow", "yesterday", "now", "current",
    "currently", "recent", "recently", "live", "breaking", "newest", "upcoming",
    "right now", "this week", "this month", "this year", "so far",
)


class KeywordFilter:
    """Rapid pre-filter that classifies prompts without invoking the LLM.

    Matching order (per the architecture):
        1. Real-time exact phrases / single words  → realtime
        2. Parametric exact phrases / single words (>= min_matches) → parametric
        3. Regex overrides (first match wins)
        4. No match → ambiguous (deferred to Stage 2)

    Args:
        cfg: The ``KeywordFilterConfig`` loaded from YAML.
    """

    def __init__(self, cfg: KeywordFilterConfig) -> None:
        # ── Keyword lists ──
        self._parametric_phrases = cfg.parametric_exact_phrases
        self._parametric_words = cfg.parametric_single_words
        self._realtime_phrases = cfg.realtime_exact_phrases
        self._realtime_words = cfg.realtime_single_words
        self._min_matches = cfg.min_matches

        # ── Pre-compile regex patterns (case-insensitive) ──
        self._parametric_regex: list[re.Pattern[str]] = [
            re.compile(p, re.IGNORECASE) for p in cfg.parametric_regex_patterns
        ]
        self._realtime_regex: list[re.Pattern[str]] = [
            re.compile(p, re.IGNORECASE) for p in cfg.realtime_regex_patterns
        ]

        strong = cfg.realtime_strong_words or _DEFAULT_STRONG_WORDS
        self._strong_rx = re.compile(
            r"\b(?:" + "|".join(re.escape(w.lower()) for w in strong) + r")\b"
        )

        # ── Pre-compile wildcard phrase patterns ──
        self._parametric_phrase_rx: list[re.Pattern[str]] = [
            self._compile_phrase(p) for p in cfg.parametric_exact_phrases
        ]
        self._realtime_phrase_rx: list[re.Pattern[str]] = [
            self._compile_phrase(p) for p in cfg.realtime_exact_phrases
        ]

    # ── Public API ─────────────────────────────────────────────────

    def scan(self, prompt: str) -> IntentResult:
        """Evaluate the prompt and emit the Stage-1 signal.

        Args:
            prompt: The raw user query.

        Returns:
            An ``IntentResult`` with the signal and matched details.
        """
        if not prompt or not prompt.strip():
            return IntentResult("ambiguous", [], 0)

        text = prompt.lower().strip()
        tokens = set(text.split())

        # 1) Real-time patterns take priority (architecture §9.2)
        realtime_matches = self._collect_matches(text, tokens, self._realtime_phrase_rx, self._realtime_words, self._realtime_regex)
        param_matches = self._collect_matches(text, tokens, self._parametric_phrase_rx, self._parametric_words, self._parametric_regex)
        if realtime_matches:
            # A general-knowledge pattern ("how does the stock market work")
            # beats a weak real-time word unless the query is time-bound.
            if param_matches and not self._strong_rx.search(text):
                return IntentResult("parametric", tuple(param_matches), len(param_matches))
            return IntentResult("realtime", tuple(realtime_matches), len(realtime_matches))

        # 2) Parametric patterns → could skip Stage 2
        if len(param_matches) >= self._min_matches:
            return IntentResult("parametric", tuple(param_matches), len(param_matches))

        # 3) No match → ambiguous, defer to Stage 2 LLM
        return IntentResult("ambiguous", [], 0)

    # ── Internal helpers ───────────────────────────────────────────

    @staticmethod
    def _compile_phrase(phrase: str) -> re.Pattern[str]:
        """Convert an exact phrase (possibly with ``*`` wildcards) to a regex.

        ``*`` matches any single non-whitespace token (``\\S+``).
        Other regex metacharacters are escaped.
        """
        if "*" not in phrase:
            # Simple substring check — compile as literal for speed
            return re.compile(re.escape(phrase), re.IGNORECASE)

        # Split on ``*``, escape each part, join with ``\\S+``
        parts = [re.escape(p) for p in phrase.split("*")]
        pattern = r"\S+".join(parts)
        return re.compile(pattern, re.IGNORECASE)

    def _collect_matches(
        self,
        text: str,
        tokens: set[str],
        phrase_rxs: list[re.Pattern[str]],
        single_words: tuple[str, ...],
        regex_patterns: list[re.Pattern[str]],
    ) -> list[str]:
        """Collect all matching signals from the given pattern sets."""
        matched: list[str] = []

        # Exact phrases (with wildcard support via regex)
        for rx in phrase_rxs:
            if rx.search(text):
                matched.append(rx.pattern)

        # Single words
        for word in single_words:
            if word.lower() in tokens:
                matched.append(word)

        # Regex overrides
        for rx in regex_patterns:
            if rx.search(text):
                matched.append(rx.pattern)

        return matched
