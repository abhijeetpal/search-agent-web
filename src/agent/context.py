"""Application and per-request contexts for the agent pipeline.

Two lifetimes are kept strictly apart:

* ``AppContext`` — built once per process (per distinct infrastructure
  configuration).  Owns everything that is expensive or must be *shared*
  across requests: keyword filter, search provider chain, page fetcher,
  exact + semantic caches and the default LLM client.  Because the caches
  live here, they survive between requests (FR-08).
* ``RunContext`` — built for every query.  Carries the request's settings,
  token/stage callbacks, cancellation flag, conversation history and its own
  ``PipelineTimer``.  Nothing mutable is shared between two concurrent
  requests, so tokens and timings can no longer leak across tabs (NFR-18).

Node functions reach the active ``RunContext`` through the LangGraph
``config`` (preferred) or, for direct calls such as unit tests, a
``ContextVar``.
"""

from __future__ import annotations

import contextvars
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from src.cache.semantic_cache import SemanticCache
from src.cache.ttl_cache import TTLCache
from src.config import Settings, load_keyword_config
from src.instrumentation.timer import PipelineTimer
from src.intent.keyword_filter import KeywordFilter
from src.intent.llm_classifier import LLMClassifier
from src.llm.client import LLMClient
from src.search.base import SearchProvider
from src.search.chain import FallbackSearch
from src.search.duckduckgo import DuckDuckGoSearch
from src.search.fetcher import PageFetcher
from src.search.searxng import SearxngSearch

logger = logging.getLogger(__name__)


@dataclass
class RunContext:
    """Everything a single pipeline run needs (dependencies + request state)."""

    settings: Settings = field(default_factory=Settings)
    keyword_filter: KeywordFilter | None = None
    llm_classifier: LLMClassifier | None = None
    llm_client: LLMClient | None = None
    search_provider: SearchProvider | None = None
    cache: TTLCache | None = None
    semantic_cache: SemanticCache | None = None
    fetcher: PageFetcher | None = None
    timer: PipelineTimer = field(default_factory=PipelineTimer)

    # ── Per-request state ──
    on_token: Callable[[str], None] | None = None
    on_stage: Callable[[str], None] | None = None
    cancel: threading.Event | None = None
    history: list[dict[str, str]] = field(default_factory=list)

    def stage(self, label: str) -> None:
        """Report a user-visible progress stage (label carries no query text)."""
        if self.on_stage is not None:
            try:
                self.on_stage(label)
            except Exception:  # a broken UI callback must never kill the pipeline
                logger.debug("on_stage callback failed", exc_info=True)
        else:
            import sys

            print(f"  {label}", file=sys.stderr, flush=True)


# ── ContextVar fallback (direct node calls, tests) ─────────────────
_current: contextvars.ContextVar[RunContext | None] = contextvars.ContextVar(
    "rag_run_context", default=None
)


def current_context() -> RunContext:
    """Return the active ``RunContext``, creating an empty one if none is set."""
    ctx = _current.get()
    if ctx is None:
        ctx = RunContext()
        _current.set(ctx)
    return ctx


def set_current_context(ctx: RunContext | None) -> contextvars.Token:
    return _current.set(ctx)


def reset_current_context(token: contextvars.Token) -> None:
    _current.reset(token)


def resolve_context(config: dict | None) -> RunContext:
    """Get the ``RunContext`` from a LangGraph config, else the ContextVar."""
    if config:
        ctx = (config.get("configurable") or {}).get("ctx")
        if ctx is not None:
            return ctx
    return current_context()


# ═══════════════════════════════════════════════════════════════════
#  AppContext
# ═══════════════════════════════════════════════════════════════════


class AppContext:
    """Long-lived, shared infrastructure (see module docstring)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.llm = LLMClient(settings)

        try:
            self.keyword_filter: KeywordFilter | None = KeywordFilter(
                load_keyword_config(
                    settings.keyword_filters_path,
                    min_matches=settings.min_matches_for_parametric_skip,
                )
            )
        except Exception as exc:
            logger.warning("Failed to load keyword filter config: %s", exc)
            self.keyword_filter = None

        providers: list[SearchProvider] = [
            DuckDuckGoSearch(timeout=settings.search_timeout_seconds)
        ]
        if settings.searxng_url:
            providers.append(
                SearxngSearch(settings.searxng_url, timeout=settings.search_timeout_seconds)
            )
        self.search_provider: SearchProvider = (
            providers[0] if len(providers) == 1 else FallbackSearch(providers)
        )

        self.fetcher = PageFetcher(
            top_n=settings.fetch_pages,
            timeout=settings.fetch_timeout_seconds,
            max_chars=settings.fetch_max_chars,
        )
        self.cache: TTLCache = TTLCache(
            default_ttl=float(settings.cache_default_ttl_seconds),
            max_size=settings.cache_max_size,
        )
        self.semantic_cache: SemanticCache | None = (
            SemanticCache(
                similarity_threshold=settings.cache_semantic_threshold,
                max_entries=settings.cache_semantic_max_entries,
            )
            if settings.cache_semantic_threshold > 0
            else None
        )

    # ── Per-request construction ───────────────────────────────────

    def new_run(
        self,
        settings: Settings | None = None,
        *,
        on_token: Callable[[str], None] | None = None,
        on_stage: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[RunContext, bool]:
        """Create a ``RunContext``.  Returns ``(ctx, owns_llm)``.

        When the request overrides LLM parameters (model, temperature, ...)
        a private ``LLMClient`` is created and the caller must ``close()`` it.
        """
        settings = settings or self.settings
        owns_llm = _llm_signature(settings) != _llm_signature(self.settings)
        llm = LLMClient(settings) if owns_llm else self.llm
        ctx = RunContext(
            settings=settings,
            keyword_filter=self.keyword_filter,
            llm_classifier=LLMClassifier(llm),
            llm_client=llm,
            search_provider=self.search_provider,
            cache=self.cache,
            semantic_cache=self.semantic_cache,
            fetcher=self.fetcher,
            on_token=on_token,
            on_stage=on_stage,
            cancel=cancel,
            history=list(history or []),
        )
        return ctx, owns_llm

    def warm_up(self) -> None:
        """Load the model in a background thread (best effort)."""
        if not self.settings.llm_warmup:
            return
        threading.Thread(target=self.llm.warm_up, name="llm-warmup", daemon=True).start()


def _llm_signature(s: Settings) -> tuple:
    return (s.ollama_base_url, s.llm_model_name, s.llm_temperature,
            s.llm_max_tokens, s.llm_num_ctx, s.llm_keep_alive)


def _infra_signature(s: Settings) -> tuple:
    """Fields that determine the shared infrastructure (not per-request knobs)."""
    return (
        s.ollama_base_url, s.keyword_filters_path, s.min_matches_for_parametric_skip,
        s.cache_default_ttl_seconds, s.cache_max_size, s.cache_semantic_threshold,
        s.cache_semantic_max_entries, s.search_timeout_seconds, s.searxng_url,
        s.fetch_pages, s.fetch_timeout_seconds, s.fetch_max_chars,
    )


_apps: dict[tuple, AppContext] = {}
_apps_lock = threading.Lock()


def get_app_context(settings: Settings) -> AppContext:
    """Return the process-wide ``AppContext`` for *settings* (created once)."""
    key = _infra_signature(settings)
    with _apps_lock:
        app = _apps.get(key)
        if app is None:
            app = _apps[key] = AppContext(settings)
        return app
