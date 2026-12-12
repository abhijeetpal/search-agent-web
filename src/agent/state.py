"""Agent state — typed pipeline state for the LangGraph.

Defines ``AgentState``, the single typed dictionary that flows through
all graph nodes.  Every field is optional (``total=False``) so nodes
can fill fields progressively.
"""

from __future__ import annotations

from typing import TypedDict

from src.search.base import SearchResult


class AgentState(TypedDict, total=False):
    """Complete pipeline state for the RAG agent.

    Nodes read from and write to this dict as they execute.  LangGraph
    merges returned dicts automatically.

    Attributes:
        user_prompt:        Raw user input.
        kw_signal:          Stage-1 signal (parametric / realtime / ambiguous).
        kw_matched_phrases: Keywords / patterns that triggered in Stage 1.
        needs_search:       Stage-2 LLM decision (True / False / None).
        refined_query:      LLM-optimised search query.
        intent_reason:      Human-readable classification explanation.
        query_used:         Query actually sent to search (refined or original).
        search_results:     Structured results from the search provider.
        search_error:       Error message if search failed, else empty string.
        context_block:      Formatted RAG context block or fallback disclaimer.
        answer:             Final grounded answer text.
        citations:          List of (title, url) tuples extracted from the answer.
        start_time:         ``time.monotonic()`` at pipeline start.
        latency_budget_ms:  Budget in milliseconds (default 15 000 for NFR-01).
    """

    # ── Input ──
    user_prompt: str

    # ── Intent Detection (Stage 1: keyword filter) ──
    kw_signal: str
    kw_matched_phrases: list[str]

    # ── Intent Detection (Stage 2: LLM classifier) ──
    needs_search: bool
    refined_query: str
    intent_reason: str

    # ── Search ──
    query_used: str
    search_results: list[SearchResult]
    search_error: str

    # ── Context (RAG injection) ──
    context_block: str

    # ── Answer ──
    answer: str
    citations: list[tuple[str, str]]

    # ── Metadata ──
    start_time: float
    latency_budget_ms: int
    timing: dict[str, float]  # Per-stage timing summary (FR-10)
