# Low-Level Design Document: Local Web Search RAG Agent

## Version History

| Version | Date | Author | Description |
| :--- | :--- | :--- | :--- |
| 1.0 | 2026-11-01 | Software Engineer | Initial LLD — class diagrams, API contracts, data structures, implementation notes |
| 1.1 | 2026-11-01 | AI FDE | Added intent/ modules (keyword_filter, llm_classifier), llm/client, prompt templates. Updated agent/state, agent/nodes, agent/graph. Restored document integrity. |
| 2.0 | 2026-11-07 | QA Engineer | Added Phase 2 latency optimisation: streaming token output, parallel search & inference, semantic caching, pipeline instrumentation, model quantisation. Updated duckduckgo provider (httpx.html), updated LLM client for gemma4 and configurable quantisation. |
| 3.0 | 2026-11-07 | Senior Backend Engineer | Aligned with architecture v2.0 — added technology stack mapping, modularity/swappability section, quantisation config in Settings & LLMClient, dedicated FR-09 parallel search design, keyword filter edge-case table, and per-step instrumentation integration. |
| 4.0 | 2026-11-08 | Solutions Architect | Added Phase 3 Material Web UI — ASGI web server (server.py), static frontend assets (index.html, style.css, app.js), SSE streaming to browser, settings panel, session isolation, and UI cold-start performance budget. |
| 6.0 | 2026-12-12 | Solutions Architect | Aligned with architecture v4.0: `AppContext`/`RunContext` replace module-level state (§3.18); real-time hits skip Stage 2 (§9.3); `PageFetcher`, SearXNG and `FallbackSearch`; DDG hardening; grounded/parametric prompts with date; thread-safe `POST /stream` with cancellation; `think:false`/`keep_alive`/warm-up; conversation history; timer on `perf_counter`; storage split in `app.js`; evaluation harness. Completed previously truncated sections (§2, §3.5, §3.12). |
| 5.0 | 2026-11-08 | Senior Frontend Developer | Aligned with architecture v3.0 & business-requirements v3.0 — added Material Design Component System design, theme token schema, localStorage schemas for history/settings, SSE stage frame protocol, WCAG 2.1 AA accessibility checklist, responsive breakpoint contract, UI sequence diagram, and Cold-Start performance budget in Latency table. |

---

## 1. Purpose & Scope

This document provides the **low-level design** for the Local Web Search RAG Agent project. It translates `docs/architecture.md` and `docs/project-plan.md` into concrete **class definitions, interface contracts, data structures, error-handling strategies, and implementation notes** for every module.

**Scope:** All code files under `src/`, plus `config/`, `requirements.txt`, `setup.py`, and `README.md`.

**Not in scope:** Build tooling (CI), Dockerfiles, deployment scripts.

---

## 2. Directory Structure (Concrete)

```
search-agent-web/
├── src/
│   ├── __init__.py                  # Package marker; empty
│   ├── __main__.py                  # Entry: python -m src → ui/cli.py main
│   ├── config.py                    # Central configuration loader
│   ├── agent/
│   │   ├── __init__.py              # Exports: AgentState, build_graph, run_agent
│   │   ├── context.py               # AppContext (shared infra) + RunContext (per request) — v4.0
│   │   ├── graph.py                 # LangGraph StateGraph definition + compile
│   │   ├── nodes.py                 # Pure node functions (intent routing, search, context, answer)
│   │   └── state.py                 # TypedDict AgentState for pipeline fields
│   ├── intent/
│   │   ├── __init__.py              # Exports: KeywordFilter, IntentResult, LLMClassifier
│   │   ├── keyword_filter.py        # Stage 1: regex/keyword pre-filter
│   │   └── llm_classifier.py        # Stage 2: LLM-based intent classifier
│   ├── llm/
│   │   ├── __init__.py              # Exports: LLMClient, GenerationResult, LLMError
│   │   └── client.py                # Ollama HTTP client (streaming + classification)
│   ├── search/
│   │   ├── __init__.py              # Exports: SearchResult, SearchProvider, DuckDuckGoSearch
│   │   ├── base.py                  # Protocol for swappable search providers
│   │   ├── duckduckgo.py            # DuckDuckGo provider (httpx HTML endpoint; uddg decode, retry, challenge detect)
│   │   ├── searxng.py               # Optional SearXNG provider (JSON API)
│   │   ├── chain.py                 # FallbackSearch — ordered provider chain
│   │   └── fetcher.py               # PageFetcher — page text extraction (stdlib html.parser)
│   ├── cache/
│   │   ├── __init__.py              # Exports: TTLCache, SemanticCache
│   │   ├── ttl_cache.py             # Thread-safe TTL-based in-memory exact-match cache
│   │   └── semantic_cache.py        # Embedding-based semantic cache (FR-08)
│   ├── instrumentation/
│   │   ├── __init__.py              # Exports: PipelineTimer
│   │   └── timer.py                 # Per-step wall-clock tracking (FR-10, NFR-12)
│   └── ui/
│       ├── __init__.py              # Exports: run_cli, format_response, create_app, start_server
│       ├── cli.py                   # argparse CLI entry point (streaming output)
│       ├── server.py                # ASGI web server (FastAPI/Starlette) — FR-11
│       └── static/                  # Web UI static assets — FR-12 to FR-21
│           ├── index.html           # Main page (Material Design layout)
│           ├── style.css            # All styles + theme tokens (~15 KB)
│           └── app.js               # SSE client, history, settings, theme (~12 KB)
├── config/
│   └── keyword_filters.yaml         # Stage 1 keyword/regex patterns
├── scripts/
│   └── bench.py                     # Routing / latency benchmark (offline + --live)
├── tests/
│   ├── __init__.py
│   ├── conftest.py                  # Shared fixtures / mocks
│   ├── eval/golden_queries.yaml     # 40-query routing golden set
│   ├── test_architecture_v4.py      # Contexts, SSE bridge, fetcher, DDG, intent (v4.0)
│   ├── test_eval_routing.py         # Stage-1 accuracy regression guard
│   └── test_*.py                    # Per-module suites (see §8)
├── requirements.txt
├── setup.py / pyproject.toml        # `[semantic]` extra = sentence-transformers
└── README.md
```

> v4.0 additions under `src/`: `agent/context.py`, `agent/prompts.py` (previously only described), `search/{searxng,chain,fetcher}.py`.

---

## 2a. Technology Stack — Concrete Mapping

Maps architecture v2.0 §2 technology decisions to concrete source files, versions, and configuration knobs.

