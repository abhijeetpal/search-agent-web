"""Graph node functions for the RAG agent pipeline.

Each node receives the current ``AgentState`` plus the LangGraph config and
returns a partial state update.  Dependencies and per-request state come from
the ``RunContext`` (see ``src.agent.context``) — there is no module-level
mutable state, so concurrent requests cannot interfere with each other.

Pipeline (architecture v4.0)::

    route_intent ──(needs_search)──▶ execute_search ─┐
         └──────────(parametric)──────────────────────┴▶ build_context ▶ synthesize_answer

* Stage 1 (keyword filter) answers *parametric* queries immediately.
* A *real-time* keyword hit goes straight to search — Stage 2 is skipped
  (FR-09: the search starts without waiting for an LLM classification).
* Only *ambiguous* queries (and short follow-ups) pay for a Stage 2 LLM call.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime

from langchain_core.runnables import RunnableConfig

from src.agent.context import RunContext, current_context, resolve_context
from src.agent.prompts import (
    ANSWER_PARAMETRIC_SYSTEM,
    ANSWER_SYNTHESIS_GROUNDED_SYSTEM,
    ANSWER_SYNTHESIS_NO_CONTEXT_USER,
    ANSWER_SYNTHESIS_USER_TEMPLATE,
    DATE_LINE,
)
from src.agent.state import AgentState
from src.cache.semantic_cache import SemanticCache
from src.cache.ttl_cache import TTLCache
from src.exceptions import SearchError
from src.instrumentation.timer import PipelineTimer
from src.intent.keyword_filter import IntentResult, KeywordFilter
from src.intent.llm_classifier import ClassifierResult, LLMClassifier
from src.llm.client import LLMClient
from src.search.base import SearchProvider, SearchResult

logger = logging.getLogger(__name__)

# A realtime query this short, in a conversation, is probably a follow-up
# ("and tomorrow?") and needs Stage 2 to become a standalone search query.
_FOLLOWUP_MAX_WORDS = 6


def configure_deps(
    *,
    keyword_filter: KeywordFilter | None = None,
    llm_classifier: LLMClassifier | None = None,
    llm_client: LLMClient | None = None,
    search_provider: SearchProvider | None = None,
    cache: TTLCache | None = None,
    semantic_cache: SemanticCache | None = None,
    timer: PipelineTimer | None = None,
) -> None:
    """Set dependencies on the *current* ``RunContext`` (for direct node calls/tests).

    ``run_agent`` builds its own context and does not use this.  ``None``
    arguments leave the existing value untouched.
    """
    ctx = current_context()
    updates = {
        "keyword_filter": keyword_filter, "llm_classifier": llm_classifier,
        "llm_client": llm_client, "search_provider": search_provider,
        "cache": cache, "semantic_cache": semantic_cache, "timer": timer,
    }
    for name, value in updates.items():
        if value is not None:
            setattr(ctx, name, value)


# ═══════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════


def _cache_key(query: str) -> str:
    """One normalised key shared by every cache read/write path."""
    return "search:" + re.sub(r"\s+", " ", query.strip().lower()).rstrip("?!. ")


def _today() -> str:
    return datetime.now().strftime("%A, %d %B %Y")


_FILLER_PREFIX = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+|would you\s+)*"
    r"(?:tell me|show me|give me|find me|search for|look up|search)\s+",
    re.IGNORECASE,
)
_RECENCY_WORDS = re.compile(r"\b(latest|news|current|recent|newest|update[s]?)\b", re.IGNORECASE)


def heuristic_query(prompt: str) -> str:
    """Cheap, LLM-free search-query refinement for real-time keyword hits."""
    q = re.sub(r"\s+", " ", prompt).strip().rstrip("?!. ")
    q = _FILLER_PREFIX.sub("", q)
    if _RECENCY_WORDS.search(q) and not re.search(r"\b(19|20)\d{2}\b", q):
        q = f"{q} {datetime.now().year}"
    return q or prompt


def _timed_start(ctx: RunContext, name: str) -> None:
    ctx.timer.start(name)


def _timed_stop(ctx: RunContext, name: str) -> None:
    ctx.timer.stop(name)


# ═══════════════════════════════════════════════════════════════════
#  Node functions
# ═══════════════════════════════════════════════════════════════════


def route_intent(state: AgentState, config: RunnableConfig = None) -> dict:
    """Node: Stage 1 keyword filter, then Stage 2 LLM classifier when needed."""
    ctx = resolve_context(config)
    _timed_start(ctx, "keyword_filter")

    prompt = state.get("user_prompt", "")
    if not prompt:
        _timed_stop(ctx, "keyword_filter")
        return _search_not_needed(prompt, "Empty prompt — no answer needed.")

    kw_signal, kw_matched = "ambiguous", []
    if ctx.keyword_filter is not None:
        kw_result: IntentResult = ctx.keyword_filter.scan(prompt)
        kw_signal, kw_matched = kw_result.signal, list(kw_result.matched_phrases)
        logger.debug("Stage 1: signal=%s matched=%s", kw_signal, kw_matched)
    _timed_stop(ctx, "keyword_filter")

    if kw_signal == "parametric":
        ctx.stage("📋 General-knowledge question — skipping web search")
        return {
            "kw_signal": kw_signal,
            "kw_matched_phrases": kw_matched,
            "needs_search": False,
            "refined_query": prompt,
            "intent_reason": f"Keyword match: parametric ({', '.join(kw_matched)})",
        }

    is_followup = bool(ctx.history) and len(prompt.split()) <= _FOLLOWUP_MAX_WORDS
    if kw_signal == "realtime" and not is_followup:
        # FR-09: no LLM round-trip before the search can start.
        ctx.stage("🌐 Real-time question — searching the web")
        return {
            "kw_signal": kw_signal,
            "kw_matched_phrases": kw_matched,
            "needs_search": True,
            "refined_query": heuristic_query(prompt),
            "intent_reason": f"Keyword match: realtime ({', '.join(kw_matched)})",
        }

    ctx.stage("🤔 Analysing the question…")
    hint = IntentResult(kw_signal, tuple(kw_matched), len(kw_matched))
    return _run_stage2(ctx, prompt, hint)


def execute_search(state: AgentState, config: RunnableConfig = None) -> dict:
    """Node: cache lookup → live search → page enrichment → cache store.

    Failures are reported through ``search_error`` and never raised
    (graceful degradation, NFR-02).
    """
    ctx = resolve_context(config)
    _timed_start(ctx, "web_search")
    try:
        return _search(ctx, state)
    finally:
        _timed_stop(ctx, "web_search")


def _search(ctx: RunContext, state: AgentState) -> dict:
    query = (state.get("refined_query") or state.get("user_prompt", "")).strip()
    if not query:
        return {"query_used": "", "search_results": [], "search_error": "Empty query."}

    cache, semantic_cache = ctx.cache, ctx.semantic_cache
    key = _cache_key(query)

    if cache is not None:
        try:
            cached = cache.get(key)
            if cached is not None:
                ctx.stage("📦 Using cached search results")
                return {"query_used": query, "search_results": cached, "search_error": ""}
        except Exception:
            logger.warning("Cache read failed — proceeding to live search", exc_info=True)

    if semantic_cache is not None:
        try:
            sem_cached = semantic_cache.get(query)
        except Exception:
            logger.warning("Semantic cache read failed", exc_info=True)
            sem_cached = None
        if sem_cached is not None:
            ctx.stage("🌀 Reusing results from a similar earlier question")
            if cache is not None:
                cache.put(key, sem_cached)  # promote to exact cache
            return {"query_used": query, "search_results": sem_cached, "search_error": ""}

    if ctx.search_provider is None:
        return {"query_used": query, "search_results": [], "search_error": "No search provider configured."}

    elapsed_ms = (time.monotonic() - state.get("start_time", time.monotonic())) * 1000
    if elapsed_ms > state.get("latency_budget_ms", 15_000):
        # Informational only: skipping the search here silently degraded
        # answers whenever the model was cold, so we just record it.
        logger.warning("Latency budget already exceeded (%.0f ms) before search", elapsed_ms)

    ctx.stage("🌍 Searching the web…")
    try:
        results = ctx.search_provider.search(query, top_k=ctx.settings.search_top_k)
    except SearchError as exc:
        logger.warning("Search failed: %s", exc)
        return {"query_used": query, "search_results": [], "search_error": str(exc)}
    except Exception as exc:  # defensive: provider bugs must not crash the run
        logger.warning("Unexpected search error: %s", exc, exc_info=True)
        return {"query_used": query, "search_results": [], "search_error": f"Unexpected search error: {exc}"}

    if results and ctx.fetcher is not None and ctx.fetcher.enabled:
        ctx.stage("📄 Reading top results…")
        try:
            results = ctx.fetcher.enrich(results)
        except Exception:
            logger.warning("Page enrichment failed — using snippets only", exc_info=True)

    if results:  # never cache empty/failed lookups
        for store, label in ((cache, "cache"), (semantic_cache, "semantic cache")):
            if store is None:
                continue
            try:
                if store is cache:
                    store.put(key, results)
                else:
                    store.put(query, results)
            except Exception:
                logger.warning("%s write failed — continuing", label, exc_info=True)

    return {"query_used": query, "search_results": results, "search_error": ""}


def build_context(state: AgentState, config: RunnableConfig = None) -> dict:
    """Node: format search results (or a fallback note) into the RAG context block."""
    ctx = resolve_context(config)
    _timed_start(ctx, "context_building")
    try:
        results = state.get("search_results", [])
        error = state.get("search_error", "")

        if not results:
            if error:
                text = (
                    f"[Web search was unavailable: {error}]\n\n"
                    "The assistant should answer from general knowledge "
                    "and acknowledge the limitation."
                )
            else:
                text = (
                    "[No search results retrieved.]\n\n"
                    "The assistant should answer from general knowledge."
                )
            return {"context_block": text}

        lines = [f"Web search results retrieved on {_today()}:"]
        for i, result in enumerate(results, start=1):
            lines.append("")
            lines.append(f"Source {i}: {result.title or 'Untitled'}")
            if result.url:
                lines.append(f"  URL: {result.url}")
            lines.append(f"  Summary: {result.snippet or '(No excerpt available)'}")
            if result.content:
                lines.append(f"  Page text: {result.content}")
        return {"context_block": "\n".join(lines)}
    finally:
        _timed_stop(ctx, "context_building")


def synthesize_answer(state: AgentState, config: RunnableConfig = None) -> dict:
    """Node: generate the answer (streamed) and extract/attach citations."""
    ctx = resolve_context(config)
    llm = ctx.llm_client
    if llm is None:
        return {"answer": "LLM client not configured.", "citations": []}

    _timed_start(ctx, "answer_generation")
    prompt = state.get("user_prompt", "")
    results = state.get("search_results", [])
    searched = bool(state.get("needs_search"))
    today = _today()

    if results:
        ctx.stage(f"✍️ Writing answer from {len(results)} sources…")
        system = ANSWER_SYNTHESIS_GROUNDED_SYSTEM.format(today=today)
        user_message = ANSWER_SYNTHESIS_USER_TEMPLATE.format(
            context_block=state.get("context_block", ""), user_prompt=prompt
        )
    elif searched:
        ctx.stage("🧠 No web results — answering from model knowledge")
        system = ANSWER_PARAMETRIC_SYSTEM + DATE_LINE.format(today=today)
        user_message = ANSWER_SYNTHESIS_NO_CONTEXT_USER.format(user_prompt=prompt)
    else:
        ctx.stage("🧠 Answering from model knowledge")
        system = ANSWER_PARAMETRIC_SYSTEM + DATE_LINE.format(today=today)
        user_message = f"User question: {prompt}"

    # Answer length cap: keeps replies inside the latency budget on slow hardware.
    extra: dict = {"max_tokens": min(ctx.settings.llm_max_tokens, ctx.settings.answer_max_tokens)}
    # Only pass optional kwargs when used (keeps simple LLM stand-ins working).
    if ctx.history:
        extra["history"] = ctx.history
    if ctx.cancel is not None:
        extra["cancel"] = ctx.cancel

    try:
        result = llm.generate(
            system=system, user=user_message, stream=True,
            on_token=ctx.on_token, **extra,
        )
    except Exception as exc:
        logger.error("LLM answer generation failed: %s", exc)
        _timed_stop(ctx, "answer_generation")
        return {
            "answer": "I'm sorry, I encountered an error while generating a response. Please try again.",
            "citations": [],
        }

    citations = _extract_citations(result.text, results)
    if not citations and results:
        # The model didn't use [source N] markers — still show what was retrieved.
        citations = [(r.title, r.url) for r in results if r.url]

    _timed_stop(ctx, "answer_generation")
    return {"answer": result.text.strip(), "citations": citations}


# ═══════════════════════════════════════════════════════════════════
#  Internal helpers
# ═══════════════════════════════════════════════════════════════════


def _run_stage2(ctx: RunContext, prompt: str, hint: IntentResult | None) -> dict:
    """Run the Stage 2 LLM classifier and return a state update."""
    signal = hint.signal if hint else "ambiguous"
    matched = list(hint.matched_phrases) if hint else []

    def fallback(reason: str) -> dict:
        return {
            "kw_signal": signal, "kw_matched_phrases": matched,
            "needs_search": True, "refined_query": heuristic_query(prompt),
            "intent_reason": reason,
        }

    classifier = ctx.llm_classifier
    if classifier is None:
        return fallback("No LLM classifier — defaulting to search.")

    _timed_start(ctx, "llm_classification")
    try:
        if ctx.history:
            cls: ClassifierResult = classifier.classify(prompt, hint=hint, history=ctx.history)
        else:
            cls = classifier.classify(prompt, hint=hint)
    except Exception as exc:
        logger.warning("Stage 2 classifier failed — defaulting to search: %s", exc)
        return fallback("Classifier error — fallback to search.")
    finally:
        _timed_stop(ctx, "llm_classification")

    return {
        "kw_signal": signal,
        "kw_matched_phrases": matched,
        "needs_search": cls.needs_search,
        "refined_query": cls.refined_query or prompt,
        "intent_reason": cls.intent_reason,
    }


def _search_not_needed(prompt: str, reason: str) -> dict:
    return {
        "kw_signal": "parametric",
        "kw_matched_phrases": [],
        "needs_search": False,
        "refined_query": prompt,
        "intent_reason": reason,
    }


def _extract_citations(
    text: str,
    search_results: list[SearchResult],
) -> list[tuple[str, str]]:
    """Return ``(title, url)`` for each ``[source N]`` marker found in *text*."""
    indices: set[int] = set()
    for match in re.finditer(r"\[source\s+(\d+)\]", text, re.IGNORECASE):
        idx = int(match.group(1)) - 1
        if 0 <= idx < len(search_results):
            indices.add(idx)
    return [(search_results[i].title, search_results[i].url) for i in sorted(indices)]
