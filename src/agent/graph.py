"""LangGraph graph definition for the RAG agent pipeline.

``build_graph()`` wires the node functions into a ``StateGraph`` with
intent-gated conditional edges.  ``run_agent()`` is the entry point used by
the CLI and the web server: it creates a fresh ``RunContext`` for every call
(sharing only the long-lived ``AppContext`` infrastructure) and returns the
final ``AgentState``.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable

from langgraph.graph import END, StateGraph

from src.agent.context import (
    AppContext,
    get_app_context,
    reset_current_context,
    set_current_context,
)
from src.agent.nodes import (
    build_context,
    execute_search,
    route_intent,
    synthesize_answer,
)
from src.agent.state import AgentState
from src.config import Settings

logger = logging.getLogger(__name__)

_graph = None
_graph_lock = threading.Lock()


def build_graph():
    """Build and return the compiled LangGraph for the RAG pipeline.

    Graph flow::

        START → route_intent
            ├── (needs_search=False) → build_context → synthesize_answer → END
            └── (needs_search=True)  → execute_search → build_context → synthesize_answer → END

    The graph holds no dependencies; they arrive per run through
    ``config["configurable"]["ctx"]`` (a ``RunContext``).
    """
    builder = StateGraph(AgentState)

    builder.add_node("route_intent", route_intent)
    builder.add_node("execute_search", execute_search)
    builder.add_node("build_context", build_context)
    builder.add_node("synthesize_answer", synthesize_answer)

    builder.set_entry_point("route_intent")
    builder.add_conditional_edges(
        "route_intent",
        _decide_search_path,
        {"search": "execute_search", "no_search": "build_context"},
    )
    builder.add_edge("execute_search", "build_context")
    builder.add_edge("build_context", "synthesize_answer")
    builder.add_edge("synthesize_answer", END)

    return builder.compile()


def _get_graph():
    """Compile the (stateless) graph once and reuse it."""
    global _graph
    if _graph is None:
        with _graph_lock:
            if _graph is None:
                _graph = build_graph()
    return _graph


def run_agent(
    prompt: str,
    settings: Settings,
    on_token: Callable[[str], None] | None = None,
    *,
    on_stage: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
    history: list[dict[str, str]] | None = None,
    app: AppContext | None = None,
) -> AgentState:
    """Run the pipeline for one query and return the final state.

    Args:
        prompt:   The user's query.
        settings: Settings for this request (may override model, temperature…).
        on_token: Called with each streamed answer token (FR-07).
        on_stage: Called with a progress label for each pipeline stage (FR-21).
        cancel:   Set to abort generation early (client disconnected).
        history:  Prior ``{"role","content"}`` turns for follow-up questions.
        app:      Shared infrastructure; defaults to the process-wide instance
                  for *settings*, so caches persist across calls.
    """
    app = app or get_app_context(settings)
    max_turns = max(0, settings.history_max_turns) * 2
    ctx, owns_llm = app.new_run(
        settings, on_token=on_token, on_stage=on_stage, cancel=cancel,
        history=(history or [])[-max_turns:] if max_turns else [],
    )

    initial: AgentState = {
        "user_prompt": prompt,
        "kw_signal": "",
        "kw_matched_phrases": [],
        "refined_query": "",
        "intent_reason": "",
        "query_used": "",
        "search_results": [],
        "search_error": "",
        "context_block": "",
        "answer": "",
        "citations": [],
        "start_time": time.monotonic(),
        "latency_budget_ms": 15_000,
    }

    token = set_current_context(ctx)  # fallback for helpers that call current_context()
    try:
        result: AgentState = _get_graph().invoke(
            initial, config={"configurable": {"ctx": ctx}}
        )
        timing = ctx.timer.summary()
        if timing:
            result["timing"] = timing
            logger.info("Pipeline timing: %s", json.dumps(timing))
        return result
    except Exception as exc:
        logger.error("Pipeline execution failed: %s", exc, exc_info=True)
        initial["answer"] = (
            "I encountered an error while processing your query. "
            f"Details: {exc}"
        )
        return initial
    finally:
        reset_current_context(token)
        if owns_llm and ctx.llm_client is not None:
            ctx.llm_client.close()


def _decide_search_path(state: AgentState) -> str:
    """Router: decide whether to execute a search or skip to context building."""
    return "search" if state.get("needs_search") else "no_search"