| Layer | Component | Technology | LLD Reference | Config Knobs |
| :--- | :--- | :--- | :--- | :--- |
| **Presentation** | CLI + Web UI | `argparse` (CLI) + **FastAPI**/**Starlette** (web server) + vanilla HTML/CSS/JS (frontend) | §3.15 (CLI), §3.16 (server.py), §3.17 (static/) | `ui_stream`, `ui_show_citations`, `web_host`, `web_port`, `web_cors_origin` |
| **Orchestration** | Agent Framework | **LangGraph** `StateGraph` + `CompiledGraph` | §3.11 (graph.py), §3.10 (nodes.py) | `latency_budget_ms` in `AgentState` |
| **LLM Engine** | Local Inference | **Ollama** `/api/chat` (JSON/streaming) | §3.9 (client.py) | `ollama_base_url`, `llm_model_name`, `llm_quantisation`, `llm_temperature`, `llm_max_tokens`, `llm_num_ctx`, `llm_think`, `llm_keep_alive`, `llm_warmup` |
| **Intent Stage 1** | Keyword Pre-Filter | **`re`** regex + YAML dictionary | §3.7 (keyword_filter.py) | `keyword_filters_path`, `min_matches_for_parametric_skip` |
| **Intent Stage 2** | LLM Classifier | Ollama JSON-mode classification | §3.8 (llm_classifier.py) | — (uses LLM config) |
| **Web Search** | Search Engine | **DuckDuckGo** HTML endpoint (`httpx` POST) + optional SearXNG via `FallbackSearch` | §3.3, §3.4 | `search_top_k`, `search_timeout_seconds`, `searxng_url` |
| **Page text** | Retrieval enrichment | `PageFetcher` (`httpx` + stdlib `html.parser`) | §3.4a | `fetch_pages`, `fetch_timeout_seconds`, `fetch_max_chars` |
| **Caching (exact)** | In-Memory TTL | `TTLCache` (`dict` + `threading.RLock`) | §3.2 (ttl_cache.py) | `cache_default_ttl_seconds`, `cache_max_size` |
| **Caching (semantic)** | Embedding Similarity | *Optional extra* `SentenceTransformer` (`all-MiniLM-L6-v2`) + cosine similarity + lexical-overlap guard | §3.13 (semantic_cache.py) | `cache_semantic_threshold`, `cache_semantic_max_entries` |
| **Instrumentation** | Per-Step Timing | `time.monotonic()` + structured dict | §3.14 (timer.py) | — (always-on) |
| **Configuration** | Settings Loader | `pyyaml` + env var overlay | §3.1 (config.py) | `RAG_*` env vars, YAML path |

---

## 2b. Modularity & Swappability (NFR-06)

Each module is abstracted behind an interface or protocol, enabling drop-in replacements without modifying orchestration code. This table is the concrete implementation of architecture §6.

| Component | Interface / Protocol | Default Implementation | Alternative Implementations |
| :--- | :--- | :--- | :--- |
| **Keyword Pre-Filter** | `KeywordFilter.scan(prompt) → IntentResult` | Regex + YAML dictionary | LLM-based classifier, custom ML model, hybrid |
| **LLM Engine** | `LLMClient.generate(system, user, stream, json_mode) → GenerationResult` | Ollama `/api/chat` | LM Studio, llama.cpp server, OpenAI-compatible local API |
| **Search Provider** | `SearchProvider.search(query, top_k) → list[SearchResult]` | DuckDuckGo HTML (`httpx`) | SearXNG, Google Programmable Search, Bing API |
| **Cache Backend (exact)** | `TTLCache.get(key) → T \| None` + `TTLCache.put(key, value, ttl)` | In-memory `dict` + `RLock` | Redis, SQLite, diskcache, memcached |
| **Cache Backend (semantic)** | `SemanticCache.get(query) → list[SearchResult] \| None` + `SemanticCache.put(query, results)` | SentenceTransformer + cosine similarity | FAISS, ChromaDB, pgvector |
| **Orchestration** | LangGraph `StateGraph` → `CompiledGraph.invoke(state)` | LangGraph `StateGraph` | LangChain AgentExecutor, custom `asyncio` loop, temporal.io |
| **Web Server** | ASGI app → `create_app(settings)` → Starlette/FastAPI `routes` | Starlette/FastAPI with SSE | Quart, aiohttp, plain `asyncio` HTTP server |
| **Frontend UI** | Static HTML/CSS/JS served from `src/ui/static/` | Custom vanilla Material Design | Any static file server (nginx, Caddy, Apache) |
| **Browser Streaming** | SSE protocol via `GET /stream?query=...` → `text/event-stream` | SSE | WebSocket, chunked transfer, long polling |

**Dependency injection pattern (v4.0):** shared infrastructure lives in one `AppContext` per process; every invocation gets its own `RunContext` (callbacks, cancel flag, history, timer, request `Settings`) which reaches nodes through `config["configurable"]["ctx"]`. There is **no module-level mutable state** and the compiled graph is stateless, so concurrent requests cannot interfere.

---

## 3. Module Responsibilities & Class Diagrams

### 3.1 `src/config.py` — Central Configuration (SE)

**Purpose:** Single source of truth for all configurable parameters. Loads from YAML + env vars + defaults.

```python
@dataclass(frozen=True)
class Settings:
    ollama_base_url: str = "http://localhost:11434"
    llm_model_name: str = "gemma4:e4b"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 2048
    llm_num_ctx: int = 4096                # Context window size (tokens)
    llm_quantisation: str = "Q4_K_M"       # Ollama model quantisation level (NFR-11)
    llm_think: bool = False                # Allow hidden "thinking" tokens (off: ~4x lower latency)
    llm_keep_alive: str = "30m"            # Keep model resident between requests
    llm_warmup: bool = True                # Pre-load the model at web-server start
    keyword_filters_path: str = "config/keyword_filters.yaml"
    min_matches_for_parametric_skip: int = 1
    cache_default_ttl_seconds: int = 300
    cache_max_size: int = 256
    cache_semantic_threshold: float = 0.92 # Cosine-similarity threshold (FR-08)
    cache_semantic_max_entries: int = 50   # Semantic cache size bound
    search_top_k: int = 5
    search_timeout_seconds: float = 5.0
    searxng_url: str = ""                  # Optional fallback provider
    fetch_pages: int = 2                   # Top-N pages to download (0 = off)
    fetch_timeout_seconds: float = 3.0
    fetch_max_chars: int = 1200
    history_max_turns: int = 3             # Prior turns sent for follow-ups
    ui_stream: bool = True
    ui_show_citations: bool = True
    log_level: str = "INFO"
    log_file: str = ""                     # empty = stderr only

    # ── Web UI (Phase 3, FR-11) ──
    web_host: str = "localhost"            # Bind address for ASGI server
    web_port: int = 8080                   # Port for ASGI server
    web_cors_origin: str = ""              # CORS origin (empty = localhost only)

def load_settings(env_prefix: str = "RAG_", yaml_path: str | None = None) -> Settings:
    """Load from YAML then overlay env vars (RAG_OLLAMA_BASE_URL, RAG_LLM_MODEL_NAME, ...)."""
```

---

### 3.2 `src/cache/ttl_cache.py` — TTL-Based Cache (SE)

```python
@dataclass
class CacheEntry:
    value: Any
    expires_at: float
    hits: int = 0

class TTLCache(Generic[T]):
    def __init__(self, default_ttl: float = 300, max_size: int = 256):
        self._store: dict[str, CacheEntry[T]] = {}
        self._lock = threading.RLock()
    def get(self, key: str) -> T | None:
        """Return value if not expired (lazy eviction)."""
    def put(self, key: str, value: T, ttl: float | None = None) -> None:
        """Store with TTL; evict oldest when at max_size."""
    def invalidate(self, key: str) -> None: ...
    def invalidate_all(self) -> None: ...
```

---

### 3.3 `src/search/base.py` — Search Provider Protocol (SE)

```python
@dataclass(frozen=True)
class SearchResult:
    title: str
    snippet: str
    url: str
    content: str = ""            # Page text from PageFetcher (empty if not fetched)

class SearchProvider(Protocol):
    def search(self, query: str, top_k: int = 5) -> list[SearchResult]: ...
```

---

### 3.4 `src/search/duckduckgo.py` — DuckDuckGo Provider (SE)

```python
# src/search/duckduckgo.py — httpx HTTP POST to DuckDuckGo HTML endpoint

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
_SEARCH_URL = "https://html.duckduckgo.com/html/"

class DuckDuckGoSearch:
    def __init__(self, timeout: float = 10.0):
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        )

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        try:
            resp = self._client.post(_SEARCH_URL, data={"q": query})
            if resp.status_code != 200:
                raise SearchError(f"DuckDuckGo returned HTTP {resp.status_code}")
            raw = _parse_ddg_html(resp.text)
        except httpx.HTTPError as exc:
            raise SearchError(f"DuckDuckGo search failed: {exc}") from exc
        return [SearchResult(title=r.get("title",""), snippet=r.get("snippet",""), url=r.get("url","")) for r in raw[:top_k]]

    def close(self) -> None:
        self._client.close()

class SearchError(Exception): ...

# Helpers:
#   _parse_ddg_html()  extracts title/snippet/url from DDG HTML using regex
#   _clean_url()       decodes //duckduckgo.com/l/?uddg=<url> redirect links
#   _is_challenge()    detects the bot-challenge ("anomaly") page → SearchError
# search() retries once (0.4 s backoff) on transport errors or HTTP 202.
```

### 3.4a `src/search/{fetcher,searxng,chain}.py` — Retrieval Enrichment & Fallback (v4.0)

```python
class PageFetcher:                       # fetcher.py
    def __init__(self, top_n=2, timeout=3.0, max_chars=1200): ...
    @property
    def enabled(self) -> bool: ...        # top_n > 0
    def enrich(self, results) -> list[SearchResult]:
        """One page per domain, ranked order, parallel, overall time-box = timeout + 1 s.
        Returns copies with .content set; any failure leaves the snippet only."""
def extract_main_text(html, max_chars) -> str   # drops script/style/nav/header/footer/aside/form;
                                                # keeps p/li/h1-3/td/blockquote fragments >= 40 chars
def _is_public_http_url(url) -> bool            # SSRF guard: http(s) only, no localhost/private/link-local IPs

class SearxngSearch:  def search(query, top_k) -> list[SearchResult]   # GET {base}/search?format=json
class FallbackSearch: def search(query, top_k) -> list[SearchResult]   # first non-empty; SearchError only if all fail
```

---

### 3.5 `src/ui/cli.py` — CLI Entry Point (SE)

```python
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="search-agent", description="Local Web Search RAG Agent")
    parser.add_argument("query", nargs="?", help="Direct query (omit for interactive mode)")
    parser.add_argument("--model", "-m", help="Ollama model name (overrides config)")
    parser.add_argument("--stream", "-s", action="store_true", default=None, help="Enable streaming")
    parser.add_argument("--no-stream", action="store_false", dest="stream", help="Disable streaming")
    parser.add_argument("--config", "-c", default="config/keyword_filters.yaml", help="Keyword filters YAML")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")
    return parser.parse_args(argv)

def run_interactive(settings: Settings) -> None:
    print("🔍 Local Web Search RAG Agent  (type '/quit' to exit)")
    while True:
        try:
            prompt = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        ...
```

**v4.0 behaviour:** `_execute_single(settings, args, query, history=None) -> str` streams tokens to stdout when `settings.ui_stream` (then prints only the *Sources* block afterwards), and returns the answer text. Interactive mode keeps the last `history_max_turns` turns and passes them as `history` so follow-up questions work. Progress stages go to stderr (default `RunContext.stage` behaviour when no `on_stage` is supplied).

---
### 3.6 `src/agent/state.py` — Typed Agent State (AI FDE)

**Purpose:** LangGraph state — the single typed dictionary passed between graph nodes. All pipeline fields, inputs, intermediate results, and metadata.

```python
class AgentState(TypedDict, total=False):
    # ── Input ──
    user_prompt: str                    # Raw user input

    # ── Intent Detection (Stage 1: keyword filter) ──
    kw_signal: str                      # "parametric" | "realtime" | "ambiguous"
    kw_matched_phrases: list[str]       # Keywords / patterns that triggered

    # ── Intent Detection (Stage 2: LLM classifier) ──
    needs_search: bool                  # LLM classification result
    refined_query: str                  # LLM-optimized search query (when needs_search=True)
    intent_reason: str                  # Short human-readable explanation of classification

    # ── Search ──
    query_used: str                     # Query actually sent to search (refined or original)
    search_results: list[SearchResult]  # Structured results [SearchResult(title, snippet, url)]
    search_error: str                   # None if search succeeded, else message

    # ── Context (RAG injection) ──
    context_block: str                  # Formatted context block, or fallback disclaimer

    # ── Answer ──
    answer: str                         # Final grounded answer text
    citations: list[tuple[str, str]]    # [(title, url), ...]; all retrieved sources if the model emitted no [source N]
    # NOTE (v4.0): `on_token` was removed from state — callbacks live on RunContext.

    # ── Metadata ──
    start_time: float                   # time.monotonic() at pipeline start
    latency_budget_ms: int              # Informational budget for NFR-01 (logged, no longer skips search)
    timing: dict[str, float]            # Per-stage ms from RunContext.timer (FR-10)
```

**Key design notes:**
- `total=False` lets nodes fill fields progressively; LangGraph merges dict state automatically.
- `citations` is a `list[tuple[str, str]]` (`(title, url)`) matching `_extract_citations` output so the CLI can render them directly.
- `query_used` records whether the refined or original query was searched (important for cache keys and debuggability).

---

### 3.7 `src/intent/keyword_filter.py` — Keyword/Regex Pre-Filter, Stage 1 (AI FDE)

**Purpose:** Rapidly classify obvious queries without invoking the LLM (FR-01). Runs in < 1 ms using pure regex + keyword dictionaries loaded from YAML. Produces one of three signals.

**Model: `IntentResult`**

```python
@dataclass(frozen=True)
class IntentResult:
    signal: str                 # "parametric" | "realtime" | "ambiguous"
    matched_phrases: list[str]  # Keywords / regex patterns that matched
    score: int                  # Number of matched signals (for threshold logic)
```

**Class: `KeywordFilter`**

```python
class KeywordFilter:
    def __init__(self, cfg: KeywordFilterConfig):
        self._parametric_phrases = cfg.parametric_exact_phrases
        self._parametric_words   = cfg.parametric_single_words
        self._realtime_phrases   = cfg.realtime_exact_phrases
        self._realtime_words     = cfg.realtime_single_words
        self._min_matches        = cfg.min_matches
        self._parametric_regex   = [re.compile(p, re.IGNORECASE) for p in cfg.parametric_regex_patterns]
        self._realtime_regex     = [re.compile(p, re.IGNORECASE) for p in cfg.realtime_regex_patterns]

    def scan(self, prompt: str) -> IntentResult:
        """Evaluate the prompt and emit the Stage-1 signal."""
        text = prompt.lower().strip()
        tokens = set(text.split())

        # 1) Real-time patterns take priority (architecture §9.2)
        if self._match_realtime(text, tokens):
            return IntentResult("realtime", self._collect_realtime_matches(text, tokens), self._score(text, tokens))

        # 2) Parametric patterns → could skip Stage 2
        param_matches = self._collect_parametric_matches(text, tokens)
        if len(param_matches) >= self._min_matches:
            return IntentResult("parametric", param_matches, len(param_matches))

        # 3) Regex overrides evaluated in order; first match wins
        for rx in self._realtime_regex:
            if rx.search(text):
                return IntentResult("realtime", [rx.pattern], 1)
        for rx in self._parametric_regex:
            if rx.search(text):
                return IntentResult("parametric", [rx.pattern], 1)

        # 4) No match → ambiguous, defer to Stage 2 LLM
        return IntentResult("ambiguous", [], 0)

    # — private helpers —
    def _match_realtime(self, text, tokens): ...
    def _collect_parametric_matches(self, text, tokens) -> list[str]: ...
    def _collect_realtime_matches(self, text, tokens) -> list[str]: ...
    def _score(self, text, tokens) -> int: ...
```

**v4.0 decision rule** — real-time still wins by default, *except* when a parametric pattern also matches and the text contains no strong time word (`realtime_strong_words`: latest, today, now, current, right now, this week, …). Hence "how does the stock market work" → `parametric`, "stock market today" → `realtime`. Contradictory real-time entries were removed from `config/keyword_filters.yaml` (`define *`, `tell me about *`, `show me *`, `what does * mean` moved to parametric) and the regex `\bhow (does|do) .{1,60} work\b` added to parametric patterns (the `*` wildcard only spans one token).

**Edge cases covered** (matches architecture §9.3):

| Scenario | Behaviour | Classification |
| :--- | :--- | :--- |
| `"What is the latest news on AI?"` | `parametric` matches "what is" but `real_time` also matches "latest news" → **real-time takes priority** (proceed to Stage 2) | `REALTIME_KEYWORD` |
| `"Define photosynthesis"` | `regex_overrides` matches `^define .+` → skip Stage 2 | `PARAMETRIC_KEYWORD` |
| `"What does the word effervescent mean?"` | `parametric` "what does \* mean" + `regex` `^what does .+ mean` → skip Stage 2 | `PARAMETRIC_KEYWORD` |
| `"How do I change a tire?"` | `parametric` "how to" → skip Stage 2 | `PARAMETRIC_KEYWORD` |
| `"How does the stock market work?"` | `parametric` "how does" → general knowledge (skip Stage 2) | `PARAMETRIC_KEYWORD` |
| `"What is the stock price of AAPL right now?"` | `real_time` "stock" + "price" → Stage 2 confirms web search | `REALTIME_KEYWORD` |
| `"Tell me about black holes"` | No keyword match → defer to Stage 2 LLM | `AMBIGUOUS` |
| `"What's the weather like tomorrow?"` | `real_time` regex `^what['']s the (weather\|temperature\|forecast)` → Stage 2 | `REALTIME_KEYWORD` |
| *Empty prompt / whitespace only* | Token set is empty → `AMBIGUOUS` | `AMBIGUOUS` |

**Wildcard handling** — `*` matches exactly one non-whitespace token (`\S+`), case-insensitive.

---

### 3.8 `src/intent/llm_classifier.py` — LLM-Based Intent Classifier, Stage 2 (AI FDE)

**Purpose:** For ambiguous (or realtime-hint) queries, use the LLM to classify intent and optionally refine the search query (FR-01).

**Model: `ClassifierResult`**

```python
@dataclass(frozen=True)
class ClassifierResult:
    needs_search: bool          # True → real-time / verifiable context needed
    refined_query: str          # Optimized search query (may equal the original)
    intent_reason: str          # Short explanation (for debuggability & logging)
```

**Class: `LLMClassifier`**

```python
CLARIFICATION_SYSTEM_PROMPT = (
    "You are an intent classifier. Given a user query, decide whether it "
    "requires real-time or verifiable factual information from the web, or can "
    "be answered from parametric (static) knowledge. "
    "Respond ONLY with JSON: {\"needs_search\": bool, \"refined_query\": str, \"reason\": str}."
)

class LLMClassifier:
    def __init__(self, llm_client: LLMClient):
        self._llm = llm_client

    def classify(self, prompt: str, hint: IntentResult | None = None,
                 history: list[dict[str, str]] | None = None) -> ClassifierResult:
        """Invoke the LLM in JSON mode; parse structured response; fall back on malformed output."""
        user = self._build_user_prompt(prompt, hint)
        raw = self._llm.generate(system=CLARIFICATION_SYSTEM_PROMPT, user=user, json_mode=True)
        data = self._parse_json(raw.text)
        # Fallback if JSON parsing fails or field missing
        needs_search = bool(data.get("needs_search", True))  # conservative default: search
        refined = data.get("refined_query") or prompt
        reason = data.get("reason", "")
        return ClassifierResult(needs_search, refined, reason)

    def _build_user_prompt(self, prompt: str, hint: IntentResult) -> str: ...
    def _parse_json(self, text: str) -> dict: ...
```

**Key design notes:**
- Uses JSON mode on the Ollama client for structured output (architecture A-5 / tool-calling).
- Conservative fallback: if the LLM returns malformed JSON, default `needs_search=True` (better to search than to hallucinate).
- `refined_query` lets the LLM rephrase "latest news on AI" → "AI latest news 2026" for better retrieval, and — with `history` — turn follow-ups ("and tomorrow?") into standalone queries.
- Generation is capped with `max_tokens=160`; since v4.0 Stage 2 runs only for ambiguous queries and short follow-ups (real-time keyword hits skip it).
---

### 3.9 `src/llm/client.py` — Ollama HTTP Client (AI FDE)

**Purpose:** Abstraction over the local Ollama runtime for streaming generation and JSON-mode classification (FR-03/FR-04, NFR-01). Uses `httpx` to POST to `[base_url]/api/chat`.

**Model: `GenerationResult`**

```python
@dataclass(frozen=True)
class GenerationResult:
    text: str                       # Final assembled text
    raw: Any                        # Raw API payload (for debugging)
    model: str
    finish_reason: str
```

**Class: `LLMClient`**

```python
class LLMClient:
    def __init__(self, settings: Settings):
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._model = settings.llm_model_name
        self._temperature = settings.llm_temperature
        self._max_tokens = settings.llm_max_tokens
        self._client = httpx.Client(timeout=httpx.Timeout(120.0))

    def generate(
        self,
        system: str,
        user: str,
        stream: bool = False,
        json_mode: bool = False,
        on_token: Callable[[str], None] | None = None,
        history: list[dict[str, str]] | None = None,   # prior user/assistant turns
        cancel: threading.Event | None = None,         # set → stop streaming early
        max_tokens: int | None = None,                 # per-call num_predict override
    ) -> GenerationResult:
        """POST /api/chat; stream tokens if stream=True; JSON mode sets format='json'."""

    def warm_up(self) -> bool:
        """Load the model (empty /api/chat with keep_alive). Never raises."""
```

**Request payload** (JSON mode):

```json
{
  "model": "gemma4:e4b",
  "messages": [
    {"role": "system", "content": "<system prompt>"},
    {"role": "user", "content": "<user query>"}
  ],
  "stream": false,
  "format": "json",                    // only when json_mode=True
  "think": false,                      // Settings.llm_think — reasoning models otherwise add seconds of hidden tokens
  "keep_alive": "30m",                 // Settings.llm_keep_alive
  "options": {
    "temperature": 0.0,
    "num_predict": 2048,
    "num_ctx": 4096
  }
}
```

**Quantisation support (NFR-11):**
The model name itself encodes the quantisation level (e.g., `gemma4:e4b` is a Q4_K_M 4-bit quantised variant). This is configured via `Settings.llm_quantisation` and `Settings.llm_model_name`. The `options` dict in the request payload may also include:

```json
"options": {
    "num_ctx": 4096,
    "num_predict": 2048,
    "temperature": 0.0
}
```

Using Q4_K_M quantised variants reduces model size from ~16 GB to ~4 GB and generation time by 2–4×, with measured accuracy loss under 2% on standard benchmarks (architecture §2.1, NFR-11). The model is swappable via `--model` flag or `RAG_LLM_MODEL_NAME` env var.

**Streaming behavior:**
- When `stream=True`, token deltas arrive as newline-delimited JSON; each `message.content` delta is yielded to a callback.
- For CLI use, tokens are printed as they arrive (perceived latency < full-response wait).
- **TTFT target:** ≤ 3 seconds (NFR-09).

**Exception:** `LLMError` raised on connection error, HTTP non-200, or missing model.

**Key design notes:**
- `httpx` used so the loop stays lightweight and async-compatible where needed.
- Conservative `temperature=0.0` for deterministic classification and grounded answers.
- `json_mode` uses Ollama's native structured output — no extra parser needed (architecture A-5).
- Model quantisation is handled purely through the model tag — no client-side quantisation logic is required. The Settings class stores the quantisation level for observability and logging only.

---

### 3.10 `src/agent/nodes.py` — Graph Node Functions (AI FDE)

**Purpose:** Pure node functions. Signature `node(state, config=None) -> partial state`; the `RunContext` comes from `resolve_context(config)` (LangGraph `config["configurable"]["ctx"]`, `ContextVar` fallback for direct calls). No module-level mutable state.

| Node | Behaviour |
| :--- | :--- |
| `route_intent` | Stage 1. `parametric` → `needs_search=False`. `realtime` (and not a short follow-up) → `needs_search=True`, `refined_query=heuristic_query(prompt)`, **no LLM call**. Otherwise Stage 2 via `_run_stage2` (passes `history`; any failure → search, heuristic query). |
| `execute_search` | normalised key (`_cache_key`) → exact cache → semantic cache → provider (`top_k = ctx.settings.search_top_k`) → `PageFetcher.enrich` → write caches (non-empty only). All failures become `search_error`; exceeded latency budget is logged, never a reason to skip. |
| `build_context` | Formats `Source N / URL / Summary / Page text` with the retrieval date, or the "unavailable / none retrieved" fallback text. |
| `synthesize_answer` | Chooses prompt: grounded (results) / parametric (+ date). Streams via `llm.generate(..., on_token=ctx.on_token)`, adding `history`/`cancel` kwargs only when set. Extracts `[source N]` citations; if none and results exist, cites all retrieved sources. LLM failure → apologetic answer (fatal errors do not propagate). |

`heuristic_query(prompt)`: strips filler prefixes ("please tell me", "search for"…) and the trailing `?`, appends the current year when the text contains latest/news/current/recent/update and no year. `configure_deps(**deps)` remains for tests and mutates the current `RunContext`.

### 3.11 `src/agent/graph.py` — LangGraph Graph Definition (AI FDE)

**Purpose:** Compile a *stateless* `StateGraph` once and run it per request with a fresh `RunContext`.

```python
def build_graph() -> CompiledGraph:
    """START → route_intent
         ├─ needs_search=False → build_context → synthesize_answer → END
         └─ needs_search=True  → execute_search → build_context → synthesize_answer → END"""

def run_agent(prompt, settings, on_token=None, *, on_stage=None, cancel=None,
              history=None, app: AppContext | None = None) -> AgentState:
    app = app or get_app_context(settings)          # process-wide: caches persist
    ctx, owns_llm = app.new_run(settings, on_token=..., on_stage=..., cancel=..., history=trimmed)
    result = compiled_graph.invoke(initial, config={"configurable": {"ctx": ctx}})
    result["timing"] = ctx.timer.summary()          # logged as JSON (NFR-12)
    # finally: close a private LLMClient if the request overrode LLM parameters
```

**Key design notes:**
- Conditional edge skips `execute_search` when `needs_search=False`.
- Search failure still flows through `build_context` → `synthesize_answer` (NFR-02).
- Pipeline exceptions are caught in `run_agent`, which returns the initial state with an error answer.

### 3.12 Prompt Templates & Grounding Engineering (AI FDE)

`src/agent/prompts.py`:

| Constant | Used by | Notes |
| :--- | :--- | :--- |
| `INTENT_CLASSIFICATION_PROMPT` | reference | Classifier uses `_CLASSIFICATION_SYSTEM_PROMPT` in `llm_classifier.py` (adds follow-up rewriting rule). |
| `ANSWER_SYNTHESIS_GROUNDED_SYSTEM` (`{today}`) | `synthesize_answer`, results present | Answer **only** from numbered sources, cite `[source N]`, admit when sources do not answer, flag stale/conflicting sources. |
| `ANSWER_SYNTHESIS_USER_TEMPLATE` | grounded path | `{context_block}` + question. |
| `ANSWER_PARAMETRIC_SYSTEM` + `DATE_LINE` | no-results / parametric | No citation rule (prevents fabricated `[source 1]`). |
| `ANSWER_SYNTHESIS_NO_CONTEXT_USER` | search attempted but nothing retrieved | Asks the model to acknowledge it cannot verify time-sensitive facts. |
| `ANSWER_SYNTHESIS_SYSTEM_BASE` | legacy/back-compat | No longer used by the pipeline. |

---

### 3.13 `src/cache/semantic_cache.py` — Semantic Query Cache (Phase 2, FR-08)

**Purpose:** Extend caching beyond exact-string matches to cover semantically similar queries using embedding similarity.

```python
@dataclass
class SemanticCacheEntry:
    query_embedding: list[float]      # Pre-computed embedding vector
    search_results: list[SearchResult]
    answer: str | None = None
    created_at: float = 0.0

class SemanticCache:
    def __init__(self, similarity_threshold: float = 0.92, max_entries: int = 50):
        self._entries: list[SemanticCacheEntry] = []
        self._threshold = similarity_threshold
        self._max = max_entries

    def get(self, query: str) -> list[SearchResult] | None:
        """Compute embedding for *query* and compare against stored entries.
        Returns cached results if cosine similarity >= threshold."""
        emb = self._embed(query)
        for entry in self._entries:
            if self._cosine_similarity(emb, entry.query_embedding) >= self._threshold:
                return entry.search_results
        return None

    def put(self, query: str, results: list[SearchResult]) -> None: ...
    def _embed(self, text: str) -> list[float]: ...
    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float: ...
```

**Key design notes:**
- First-tier exact-match cache (`TTLCache`) is always checked before the semantic cache.
- Embedding model is a small (~80 MB) local model (e.g., `all-MiniLM-L6-v2`) loaded lazily on first use.
- Cache is bounded at 50 entries (oldest-first eviction) and guarded by an `RLock`.
- **Lexical guard (v4.0):** a hit requires cosine ≥ threshold **and** word-set Jaccard ≥ 0.6 (`_lexical_overlap`) — embeddings rate "weather in Pune" ≈ "weather in Delhi".
- `sentence-transformers` is an **optional** extra (`pip install ".[semantic]"`); when missing the layer is disabled and a single warning is logged (`_EMBEDDER_UNAVAILABLE`).
- The cache is owned by `AppContext`, so entries persist across requests.

---

### 3.14 `src/instrumentation/timer.py` — Pipeline Stage Timer (Phase 2, FR-10, NFR-12)

**Purpose:** Track wall-clock time spent in each pipeline stage and emit a structured timing log.

```python
@dataclass
class StageTiming:
    stage_name: str
    duration_ms: float
    start_time: float

class PipelineTimer:
    def __init__(self):
        self._timings: list[StageTiming] = []

    def start(self, stage_name: str) -> None:
        """Record the wall-clock instant when a stage begins."""
        self._timings.append(StageTiming(stage_name, 0.0, time.monotonic()))

    def stop(self, stage_name: str) -> float:
        """Record the duration for the named stage and return ms."""
        for t in reversed(self._timings):
            if t.stage_name == stage_name:
                t.duration_ms = (time.monotonic() - t.start_time) * 1000
                return t.duration_ms
        return 0.0

    def summary(self) -> dict[str, float]:
        """Return a dict of {stage_name: duration_ms, ...} for logging."""
        return {t.stage_name: t.duration_ms for t in self._timings if t.duration_ms > 0}
```

**Key design notes:**
- One `PipelineTimer` per request (`RunContext.timer`); the summary is copied to `AgentState["timing"]` and the SSE `done` frame.
- Uses `time.perf_counter()` and a `stopped` flag: sub-millisecond stages (keyword filter, NFR-08) are reported (the `monotonic()` 16 ms Windows tick used to drop them).
- Stages: `keyword_filter`, `llm_classification` (ambiguous only), `web_search`, `context_building`, `answer_generation`.

---

### 3.15 Streaming Token Output via Callback (Phase 2, FR-07)

**Contract:** `LLMClient.generate(stream=True, on_token=cb, cancel=event)`; `cb(token)` per non-empty delta; stops early when `cancel` is set (`finish_reason="cancelled"`).

**CLI:** `_execute_single` passes a callback that writes+flushes to stdout.

**Web (v4.0):**
```
Ollama /api/chat (stream) → LLMClient._generate_stream → RunContext.on_token
  → server push(): loop.call_soon_threadsafe(queue.put_nowait, json)   # worker thread → event loop
  → SSE "data: {token}" → fetch() ReadableStream → DOM appendToken()
```
Stage updates use the separate `RunContext.on_stage` callback → `{"stage","label"}` frames.

### 3.16 `src/ui/server.py` — ASGI Web Server (SE, FR-11)

**Routes:** `GET /`, `GET /static/*`, `GET /status`, `POST /query` (JSON), `POST /stream` (SSE, preferred), `GET /stream?query=` (legacy).

```python
async def _handle_stream(request):
    # POST body: {query, model?, temp?, maxT?, topK?, history?}
    settings = _settings_for_request(base, params)     # dataclasses.replace; topK 1-10, maxT 16-8192
    history  = _clean_history(body["history"])          # roles user|assistant, <= 8 items, <= 600 chars
    async def event_stream():
        loop = asyncio.get_running_loop(); queue = asyncio.Queue(); cancel = threading.Event()
        push = lambda payload: loop.call_soon_threadsafe(queue.put_nowait, json.dumps(payload))
        run_in_executor(None, pipeline)   # run_agent(prompt, settings, on_token=..., on_stage=..., cancel=cancel, history=...)
        try:   yield frames...; yield "data: [DONE]\n\n"
        finally: cancel.set()             # browser disconnected or finished → stop generation
```

Frames: `{"stage","label"}`, `{"token"}`, `{"done":true,"citations":[{title,url,snippet}],"grounded":bool,"search_error":str,"timing":{}}`, `{"error"}`.

**Key design notes:**
- Queries travel in the POST body; `uvicorn.run(..., access_log=False)` so request targets are never logged (NFR-03).
- `start_server` builds the shared `AppContext` once and calls `warm_up()` (background model load).
- CORS only when `web_cors_origin` is set.

### 3.17 `src/ui/static/` — Material Design Frontend Assets (SE, FR-12 to FR-21)

| File | Purpose | Requirements |
| :--- | :--- | :--- |
| `index.html` | Layout shell | FR-13, FR-15, FR-18 |
| `style.css` | Styles + light/dark tokens; `.note-message` for the "answer from model knowledge" notice | FR-12, FR-16, FR-17, FR-18, NFR-16 |
| `app.js` | `fetch('/stream', {method:'POST'})` reader; stage pill; citation cards (title, snippet, url); history; theme; settings | FR-14, FR-15, FR-17, FR-19, FR-20, FR-21, NFR-18 |

**Storage model (v4.0):** `localStorage['sa_theme'|'sa_settings']` (user preferences, persist across reloads, shared by tabs); `sessionStorage['sa_history']` (per tab, reload-safe, no cross-tab leakage). The v3.0 scheme keyed *everything* by a per-page-load `crypto.randomUUID()`, so nothing survived a reload.

**Follow-ups:** the last 3 history entries are sent as `history` turns (answers truncated to 600 chars).

**Cold-start targets (NFR-13):** unchanged (~27 KB total).

---

### 4.1 Internal Module Interfaces

| Module | Exported Symbol | Signature | Description |
| :--- | :--- | :--- | :--- |
| `src.config` | `Settings` | `@dataclass(frozen=True)` | Immutable config container |
| `src.config` | `load_settings()` | `(yaml_path) -> Settings` | Load from YAML + env vars |
| `src.cache.ttl_cache` | `TTLCache[T]` | `get(key) -> T | None` | TTL-based in-memory exact-match cache |
| `src.cache.semantic_cache` | `SemanticCache` | `get(query) -> list[SearchResult] | None` | Embedding-based semantic cache (FR-08) |
| `src.instrumentation.timer` | `PipelineTimer` | `summary() -> dict[str, float]` | Per-step wall-clock tracking (FR-10) |
| `src.search.base` | `SearchProvider` | `search(query, top_k) -> list[SearchResult]` | Search backend protocol |
| `src.search.duckduckgo` | `DuckDuckGoSearch` | `search(query, top_k) -> list[SearchResult]` | DDG implementation |
| `src.intent.keyword_filter` | `KeywordFilter.scan()` | `scan(prompt) -> IntentResult` | Stage 1 intent (AI FDE) |
| `src.intent.llm_classifier` | `LLMClassifier.classify()` | `classify(prompt, hint) -> ClassifierResult` | Stage 2 intent (AI FDE) |
| `src.llm.client` | `LLMClient.generate()` | `generate(system, user, stream, json_mode) -> GenerationResult` | Ollama client (AI FDE) |
| `src.agent.state` | `AgentState` | `TypedDict(total=False)` | Pipeline state (AI FDE) |
| `src.agent.graph` | `run_agent()` | `run_agent(prompt, settings, on_token, *, on_stage, cancel, history, app) -> AgentState` | Entry-point (AI FDE) |
| `src.agent.context` | `AppContext`, `RunContext`, `get_app_context()` | see §3.18 | Shared vs per-request state |
| `src.search.fetcher` | `PageFetcher.enrich()` | `(results) -> list[SearchResult]` | Page text enrichment |
| `src.search.chain` | `FallbackSearch` | `search(query, top_k)` | Provider fallback |
| `src.agent.prompts` | `ANSWER_SYNTHESIS_SYSTEM_BASE` | `str` | Prompt template (AI FDE) |
| `src.ui.cli` | `main()` | `() -> None` | CLI entry (SE) |
| `src.ui.server` | `WebServer` | `WebServer(settings).start()` | ASGI web server (SE) |
| `src.ui.static` | `index.html`, `style.css`, `app.js` | — | Material Design frontend assets (SE) |

### 4.2 External API Dependencies

| Dependency | Interface | Version (min) |
| :--- | :--- | :--- |
| Ollama HTTP API | `POST /api/chat` (JSON) | ≥ 0.1.0 |
| DuckDuckGo HTML | `POST https://html.duckduckgo.com/html/` | — |
| LangGraph | `StateGraph`, `Node`, `add_edge`, `compile` | ≥ 0.1.0 |
| *sentence-transformers* | (optional) embedding model for semantic cache | ≥ 3.0 |
| *sentence-transformers* (`[semantic]` extra) | optional embedding model; layer disabled when absent | ≥ 3.0 |
| **Starlette / FastAPI** | ASGI web framework for server.py (FR-11) | ≥ 0.30 |
| **uvicorn** | ASGI server runner for server.py | ≥ 0.20 |

---

### 3.18 Application & Request Contexts (v4.0)

See `architecture.md` §3.18. Class sketch (`src/agent/context.py`):

```python
@dataclass
class RunContext:
    settings: Settings
    keyword_filter; llm_classifier; llm_client; search_provider; cache; semantic_cache; fetcher
    timer: PipelineTimer                           # per request
    on_token; on_stage; cancel: threading.Event | None; history: list[dict]
    def stage(self, label): ...                    # on_stage(label) or stderr

class AppContext:
    def __init__(self, settings): ...              # builds shared infra once
    def new_run(self, settings=None, *, on_token, on_stage, cancel, history) -> tuple[RunContext, bool]
    def warm_up(self): ...                         # background model load

def get_app_context(settings) -> AppContext        # cached by infrastructure signature (thread-safe)
def resolve_context(config) -> RunContext          # config["configurable"]["ctx"] or ContextVar fallback
```

---

## 5. Error Handling Strategy

### 5.1 Exception Hierarchy

```
Exception
├── SearchError           # Search provider failure (SE)
├── LLMError              # Ollama API failure (AI FDE)
├── ConfigError           # Invalid config file (SE)
└── CacheError            # Cache corruption (defensive, SE)
```

### 5.2 Error Boundaries by Node

| Node | Error Type | Behavior |
| :--- | :--- | :--- |
| `route_intent` | Any | Rethrows — fatal |
| `execute_search` | `SearchError` | Catches; sets `search_error`; continues to `build_context` |
| `execute_search` | `CacheError` | Catches; logs; skips cache; proceeds to live search |
| `build_context` | — | Always succeeds (pure formatting) |
| `synthesize_answer` | `LLMError` | Rethrows — fatal; no answer possible |

### 5.3 Graceful Degradation Path (NFR-02)

```
Search fails → search_error = "DuckDuckGo search timed out"
build_context → context_block = FALLBACK_DISCLAIMER
synthesize_answer → LLM generates without web context
Final → "I couldn't retrieve live info for this query..."
```

---

## 6. Data Flow Diagrams (per scenario)

### 6.1 Parametric — Keyword Hit (30-50%)
```
route_intent → KeywordFilter.scan() → PARAMETRIC_KEYWORD → needs_search=False
_decide_search_path → "no_search"
build_context (skip search) → synthesize_answer → LLM.generate(system_base, prompt)
→ Answer from parametric knowledge
```
**Latency:** KW (< 1 ms) + LLM (≤ 10 s) = **≤ 10.1 s**

### 6.2 Real-time — Cache Miss (FR-09, v4.0) (30-40%)
```
route_intent → REALTIME_KEYWORD → needs_search=True, refined_query=heuristic_query(prompt)   # no LLM call
execute_search → cache MISS → provider chain → [results] → PageFetcher (top-2 pages, parallel) → cache.put(...)
build_context → context block (snippets + page text + date)
synthesize_answer → LLM.generate(grounded system, context, prompt) → answer with citations
```
**Latency:** ≤ 1 ms + search ≤ 2.0 s + fetch ≤ 3 s + ≤ 0.1 s + answer (≈ 4–7 s measured with `think:false`).

### 6.2a Ambiguous / follow-up
```
route_intent → AMBIGUOUS (or short follow-up with history) → LLMClassifier (JSON, ≤160 tokens, history-aware)
  → needs_search? → execute_search … | build_context …
```

### 6.3 Real-time — Exact Cache Hit (10-15%)
```
route_intent → REALTIME_KEYWORD
execute_search → cache HIT (< 0.01 s) → results from cache
build_context → formatted context block (skip live search)
synthesize_answer → LLM.generate(system+context, prompt) → answer with citations
```
**Latency:** ≤ 1 ms + ≤ 0.01 s + ≤ 0.1 s + ≤ 10 s = **≤ 10.2 s**

### 6.4 Real-time — Semantic Cache Hit (10-15%)
```
route_intent → REALTIME_KEYWORD
execute_search → exact cache MISS → semantic cache HIT (≤ 0.05 s) → results
build_context → formatted context block
synthesize_answer → LLM.generate(system+context, prompt) → answer with citations
```
**Latency:** ≤ 1 ms + ≤ 0.05 s + ≤ 0.1 s + ≤ 10 s = **≤ 10.2 s**

### 6.5 Search Failure
```
execute_search → SearchError / challenge page / timeout → search_error set (providers tried in order)
build_context → "[Web search was unavailable: …]" injected
synthesize_answer → parametric prompt (+date) → answer from model memory
SSE done frame: search_error set → UI shows "answer comes from the model's own knowledge" notice
```

---

## 7. Configuration File Schema

`config/keyword_filters.yaml` — exact schema defined in `architecture.md §9.1`. Loaded by config.py into:

```python
@dataclass(frozen=True)
class KeywordFilterConfig:
    parametric_exact_phrases: tuple[str, ...]
    parametric_single_words: tuple[str, ...]
    real_time_exact_phrases: tuple[str, ...]
    real_time_single_words: tuple[str, ...]
    min_matches: int
    parametric_regex_patterns: tuple[str, ...]
    real_time_regex_patterns: tuple[str, ...]
    realtime_strong_words: tuple[str, ...]      # v4.0 — time-bound words that confirm a real-time reading
```

> The implemented dataclass uses `realtime_*` (not `real_time_*`) field names; see `src/config.py`.

---

## 8. Testing Strategy (Low-Level)

### 8.1 Test Fixtures (`tests/conftest.py`)

```python
@pytest.fixture
def settings() -> Settings: return Settings()

@pytest.fixture
def keyword_filter(settings) -> KeywordFilter: return KeywordFilter(load_keyword_config())

@pytest.fixture
def mock_search_provider(): ...   # Returns 3 fake SearchResult

@pytest.fixture
def mock_llm_client(): ...        # Returns canned classification + answer

@pytest.fixture
def mock_cache(): ...             # TTLCache with short TTL
```

### 8.2 Test Categories

| File | What It Tests | Key Edge Cases |
| :--- | :--- | :--- |
| `test_keyword_filter.py` | Stage 1: all 8 cases from §9.3 | Wildcard `*`; empty prompt; emphasis words; mixed real-time+parametric |
| `test_intent.py` | Stage 2 classifier (mock LLM) | Malformed JSON; LLM timeout; ambiguous queries |
| `test_search.py` | DuckDuckGoSearch | Network timeout; zero results; malformed response; rate-limit |
| `test_cache.py` | TTLCache | TTL expiry; max_size eviction; concurrent access; unicode keys |
| `test_agent.py` | Full LangGraph loop | All 4 data-flow scenarios; search failure → fallback; budget exceeded |
| `test_llm_client.py` | Ollama client | Connection refused; non-JSON response; streaming callbacks |
| `test_web_server.py` | ASGI web server | SSE streaming response; POST /query JSON; static file serving; CORS headers |
| `test_architecture_v4.py` | `RunContext` isolation under concurrency; cache persists across `run_agent` calls; Stage 2 skipped on real-time hit; follow-ups; top-K plumbing; `POST /stream` frames from a worker thread, input clamping, history sanitising; cancel; `keep_alive`/history payload; DDG `uddg`/challenge; fallback chain; page extraction, SSRF guard, fetch failure tolerance; keyword fixes; semantic lexical guard | cross-thread callbacks; invalid history roles; unreachable pages |
| `test_eval_routing.py` + `scripts/bench.py` | Stage-1 accuracy ≥ 95 %, **zero** harmful skips on `tests/eval/golden_queries.yaml`; `--live` adds TTFT/latency/cache metrics | ambiguous queries are excluded offline |
| `test_web_ui.py` | Frontend integration | SSE client connects and renders tokens; theme toggle persists; history loads from localStorage; settings override headers; responsive layout at 360px/1024px (via Playwright or headless browser) |

### 8.3 Mocking Strategy

- **Ollama**: mocked at HTTP level (`httpx.MockTransport` / `httpx.Client`) or with duck-typed fakes — no daemon required. `tests/conftest.py` mocks accept `**kwargs` so new optional parameters (`history`, `cancel`, `max_tokens`) do not break them.
- **DuckDuckGo**: mocked at `SearchProvider` protocol.
- **Time**: `time.monotonic()` patched for TTL / latency-budget tests.

## 9. Performance Budget Implementation Notes

### 9.1 Latency Budget (v4.0)

`start_time`/`latency_budget_ms` remain in the state for diagnostics. `execute_search` **logs** an exceeded budget but still searches: skipping silently produced stale answers whenever the model was cold (a 57 s cold run answered a search-needed question from memory). Bounds come from per-stage timeouts (search 5 s, page fetch 3 s) and from warm-up + `think:false`.

### 9.2 Streaming via Callback

See §3.15. Thread-safe delivery to the event loop is mandatory for the web path.

### 9.3 Real-time Path Without Stage 2 (FR-09)

Replaces the earlier thread-pool design (search in a background thread while Stage 2 ran). With a real-time keyword hit the verdict almost never changed the outcome, so `route_intent` sets `needs_search=True` and a heuristic query and the graph proceeds directly to `execute_search`. No `ThreadPoolExecutor` remains in `nodes.py`; the only worker pool is `PageFetcher`'s short-lived per-call pool.

### 9.4 Instrumentation Hook (FR-10, NFR-12)

After `graph.invoke()` returns, `run_agent` does `result["timing"] = ctx.timer.summary()` and `logger.info("Pipeline timing: %s", json.dumps(timing))`.

---

## 10. Implementation Order

1. **`src/config.py`** + `config/keyword_filters.yaml` (SE)
2. **`src/cache/ttl_cache.py`** (SE)
3. **`src/search/base.py`** (SE)
4. **`src/search/duckduckgo.py`** (SE)
5. **`src/agent/state.py`** (AI FDE)
6. **`src/agent/prompts.py`** (AI FDE)
7. **`src/intent/keyword_filter.py`** (AI FDE)
8. **`src/llm/client.py`** (AI FDE)
9. **`src/intent/llm_classifier.py`** (AI FDE) — depends on (6, 8)
10. **`src/agent/nodes.py`** (AI FDE) — depends on (5, 7, 9, 8, 3, 2)
11. **`src/agent/graph.py`** (AI FDE) — depends on (10)
12. **`src/ui/cli.py`** (SE) — depends on (11)
13. **`src/ui/server.py`** (SE) — depends on (11); adds Starlette/FastAPI routes
14. **`src/ui/static/index.html`** (SE) — Material Design layout (FR-12, FR-13, FR-15, FR-18)
15. **`src/ui/static/style.css`** (SE) — visual styles + theme tokens (FR-12, FR-16, FR-17, NFR-16)
16. **`src/ui/static/app.js`** (SE) — SSE client, history, settings (FR-14, FR-17, FR-19, FR-20, FR-21, NFR-18)
17. **`src/__main__.py`** (SE)
18. **`requirements.txt`** + **`setup.py`** (SE) — add starlette, uvicorn
19. **v4.0:** `agent/context.py` → refactor `nodes.py`/`graph.py`; `search/{fetcher,searxng,chain}.py`; server POST/SSE bridge; `app.js` storage split; `scripts/bench.py` + golden set; `pytest` green

**Parallel path:** Steps 1-4 (SE) run in parallel with steps 5-8 (AI FDE) after Step 1 completes.
Steps 13-16 (SE web UI) can run in parallel with steps 9-12 (AI FDE) after step 1.

---

## 11. AI FDE Key Files Summary

| File | Lines (est.) | Complexity | Owner |
| :--- | :--- | :--- | :--- |
| `src/agent/state.py` | ~30 | Low | AI FDE |
| `src/agent/prompts.py` | ~30 | Low | AI FDE |
| `src/agent/nodes.py` | ~100 | Medium | AI FDE |
| `src/agent/graph.py` | ~50 | Medium | AI FDE |
| `src/intent/keyword_filter.py` | ~120 | Medium | AI FDE |
| `src/intent/llm_classifier.py` | ~60 | Medium | AI FDE |
| `src/llm/client.py` | ~90 | Medium | AI FDE |

**Total AI FDE scope:** ~480 lines across 7 files.

## 12. SE Key Files Summary (Phase 3 Web UI)

| File | Lines (est.) | Complexity | Owner |
| :--- | :--- | :--- | :--- |
| `src/ui/server.py` | ~80 | Medium | SE |
| `src/ui/static/index.html` | ~100 | Low | SE |
| `src/ui/static/style.css` | ~400 | Medium | SE |
| `src/ui/static/app.js` | ~350 | Medium | SE |

**Total SE scope:** ~930 lines across 4 files.

---

## 12. Appendix: Document Change Log

| Version | Date | Author | Changes |
| :--- | :--- | :--- | :--- |
| 1.0 | 2026-11-01 | SE | Initial LLD (config, cache, search, ui modules) |
| 1.1 | 2026-11-01 | AI FDE | Added 3.6 (state), 3.7 (keyword_filter), 3.8 (llm_classifier), 3.9 (llm client), 3.10 (nodes), 3.11 (graph), 3.12 (prompts). Updated API contracts, error handling, data flows, testing, performance, implementation order. Fixed structural corruption. |
| 6.0 | 2026-12-12 | Solutions Architect | Architecture v4.0 alignment (see Version History). |
