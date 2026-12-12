# Architecture: Local Web Search RAG Agent

## Version History

| Version | Date | Author | Description |
| :--- | :--- | :--- | :--- |
| 1.0 | 2026-09-26 | — | Initial architecture — high-level design and tech stack |
| 1.1 | 2026-11-01 | — | Added two-stage hybrid intent detection — keyword pre-filter before LLM classification |
| 2.0 | 2026-11-07 | Solutions Architect | Added latency optimisation (Phase 2) — streaming, parallel execution, semantic cache, quantisation, instrumentation |
| 3.0 | 2026-11-08 | Solutions Architect | Added Material Design web UI & local web server (Phase 3) — SSE streaming, responsive frontend, theming, accessibility, settings |
| 4.0 | 2026-12-12 | Solutions Architect | Architecture review & hardening (Phase 4): per-request `RunContext` + long-lived `AppContext` (no module globals; caches now persist); Stage 2 skipped on real-time keyword hits; page-text retrieval (`PageFetcher`) and DuckDuckGo hardening/fallback chain; strictly-grounded prompt with current date; `POST /stream` (queries out of URLs/logs), thread-safe SSE bridge and cancellation; thinking disabled by default for latency; follow-up (multi-turn) support; persistence fixes in the UI; evaluation harness. See §10. |

---

## 1. High-Level Architecture Diagram

```mermaid
flowchart TB
    %% ── Styling ──────────────────────────────────────────────
    classDef user      fill:#e3f2fd,stroke:#1565c0,stroke-width:2px
    classDef ui        fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    classDef agent     fill:#fff3e0,stroke:#e65100,stroke-width:2px
    classDef llm       fill:#fce4ec,stroke:#c62828,stroke-width:2px
    classDef search    fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    classDef output    fill:#f5f5f5,stroke:#616161,stroke-width:2px
    classDef cache     fill:#e0f7fa,stroke:#00897b,stroke-width:2px,stroke-dasharray: 6 3
    classDef latency   fill:#ffe0b0,stroke:#e65100,stroke-width:2px,stroke-dasharray: 4 2

    %% ── User ─────────────────────────────────────────────────
    User(("👤 User"))                               :::user

    %% ── Presentation Layer ───────────────────────────────────
    subgraph PRESENTATION["Presentation Layer"]
        direction LR
        CLI["💻 CLI\n(argparse)\n⚡ Streaming tokens"]
        WebUI["🌐 Web UI Server\n(FastAPI/Starlette)\n📄 Serves:\n- index.html\n- style.css\n- app.js\n⚡ SSE /stream endpoint"]
        Browser["🖥 Browser\n(Material Design)\n- Query input\n- Streaming chat\n- Citation cards\n- History sidebar\n- Theme toggle\n- Settings panel"]
    end                                                 :::ui

    %% ── Agent Orchestration Layer ────────────────────────────
    subgraph ORCHESTRATION["Agent Orchestration Layer (LangGraph)"]
        direction TB

        KWFILTER["
            ⚡ Keyword Pre-Filter  (< 1 ms)
            Stage 1 of Intent Detection
            — regex/keyword scan on prompt
            — instant 'no LLM call needed' path
        "] :::agent

        KWFILTER_LLM["→ LLM needed for ambiguous queries"] :::agent
        KWFILTER_SKIP["→ Skip LLM — known keyword match"] :::agent

        IntentDetect["🔍 LLM Intent Classification\n(Stage 2 of Intent Detection)\n(FR-01)\n— LLM classifies ambiguous query as\n'real-time' or 'parametric'"]
        SearchTool["🌐 Web Search Tool\n(FR-02, FR-09)\n— formulates & executes\nsearch query\n⚡ starts parallel with Stage 2"]
        ContextBuilder["📄 Context Builder (RAG)\n(FR-03, FR-06)\n— structures search results\ninto prompt context"]
        AnswerSynth["✍️ Answer Synthesizer\n(FR-04, FR-05, FR-07)\n— grounds answer in context\n& appends citations\n⚡ streams tokens to CLI"]
        ErrorHandler["⚠️ Error Handler\n(NFR-02)\n— graceful degradation on\nsearch failure"]
    end                                                 :::agent

    %% ── LLM Layer ────────────────────────────────────────────
    subgraph LLM_LAYER["Local LLM Inference Layer (Ollama)"]
        LocalLLM["🧠 Local LLM\n(gemma4:e4b)\n— tool-calling / JSON mode\n— streaming generation\n⚡ quantised (Q4_K_M) for speed"]
    end                                                 :::llm

    %% ── Tool Layer ───────────────────────────────────────────
    subgraph TOOLS["External Tool Layer"]
        SearchEngine["🌍 DuckDuckGo Search\n(html.duckduckgo.com)\n— free, keyless, no API key\n— HTTP POST via httpx\n— optional SearXNG fallback\n— PageFetcher: top-N page text"]
    end                                                 :::search

    %% ── Cross-Cutting ───────────────────────────────────────
    subgraph CROSS["Cross-Cutting Services"]
        ExactCache["📦 Exact-Match Cache\n(TTL-based, in-memory,\nowned by AppContext → persists)
            \n— avoids redundant searches\n— configurable expiry"]
        SemanticCache["🌀 Semantic Cache\n(embeddings-based)
            \n— matches near-identical queries\n— FR-08, NFR-01"]
        Logger["📋 Audit Logger\n(local only, no PII sent out)
            \n— satisfies NFR-03"]
        Timer["⏱ Pipeline Instrumentation\n(FR-10, NFR-12)
            \n— per-step wall-clock tracking\n— structured timing logs"]
    end                                                 :::cache

    %% ── Phase 1 flows ─────────────────────────────────────────
    User         -->|"query text"| CLI
    CLI          -->|"user prompt"| KWFILTER

    %% Stage 1: Fast keyword pre-filter
    KWFILTER    -->|"ambiguous — needs LLM"| KWFILTER_LLM
    KWFILTER    -->|"keyword match → parametric"| KWFILTER_SKIP

    KWFILTER    -->|"realtime hit: search immediately, Stage 2 skipped (FR-09)"| SearchTool
    KWFILTER_LLM --> IntentDetect
    KWFILTER_SKIP -->|"known keyword → general knowledge"| LocalLLM

    %% Stage 2: LLM classification
    IntentDetect -->|"real-time query"| SearchTool
    IntentDetect -->|"parametric / general knowledge"| LocalLLM

    %% ── Search + Cache path ────────────────────────────────────
    SearchTool   --> ExactCache
    SearchTool   --> SemanticCache
    ExactCache   -->|"miss"| SemanticCache
    SemanticCache -->|"miss"| SearchEngine
    ExactCache   -->|"hit"| ContextBuilder
    SemanticCache -->|"hit"| ContextBuilder
    SearchEngine -->|"raw snippets"| ContextBuilder
    SearchTool   -->|"failure"| ErrorHandler
    ErrorHandler -->|"fallback message"| ContextBuilder

    %% ── Answer synthesis ──────────────────────────────────────
    ContextBuilder -->|"structured context"| AnswerSynth
    AnswerSynth    -->|"prompt + context"| LocalLLM
    LocalLLM       -->|"⚡ streaming tokens (FR-07)"| AnswerSynth
    AnswerSynth     -.-> ExactCache
    AnswerSynth     -.-> SemanticCache

    %% ── Output ─────────────────────────────────────────────────
    AnswerSynth -->|"grounded answer + citations"| CLI
    CLI         -->|"⚡ streaming response"| User

    %% ── Instrumentation ─────────────────────────────────────────
    Timer -.->|"timing data"| Logger

    %% ── Web UI flows (Phase 3, FR-11–FR-21) ────────────────────
    Browser  -->|"query"| WebUI
    WebUI    -->|"POST /stream (query in body, never in URL)"| KWFILTER
    KWFILTER -.->|"parallel search trigger (FR-09)"| SearchTool
    AnswerSynth -->|"grounded answer + citations"| WebUI
    WebUI    -->|"⚡ SSE /stream (FR-14)"| Browser
```

---

## 2. Technology Stack

| Layer | Component | Technology | Justification (for speed & efficiency) |
| :--- | :--- | :--- | :--- |
| **Presentation** | CLI + Web UI | `argparse` (CLI) + **FastAPI**/**Starlette** + vanilla HTML/CSS/JS | CLI provides minimal overhead for terminal users. FastAPI/Starlette serves as a lightweight ASGI web server for the browser UI — no heavy framework, starts in < 500 ms. The frontend uses vanilla HTML+CSS+JS with a custom Material Design system (no frameworks, no CDN deps — satisfies NFR-15). |
| **Orchestration** | Agent Framework | **LangGraph** | Stateless compiled graph (compiled once). Dependencies and per-request state travel in `config["configurable"]["ctx"]` (a `RunContext`), not module globals. |
| **LLM Engine** | Local Inference | **Ollama** (`gemma4:e4b` recommended) | Ollama runs as a lean daemon. Supports **streaming generation** (reduces time-to-first-token), **quantised model variants** (Q4_K_M gives 2–4× speedup), and **JSON mode** for structured output. Requests set `think:false` (reasoning models otherwise burn most of the budget on hidden tokens: measured 26 s → 6.6 s for a short grounded answer) and `keep_alive`; the model is pre-loaded at server start. Model is swappable via `--model` flag or `RAG_LLM_MODEL_NAME` env var (NFR-06). |
| **Web Search** | Search Engine | **DuckDuckGo** (`httpx` POST to `html.duckduckgo.com`) | Free, keyless, no API key. Uses direct HTTP POST to the HTML endpoint instead of the deprecated `duckduckgo-search` library (removed from dependencies), avoiding `primp` impersonation issues. Decodes `uddg` redirect links, detects bot-challenge pages and retries once. Optional **SearXNG** fallback via `FallbackSearch`. Top-N result pages are downloaded by `PageFetcher` (stdlib HTML text extraction) so answers are grounded on page text, not only ~150-character snippets. Latency ~1–2 s search + ≤ 3 s fetch (parallel, time-boxed). |
| **Keyword Pre-Filter** | Intent Detection (Stage 1) | **Custom regex + keyword dictionary** (`re` module, YAML config) | Zero-cost — runs in < 1 ms (NFR-08). No LLM call needed for ~30–50% of queries. Configurable via `config/keyword_filters.yaml`. |
| **Caching** | In-Memory (Exact) + Semantic | `TTLCache` (exact match, normalised key) + embedding similarity (semantic, **optional** `sentence-transformers` extra) | Two-layer cache owned by the process-wide `AppContext`, so entries survive between requests. The semantic layer adds a lexical-overlap guard (≥ 0.6 Jaccard) so "weather in Pune" never hits "weather in Delhi" (FR-08). |
| **Instrumentation** | Timing & Observability | Wall-clock tracking at each pipeline stage | Each pipeline run records per-stage duration (keyword filter, LLM classification, web search, context building, answer generation) for latency debugging (FR-10, NFR-12). |
| **Runtime** | Python | **Python 3.10+** | `httpx` for both Ollama and DuckDuckGo calls; `argparse` for CLI; `re` for keyword matching. Minimal dependency footprint. |

### 2.1 Why This Stack Is Fast & Efficient

| Design Decision | Impact |
| :--- | :--- |
| **Two-stage intent detection** (keyword pre-filter + LLM) | Stage 1 (keyword scan) completes in **< 1 ms** and catches ~30–50% of common parametric queries — **no LLM call at all** for those queries. For the remaining ambiguous cases, Stage 2 (LLM) provides accurate classification. |
| **Intent-gated search** (FR-01) | Skips the slowest step (web search) for ~60–80% of queries that are purely parametric — average latency drops to LLM-only time. |
| **Search without waiting for the LLM** (FR-09) | A real-time keyword hit goes **straight to search** with a heuristic query (filler stripped, year appended for recency words); the Stage 2 LLM call is skipped entirely. This removes a full LLM round-trip (observed 6 s on consumer hardware) instead of merely overlapping it. Stage 2 runs only for ambiguous queries and short follow-ups. |
| **Streaming LLM generation** (FR-07) | Time-to-first-token is sub-second; user sees incremental output rather than waiting for full generation. Perceived latency drops from "wait for full response" to "first token arrives in ≤ 3 s" (NFR-09). |
| **Two-layer cache** (exact + semantic) | Exact-match TTL cache returns repeated identical queries in < 10 ms. Semantic cache matches near-identical paraphrased queries using embedding similarity, raising hit rate from exact-match only to ≥ 30% for repeated sessions (FR-08). |
| **Model quantisation** (NFR-11) | Using Q4_K_M quantised variants (4-bit) instead of full-precision 16-bit cuts model size by 4× and generation time by 2–4×, with measured accuracy loss under 2% on standard benchmarks. |
| **Per-step instrumentation** (FR-10, NFR-12) | Each pipeline run logs wall-clock time per stage. Developers can identify bottlenecks (e.g., slow search, slow LLM) without guesswork. |
| **In-memory TTL cache** | No disk I/O; zero serialization cost; configurable expiry prevents stale results while keeping hot results fast. |
| **Lightweight orchestration** | LangGraph runs as a pure Python state machine — no heavy server, no container overhead. |
| **Minimal dependencies** | Core: `langgraph`, `httpx`, `pyyaml`, `starlette`, `uvicorn`. The embedding model for the semantic cache is an **optional extra** (`pip install ".[semantic]"`); without it only the exact cache is active and a single warning is logged. |
| **Lightweight ASGI server (FastAPI/Starlette)** | Starts in < 500 ms; serves static HTML/CSS/JS files and an SSE streaming endpoint with negligible overhead. |
| **Server-Sent Events (SSE) for browser streaming** | SSE is unidirectional, simpler than WebSockets and works through proxies. `POST /stream` (JSON body: query, settings, history) runs the pipeline and pushes `stage` / `token` / `done` frames; `GET /stream?query=` remains for compatibility but the UI uses POST so the question never appears in a URL, browser history or access log (NFR-03). |
| **Vanilla HTML/CSS/JS frontend** | Zero frontend build tooling, zero npm deps, zero CDN fetches. ~15 KB CSS + ~12 KB JS loads in < 200 ms. Custom Material Design via CSS Custom Properties. |
| **CSS Custom Properties for theming** | Two token sets define the entire light/dark palette. Theme switching is an atomic `data-theme` swap — no DOM rebuild. Persisted via `localStorage` (FR-17). |
| **Storage split** | Theme and settings are user preferences in `localStorage` (persist across reloads, shared by tabs). Chat history lives in `sessionStorage`: it survives a reload of the tab but never leaks into another tab (NFR-18, FR-15). *(v3.0's per-page-load random ID lost everything on reload.)* |
| **Configurable keyword lists** | Keyword/regex patterns defined in YAML — not hard-coded. Users extend without touching Python (NFR-06). |

---

## 3. Component Responsibilities & Data Flow

### 3.1 Query Intent Detection — Stage 1: Keyword Pre-Filter (FR-01)

**Purpose:** Rapidly classify obvious parametric queries without invoking the LLM at all.

- **Input:** Raw user prompt (lowercased, tokenized)
- **Process:**
  1. Apply a configurable set of regex patterns and keyword lists against the prompt.
  2. Keywords are categorized:
     - **Parametric signalers:** `"define"`, `"what is"`, `"who is"`, `"meaning of"`, `"explain"`, `"describe"`, `"list"`, `"what are"`, `"example of"`, `"difference between"`, `"how to"`, `"why does"`, `"what does ~ mean"`, `"synonym"`, `"antonym"`, `"formula for"`
     - **Real-time signalers:** `"latest"`, `"news"`, `"current"`, `"today"`, `"recent"`, `"update"`, `"price"`, `"stock"`, `"weather"`, `"score"`, `"election"`, `"results"`, `"forecast"`
  3. If a **parametric signaler** keyword matches with high confidence, emit `needs_search: false` — **skip Stage 2 entirely**.
  4. If a **real-time signaler** keyword matches, emit `needs_search: true` and search immediately (Stage 2 is **not** run — v4.0). A weak real-time word (e.g. "stock") loses to a matching parametric pattern ("how does the stock market work") unless a *strong time word* (`latest`, `today`, `now`, `current`, `right now`, `this week`…) is also present; the list is configurable as `realtime_strong_words`.
  5. If **no keyword matches** or the match is ambiguous, pass to Stage 2.
- **Output:** One of three signals:
  - `PARAMETRIC_KEYWORD` → bypass LLM; answer from parametric knowledge directly.
  - `REALTIME_KEYWORD` → search immediately with a heuristic query (follow-ups with history still go through Stage 2 for query rewriting).
  - `AMBIGUOUS` → proceed to Stage 2 LLM for full classification.
- **Efficiency note:** Runs in **< 1 ms** (pure regex + hash-set lookups). Catches ~30–50% of common queries with zero LLM cost.
- **Configuration:** Keyword lists are loaded from `config/keyword_filters.yaml` (or JSON) so users can extend or override without touching code.

### 3.2 Query Intent Detection — Stage 2: LLM Classification (FR-01)

**Purpose:** For queries the keyword filter could not confidently classify, use the LLM's semantic understanding.

- **Input:** The original user prompt (plus the keyword filter's hint, if any).
- **Process:** The LLM (with a system prompt instructing classification) determines whether the query requires real-time/verifiable information or can be answered from parametric knowledge.
- **Output:** A boolean flag (`needs_search: true/false`) + optionally a refined search query string.
- **Efficiency note:** This is a **single lightweight LLM call** (no search needed for classification itself). Because the keyword filter already handles obvious cases, this stage processes fewer queries overall.

### 3.3 Autonomous Web Search (FR-02)
- **Input:** Search query string from intent detector
- **Process:**
  1. Check in-memory cache for existing results (TTL = 5 minutes default).
  2. On cache miss, query the provider chain (DuckDuckGo HTML endpoint via `httpx`, optional SearXNG fallback) → `{title, snippet, url}`; redirect URLs are decoded, bot-challenge pages raise `SearchError`.
  3. `PageFetcher` downloads the top-N (default 2, one per domain, 3 s time-box, SSRF-guarded) result pages in parallel and attaches ~1200 characters of extracted main text (`SearchResult.content`). Failures keep the snippet only.
  4. Non-empty results are written to the exact and semantic caches (empty/failed lookups are never cached). One normalised key function is used on every read/write path.
  5. On cache hit, skip network entirely.
- **Output:** Structured list of search results, or empty list / error signal. `search_top_k` from Settings (and the UI) is honoured.

### 3.4 Context Injection — RAG (FR-03)
- **Input:** Raw search results `[{title, snippet, url}, ...]`
- **Process:** Format results into a structured context block prepended to the LLM's system prompt:
  ```
  Web search results retrieved on {today}:
  Source 1: {title}
    URL: {url}
    Summary: {snippet}
    Page text: {extracted text}      (when the page was fetched)
  Source 2: ...
  ```
- **Output:** Augmented system prompt with grounded context.

### 3.5 Grounded Answer Synthesis & Citation (FR-04, FR-05)
- **Input:** System prompt + search context + user query
- **Process:** When results exist, the system prompt (`ANSWER_SYNTHESIS_GROUNDED_SYSTEM`) states today's date and instructs the model to answer **only** from the numbered sources, cite with `[source N]`, say so when the sources do not answer the question, and flag stale/conflicting sources. Parametric answers use a separate prompt with no citation rule (the previous shared prompt caused fabricated `[source 1]` markers). If the model emits no markers, all retrieved sources are still attached as citation cards.
- **Output:** Final grounded answer with inline citations; `done` frame carries `grounded` and `search_error` so the UI can warn when an answer came from model memory.

### 3.6 Graceful Degradation (NFR-02)
- **Input:** Search failure signal (timeout, zero results, network error)
- **Process:** The error handler injects a fallback message: *"I couldn't retrieve live information for this query. Here's what I know from my training data: ..."* and passes control to the LLM without search context.
- **Output:** Answer from parametric knowledge + disclaimer.

### 3.7 Streaming Token Output (FR-07)

**Purpose:** Reduce perceived latency by sending tokens to the user as they are generated.

- **Input:** A response text being generated by the LLM.
- **Process:**
  1. The `LLMClient.generate()` method sets `stream=True` when calling Ollama's `/api/chat` endpoint.
  2. Ollama returns a newline-delimited JSON stream where each line contains a token delta under `message.content`.
  3. Each delta is forwarded synchronously to an `on_token` callback (a `sys.stdout.write`-like function in the CLI).
  4. The callback prints the token immediately and flushes, so the user sees incremental output.
- **Output:** Progressive token display on the user's terminal; the full response is also assembled in `GenerationResult.text` for citation extraction.
- **TTFT target:** ≤ 3 seconds (NFR-09).

### 3.8 Search Without LLM Round-Trip (FR-09)

**Purpose:** Remove avoidable LLM latency from the real-time path. (v2.0 overlapped the search with the Stage 2 call; measurement showed the classifier verdict almost never changed the outcome of a real-time keyword hit, so v4.0 removes the call instead.)

- **Input:** A Stage‑1 result of `REALTIME_KEYWORD`.
- **Process:**
  1. `route_intent` returns `needs_search=true` with `refined_query = heuristic_query(prompt)` (strip "please/tell me…", append the year when the query contains latest/news/current/recent).
  2. `execute_search` starts immediately; the first LLM call in the request is the streamed answer.
  3. If the conversation has history and the prompt is ≤ 6 words (a likely follow-up such as "and tomorrow?"), Stage 2 is still used to rewrite it into a standalone query.
- **Output:** Real-time latency = `search (+ page fetch) + answer`; no classification term.
- **Saving:** one full LLM round-trip (≈ 1.5–6 s depending on hardware) per real-time query.

### 3.9 Semantic Query Caching (FR-08)

**Purpose:** Extend caching beyond exact-string matches to cover semantically similar queries, increasing cache hit rate in interactive sessions.

- **Input:** A user query (raw text).
- **Process:**
  1. The system first performs an **exact-match lookup** in the TTL cache (O(1) hash lookup).
  2. On exact miss, it computes a lightweight embedding vector for the query using a small local embedding model (`all-MiniLM-L6-v2` via the **optional** `sentence-transformers` extra; absent → layer disabled, one warning).
  3. The embedding is compared (cosine similarity) against embeddings of recently cached queries. A match needs cosine ≥ 0.92 **and** word-set (Jaccard) overlap ≥ 0.6, so queries differing only in an entity ("weather in Pune/Delhi") do not collide.
  4. Both caches live in the `AppContext` (process lifetime) and are thread-safe.
- **Output:** Cached search results or answer, reducing latency to < 50 ms (embedding + lookup) instead of 2–15 s (full pipeline).
- **Target hit rate:** ≥ 30% of repeated queries in a session (OBJ-5).

### 3.10 Pipeline Stage Instrumentation (FR-10, NFR-12)

**Purpose:** Provide visibility into where time is spent in each pipeline run, enabling targeted optimisation.

- **Input:** The `AgentState.start_time` timestamp.
- **Process:** Each node records entry/exit on the request's own `PipelineTimer` (`RunContext.timer`; `perf_counter`, so sub-millisecond stages such as the keyword filter are reported). The summary is attached to the final state and the SSE `done` frame:
  ```
  timing = {
      "keyword_filter_ms": 0.4,
      "llm_classification_ms": 1520,
      "web_search_ms": 2100,
      "context_building_ms": 30,
      "answer_generation_ms": 8500,
  }
  ```
- **Output:** A structured timing log entry emitted after each completed pipeline run, showing per-stage and total duration.

### 3.11 Web UI Server — ASGI Endpoint Layer (FR-11)

**Purpose:** Serve the Material Design web frontend and expose an API endpoint that the browser calls to submit queries and receive streaming responses.

- **Input:** HTTP request from user's browser.
- **Process:**
  1. On startup, the server binds to a configurable port (default `8080`) on `localhost`.
  2. Static file routes (`/`, `/index.html`, `/style.css`, `/app.js`) serve the frontend assets from a `src/ui/static/` directory.
  3. A `POST /query` endpoint accepts `{"query": "..."}` JSON, runs the pipeline and returns `{answer, citations[{title,url,snippet}]}` for non-streaming use.
  4. `POST /stream` accepts `{query, model?, temp?, maxT?, topK?, history?}` (values validated and clamped; history roles/length sanitised) and streams SSE frames. `GET /stream?query=` is kept for compatibility only.
  5. uvicorn runs with `access_log=False`; the model is pre-loaded by `AppContext.warm_up()` at start-up.
- **Output:** Static HTML/CSS/JS for GET requests; streaming SSE `data:` frames for streaming queries.

### 3.12 SSE Streaming to Browser (FR-14)

**Purpose:** Deliver LLM tokens progressively to the browser as they are generated.

- **Input:** Token deltas from the `LLMClient.generate(stream=True)` callback.
- **Process:**
  1. The browser sends a streaming query via `POST /stream` (JSON body).
  2. The server sets `Content-Type: text/event-stream` and `Cache-Control: no-cache` headers.
  3. The server runs `run_agent()` in a worker thread. The event loop is captured once and every callback uses `loop.call_soon_threadsafe(queue.put_nowait, …)` (v3.0 called `get_event_loop()` from the worker thread, which fails off the main thread and fell back to a non-thread-safe `put_nowait`). Frames:
     ```
     data: {"stage": "Searching the web…", "label": "Searching the web…"}
     data: {"token": "The"}
     data: {"token": " latest"}
     data: {"done": true, "citations": [{"title","url","snippet"}], "grounded": true,
            "search_error": "", "timing": {...}}
     data: [DONE]
     ```
  4. A `threading.Event` (`cancel`) is set when the stream generator closes (browser aborted); `LLMClient` checks it between chunks and stops generation.
  5. The browser's `fetch()` reads the response body as a `ReadableStream`, decodes each `data:` line, and appends tokens to the chat bubble DOM.
- **Output:** Progressive token rendering in the browser's chat view.
- **TTFT target:** ≤ 3 seconds from browser submit to first rendered token (NFR-09).
- **Why SSE over WebSockets:** SSE is unidirectional (server→client), matching our streaming pattern. It works through HTTP proxies, requires no special handshake, and is simpler on both server (`async for` over LLM stream) and client (single `fetch()` + `ReadableStream`).

### 3.13 Material Design Component System (FR-12, NFR-16)

**Purpose:** Provide a consistent, visually polished UI using a custom Material Design-inspired component library — no external framework dependency.

- **Components implemented in CSS:**
  | Component | CSS Pattern | Material Trait |
  | :--- | :--- | :--- |
  | **Chat bubble** | `.chat-bubble` — rounded 12 px corners, subtle box-shadow | Elevation + rounded corners |
  | **Citation card** | `.citation-card` — white bg, left border accent, 8 px radius, hover elevation | Card + elevation |
  | **Input field** | `.query-input` — full-width, no border (underline only), floating label | Material text field |
  | **Button** | `.md-btn` — elevated, ripple-effect via CSS `::after` animation | Contained button |
  | **Sidebar** | `.history-sidebar` — fixed-width, collapses via `transform: translateX(-100%)` | Responsive panel |
  | **Typography** | `.headline`, `.subhead`, `.body`, `.caption` — single font family, 4 weight/size steps | Material type scale |
  | **Settings drawer** | `.settings-drawer` — slides from right, `position: fixed`, backdrop overlay | Modal drawer |
  | **Status indicator** | `.status-pill` — inline badge with label and animated ellipsis | Chip / progress |
- **Theme tokens** as CSS Custom Properties: `:root` defines light palette; `[data-theme="dark"]` overrides each token.
- **Target asset sizes:** `index.html` < 5 KB, `style.css` < 15 KB, `app.js` < 12 KB.

### 3.14 Query Input Interface (FR-13)

- **Process:** `<textarea>` captures multi-line query; submit via Enter or button → disables input, shows spinner, initiates `GET /stream?query=...`, appends user chat bubble. On completion, input re-enabled.

### 3.15 Chat History Sidebar (FR-15)

- **Process:** Completed `{query, answer, citations, timestamp}` saved to `sessionStorage` (per tab, survives reload). Sidebar lists queries reverse-chronologically; click restores the full view. The last 3 turns are sent with each request as `history` so follow-ups work. No server-side session state (NFR-18).

### 3.16 Settings Panel (FR-19)

- **Process:** Gear icon toggles drawer. Controls: model name, temperature (slider), max tokens, search top‑K. Persisted to `localStorage` (global preference); sent in the `POST /stream` body. The server derives a per-request `Settings` (`dataclasses.replace`) and clamps values (top-K 1–10, max tokens 16–8192). `topK` is now honoured by the search node. Defaults: `gemma4:e4b`, `0.0`, `2048`, `5`.

### 3.17 Pipeline Stage Status Indicator (FR-21)

- **Process:** Pipeline nodes call `RunContext.stage(label)`; the server forwards each as an SSE `{"stage", "label"}` frame (no more `__stage__:` string prefix smuggled through the token callback). Labels never contain query text. Browser updates a status pill below the input. On completion — "Ready" fades out after 2 s.

---

### 3.18 Application & Request Contexts (v4.0)

**Problem (v3.0):** dependencies, the streaming callback and the `PipelineTimer` were module-level mutable state, and `run_agent()` rebuilt caches/clients on every call. Two concurrent requests overwrote each other's `on_token`/timer (cross-tab token leakage, violating NFR-18) and the caches could never hit (FR-08 structurally 0%).

**Design:**

| Context | Lifetime | Holds |
| :--- | :--- | :--- |
| `AppContext` (`src/agent/context.py`) | Process (cached per infrastructure signature by `get_app_context`) | keyword filter, search provider chain, `PageFetcher`, exact + semantic cache, default `LLMClient` |
| `RunContext` | One query | request `Settings` (model/temperature/top-K overrides), `on_token`, `on_stage`, `cancel` event, `history`, own `PipelineTimer`, classifier bound to the request's LLM client |

`run_agent(prompt, settings, on_token, *, on_stage, cancel, history, app)` builds a `RunContext` from the `AppContext`, passes it to the (once-compiled, stateless) LangGraph through `config["configurable"]["ctx"]`, and closes a private `LLMClient` only if the request overrode LLM parameters. Nodes resolve the context via `resolve_context(config)`; a `ContextVar` fallback serves direct node calls in unit tests (`configure_deps`).

## 4. Sequence Diagram (Typical Request)

```mermaid
sequenceDiagram
    participant U as User
    participant B as Browser (Web UI)
    participant S as Web Server (ASGI)
    participant AG as Agent Orchestrator
    participant KW as Keyword Pre-Filter
    participant LLM as LLM (Ollama)
    participant C as Cache
    participant D as DuckDuckGo

    %% ── Scenario A: Real-time query via Web UI (SSE streaming) ──
    U->>B: Type "What is the latest news on AI?"
    B->>S: POST /stream {"query": "What is the latest news on AI?", "history": [...]}
    S->>AG: run_agent(prompt)

    Note over AG: Stage 1: Keyword Pre-Filter (< 1 ms)
    AG->>KW: scan(prompt)
    KW-->>AG: REALTIME_KEYWORD (matched "news" + "latest")

    Note over AG: Real-time hit → Stage 2 skipped (v4.0)
    AG->>AG: heuristic_query(prompt) = "latest news on AI 2026"

    Note over AG: Check Cache
    AG->>C: get("AI latest news 2026")
    C-->>AG: MISS

    Note over AG: Web Search
    AG->>D: search("AI latest news 2026")
    D-->>AG: [{title, snippet, url}, ...]
    AG->>D: PageFetcher: GET top-2 pages (parallel, 3 s)

    Note over AG: Update Cache + Build Context
    AG->>C: put("AI latest news 2026", results, TTL=300s)
    AG->>AG: format → context block

    Note over AG: Answer Synthesis with Streaming
    AG->>LLM: system + context + user_prompt
    S-->>B: SSE data: {"stage":"generate","label":"Generating answer…"}
    LLM-->>AG: token "The"
    AG-->>S: token delta
    S-->>B: SSE data: {"token": "The"}
    LLM-->>AG: token " latest"
    AG-->>S: token delta
    S-->>B: SSE data: {"token": " latest"}
    LLM-->>AG: token " news…"
    AG-->>S: token delta
    S-->>B: SSE data: {"token": " news…"}
    LLM-->>AG: DONE
    S-->>B: SSE data: {"done":true,"citations":[...]}
    B->>B: Render citation cards below answer
    B->>U: Display complete answer with streaming animation

    %% ── Scenario B: Parametric query (keyword skip) ──
    U->>B: Type "What is photosynthesis?"
    B->>S: POST /stream {"query": "What is photosynthesis?"}
    S->>AG: run_agent(prompt)

    Note over AG: Stage 1: Keyword Pre-Filter (< 1 ms)
    AG->>KW: scan("What is photosynthesis?")
    KW-->>AG: PARAMETRIC_KEYWORD (matched "what is")
    Note over AG: → SKIP Stage 2, answer from parametric knowledge

    AG->>LLM: system + user_prompt (no search context)
    S-->>B: SSE data: {"stage":"generate","label":"Generating answer…"}
    LLM-->>AG: streaming answer
    AG-->>S: token deltas
    S-->>B: SSE data: {"token":"Photosynthesis is..."}
    S-->>B: SSE data: {"done":true,"citations":[]}
    B->>U: "Photosynthesis is the process by which..."
```

---

## 5. Performance Budget (NFR-01)

| Step | Target Latency | Notes |
| :--- | :---: | :--- |
| **Keyword Pre-Filter** (Stage 1) | **≤ 0.001 s** (< 1 ms) | Pure regex + hash-set; no LLM, no network. NFR-08. |
| **Intent Detection** (LLM call — Stage 2) | ≤ 1.5–6 s | Only for *ambiguous* queries and short follow-ups; output capped at 160 tokens. **Skipped** for real-time keyword hits (FR-09). Measured ≈ 6 s on a 6.5 GB model, which is why avoiding it matters. |
| **Web Search** (cache miss) | ≤ 2.0 s (+ ≤ 3 s page fetch) | DuckDuckGo HTML endpoint via httpx; page fetch is parallel and time-boxed. |
| **Web Search** (exact cache hit) | ≤ 0.01 s | In-memory TTL lookup (O(1)). |
| **Web Search** (semantic cache hit) | ≤ 0.05 s | Embedding + cosine similarity; enables near-identical query reuse (FR-08). |
| **Context Formatting** | ≤ 0.1 s | String operations only. |
| **Answer Generation** (LLM) | ≤ 10 s | Streaming enabled (FR-07), TTFT ≤ 3 s (NFR-09). Quantised model (Q4_K_M) gives 2–4× speedup (NFR-11). |
| **Web UI Cold-Start** (server + assets) | **≤ 2 s** | ASGI server starts in < 500 ms; static assets (~27 KB total) served in < 200 ms on localhost. NFR-13. |
| **SSE Time-to-First-Token** (browser) | ≤ 3 s | Pipeline overhead + first token from LLM. User sees first characters within 3 s of pressing Enter (NFR-09). |

### Latency by Scenario

| Scenario | Latency Breakdown | **Total** | Frequency |
| :--- | :--- | :---: | :---: |
| **Parametric + keyword hit** | KW (< 1 ms) → LLM answer (≤ 10 s) | **≤ 10.1 s** | ~30–50% of queries |
| **Real-time + cache hit (exact)** | KW (< 1 ms) → cache HIT (< 0.01 s) → context (≤ 0.1 s) → LLM answer (≤ 10 s) | **≤ 10.2 s** | ~10–15% (in-session repeats) |
| **Real-time + cache hit (semantic)** | KW (< 1 ms) → embedding + search (≤ 0.05 s) → cache HIT → context (≤ 0.1 s) → LLM answer (≤ 10 s) | **≤ 10.2 s** | ~10–15% (paraphrase repeats) |
| **Real-time + cache miss (v4.0, no Stage 2)** | KW (< 1 ms) → search (≤ 2.0 s) + page fetch (≤ 3 s) → context (≤ 0.1 s) → LLM answer (≤ 10 s) | **≤ 15.1 s worst case; typically ≈ 9–10 s** | ~30–40% of queries |
| **Ambiguous query** | KW → Stage 2 LLM (≤ 6 s) → [search] → LLM answer | **≤ 18 s on slow hardware** | ~20–30% of queries |
| **Search failure** | KW (< 1 ms) → search error → ErrorHandler → LLM answer (≤ 10 s); UI shows a "from model knowledge" notice | **≤ 10 s** | Degradation path |

> **Measured (v4.0, local `gemma4:e4b`, ≈ 14 tok/s):** warm parametric answer TTFT ≈ 1.4–3.6 s, total ≈ 4 s; grounded answer total ≈ 6.6 s with `think:false` (26 s with thinking enabled). Cold model load ≈ 15 s — hidden by start-up warm-up. Run `python scripts/bench.py --live` to reproduce on your hardware.
>
> **Assumptions:** GPU or Apple Silicon; model size ≤ 7B parameters; DuckDuckGo latency ~1 s.
>
> **Key insight:** In the **keyword-hit** scenario (30–50% of queries), the system skips **both** the LLM intent-detection call and the entire search pipeline — yielding a **≤ 10.1 s** response with zero extra overhead.

---

## 6. Modularity & Swappability (NFR-06)

Each component is abstracted behind a protocol / interface:

| Component | Interface / Protocol | Swappable With |
| :--- | :--- | :--- |
| Keyword Pre-Filter | `KeywordFilter(scan(prompt))` → `ParametricSignal \| RealtimeSignal \| Ambiguous` + matched keywords | Regex-based, LLM-based, hybrid, or custom ML classifier |
| LLM Engine | `LLMEngine(ollama_base_url, model_name)` → `generate(prompt, stream)` | Ollama, LM Studio, llama.cpp, OpenAI-compatible local servers |
| Search Provider | `SearchProvider.search(query, top_k)` → `list[SearchResult]` | DuckDuckGo (default), SearXNG (implemented, via `FallbackSearch`), Google Programmable Search, Bing (if key available) |
| Page Fetcher | `PageFetcher.enrich(results)` → results with `content` | Disabled with `fetch_pages=0`; swap for readability/trafilatura extractors |
| Cache Backend | `Cache(get, put, invalidate)` → `dict | redis | diskcache` | In-memory, Redis, SQLite, file-based |
| Orchestration | LangGraph `StateGraph` → compiled `graph` | LangGraph, LangChain AgentExecutor, custom `asyncio` loop |
| **Web Server** | ASGI app → Starlette/FastAPI `routes` | FastAPI, Starlette, Quart, aiohttp |
| **Frontend UI** | Static HTML/CSS/JS in `src/ui/static/` | Custom vanilla implementation; swappable to any static server (nginx, Caddy) |
| **Browser Streaming** | SSE protocol via `POST /stream` | Server-Sent Events, WebSocket (if bidirectional needed), chunked transfer |

---

## 7. Directory Structure (Proposed)

```
search-agent-web/
├── docs/
│   ├── business-requirements.md
│   ├── problem-statement.md
│   └── architecture.md                  ← this file
├── src/
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── context.py                   # AppContext (shared) + RunContext (per request)
│   │   ├── graph.py                     # LangGraph state graph definition
│   │   ├── nodes.py                     # Node functions (intent, search, context, answer)
│   │   ├── prompts.py                   # Classification / grounded / parametric prompts
│   │   └── state.py                     # Typed state dataclass
│   ├── llm/
│   │   ├── __init__.py
│   │   └── client.py                    # Ollama client abstraction (streaming, JSON mode)
│   ├── search/
│   │   ├── __init__.py
│   │   ├── duckduckgo.py                # DuckDuckGo search provider (httpx HTML endpoint)
│   │   ├── searxng.py                   # Optional SearXNG provider
│   │   ├── chain.py                     # FallbackSearch (provider chain)
│   │   ├── fetcher.py                   # PageFetcher — page text extraction
│   │   └── base.py                      # Abstract search provider protocol
│   ├── intent/
│   │   ├── __init__.py
│   │   ├── keyword_filter.py            # Keyword/regex pre-filter (Stage 1, < 1 ms)
│   │   └── llm_classifier.py            # LLM-based intent classifier (Stage 2)
│   ├── cache/
│   │   ├── __init__.py
│   │   ├── ttl_cache.py                 # TTL-based in-memory exact-match cache
│   │   └── semantic_cache.py            # Embedding-based semantic cache (FR-08)
│   ├── instrumentation/
│   │   ├── __init__.py
│   │   └── timer.py                     # Per-step wall-clock tracking (FR-10, NFR-12)
│   ├── ui/
│   │   ├── __init__.py
│   │   ├── cli.py                       # CLI entry point (argparse, streaming output)
│   │   ├── server.py                    # ASGI web server (FastAPI/Starlette) — FR-11
│   │   └── static/                      # Web UI static assets — FR-12 to FR-21
│   │       ├── index.html               # Main page (Material Design layout)
│   │       ├── style.css                # All styles + theme tokens (~15 KB)
│   │       └── app.js                   # SSE client, history, settings, theme (~12 KB)
│   └── config.py                        # Central configuration
├── config/
│   └── keyword_filters.yaml             # Configurable keyword & regex lists for Stage 1
├── scripts/
│   └── bench.py                         # Routing/latency benchmark (offline + --live)
├── tests/
│   ├── eval/golden_queries.yaml         # 40-query routing golden set (OBJ-1)
│   ├── test_architecture_v4.py          # contexts, SSE, fetcher, DDG, intent
│   ├── test_eval_routing.py             # Stage-1 accuracy regression guard
│   └── ...                              # unit/integration suites
├── requirements.txt
├── setup.py (or pyproject.toml)
└── README.md
```

---

## 8. Key Design Decisions for Speed & Efficiency

| Decision | Rationale |
| :--- | :--- |
| **LangGraph over LangChain AgentExecutor** | LangGraph gives explicit control over the graph — no hidden overhead; allows parallel branches and conditional edges (skip search if intent is parametric). |
| **Two-stage hybrid intent detection** (keyword pre-filter + LLM) | A pure-regex keyword pre-filter catches ~30–50% of queries in < 1 ms with **zero LLM cost**. Only ambiguous queries proceed to Stage 2 (LLM classification). This dramatically reduces total LLM calls and improves perceived latency. |
| **Parallel search & classification** (FR-09) | The keyword filter dispatches web search immediately on a realtime hint, **before** LLM classification completes. Search I/O (~1–2 s) overlaps with classification (~1.5 s), saving the sequential wait. |
| **Streaming responses** (FR-07) | The `LLMClient` sends token deltas to a callback as they arrive. The CLI prints them immediately (with flush), so the user sees text appearing within ≤ 3 s instead of waiting for the full response. |
| **Two-layer cache** (exact + semantic) | The exact-match TTL cache (O(1) lookup) handles repeated identical queries. The semantic cache layer (embedding + cosine similarity) catches near-identical paraphrased queries, raising the effective hit rate to ≥ 30% for repeated sessions. |
| **Model quantisation** (NFR-11) | Using Q4_K_M quantised variants reduces model size from ~16 GB to ~4 GB and generation time by 2–4×, with measured accuracy loss under 2% on standard benchmarks. The model name is configurable via `--model` flag or `RAG_LLM_MODEL_NAME` env var. |
| **Per-step instrumentation** (FR-10, NFR-12) | Each node logs its wall-clock duration to a structured `timing` dict on the pipeline state. After each run, a timing summary is emitted, enabling data-driven optimisation of slow stages. |
| **In-memory TTL cache** | No disk I/O; zero serialization cost; configurable expiry prevents stale results while keeping hot results fast. |
| **Minimal dependencies** | Only `langgraph`, `httpx`, and `pyyaml` — no heavy ML frameworks, no vector DB, no embedding model. |
| **Configurable keyword lists** | Keyword/regex patterns are defined in a YAML config file, not hard-coded. Users can extend, remove, or reclassify keywords without modifying Python source code — satisfying NFR-06 (maintainability). |
| **Lightweight ASGI server** | FastAPI/Starlette starts in < 500 ms and serves the entire UI — static files and SSE endpoint — with no WSGI-to-ASGI bridge, no reverse proxy, no container. |
| **SSE for browser streaming** (FR-14) | The server exposes a `/query` endpoint that triggers the pipeline and a `/stream` endpoint that pushes LLM tokens as SSE `data:` frames. The browser consumes these via the `fetch` API's `body` reader — no WebSocket complexity, no polling. |
| **Vanilla frontend — no framework** (NFR-15) | The UI is built with hand-crafted HTML, CSS, and JS using CSS Custom Properties for theming and CSS Grid for responsive layout. Zero npm packages, zero CDN references, zero build step. Total transfer is ~27 KB (CSS + JS). |
| **CSS Custom Properties theming system** (FR-17) | A `:root` token set defines the complete light palette; a `[data-theme="dark"]` overrides each token. The theme toggle swaps the attribute on `<html>` — an O(1) DOM operation. `localStorage` persists preference across reloads. |
| **Tab-scoped history, global preferences** (NFR-18) | History in `sessionStorage` (per tab, reload-safe); theme/settings in `localStorage`. The backend stores no session state. Server-side isolation comes from `RunContext`, not from the browser. |
| **No module-level mutable state** (v4.0) | `AppContext` (shared, thread-safe) + `RunContext` (per request) — see §3.18. |
| **Queries never in URLs or logs** (v4.0, NFR-03) | `POST /stream`, `access_log=False`, stage labels free of query text. |
| **Thinking off by default** (v4.0) | `think:false` + `keep_alive` + start-up warm-up; `llm_think=true` re-enables reasoning for users who prefer quality over speed. |
| **Page text over snippets** (v4.0) | Highest-impact quality lever for "latest/news/price" questions; bounded (2 pages, 3 s, 1200 chars, SSRF-guarded) and fully optional. |

---

## 9. Keyword Pre-Filter Configuration Format

The keyword filter loads its patterns from `config/keyword_filters.yaml`. This file defines regex patterns and word lists that the pre-filter uses to classify prompts without an LLM call.

> **Note (v4.0):** the implementation uses the *flat* schema in `config/keyword_filters.yaml` (`realtime_exact_phrases`, `parametric_regex_patterns`, `realtime_strong_words`, …) — see `src/config.py`. The nested schema below is the original design sketch. Contradictory real-time entries (`define *`, `tell me about *`, `show me *`, `what does * mean`) and over-broad regexes (`rate`, `market`, `who is the`) were removed.

### 9.1 Schema

```yaml
# config/keyword_filters.yaml

# ── Parametric keywords → answer from model's knowledge (no search) ──
parametric:
  exact_phrases:                           # Case-insensitive substring match
    - "what is"
    - "who is"
    - "what are"
    - "meaning of"
    - "definition of"
    - "explain"
    - "describe"
    - "list"
    - "example of"
    - "difference between"
    - "how to"
    - "why does"
    - "how does"
    - "synonym for"
    - "antonym of"
    - "formula for"
    - "define"
    - "what does * mean"                   # wildcards supported
  single_words:
    - "define"
    - "explain"
    - "describe"
    - "summarize"
    - "outline"

# ── Real-time keywords → may need web search ──
real_time:
  exact_phrases:
    - "latest news"
    - "breaking news"
    - "current events"
    - "stock price"
    - "today's weather"
    - "election results"
    - "sports scores"
    - "live updates"
  single_words:
    - "latest"
    - "news"
    - "current"
    - "today"
    - "recent"
    - "update"
    - "price"
    - "stock"
    - "weather"
    - "score"
    - "election"
    - "forecast"
    - "poll"

# ── Confidence threshold ──────────────────────────────────────
# Minimum number of keyword matches to trigger the parametric shortcut.
# Higher values reduce false positives but increase LLM calls.
min_matches_for_parametric_skip: 1

# ── Regex overrides (advanced) ─────────────────────────────────
# Raw regex patterns evaluated in order; first match wins.
regex_overrides:
  parametric_patterns:
    - "^what (is|are|was|were) .+"           # "What is X"
    - "^who (is|was|are) .+"                  # "Who is X"
    - "^define .+"                            # "define X"
    - "^explain .+"                           # "explain X"
    - "^how (to|does|do|can) .+"              # "how to X"
    - "^why (does|do|is|are|would) .+"        # "why does X"
    - "^what does .+ mean"                    # "what does X mean"
  real_time_patterns:
    - "(latest|breaking|recent) (news|updates|events)"
    - "stock (price|market|quote)"
    - "today['’]s (weather|news|temperature)"
    - "(election|sports) (results|scores|updates)"
    - "^what['’]s the (weather|temperature|forecast)"
```

### 9.2 How the Filter Uses This Config

1. **Tokenize and lowercase** the user prompt.
2. **Check `real_time` patterns first** — if matched, emit `REALTIME_KEYWORD` (proceed to Stage 2 LLM for confirmation; catches "latest news on AI" → LLM refines the query).
3. **Check `parametric` patterns** — if a match count ≥ `min_matches_for_parametric_skip`, emit `PARAMETRIC_KEYWORD` (skip Stage 2 entirely; "what is photosynthesis" → no LLM needed for classification).
4. **Check `regex_overrides`** — evaluated in order; first match determines the signal (useful for complex patterns like "what does X mean").
5. If **no pattern matches**, emit `AMBIGUOUS` → proceed to Stage 2 LLM classification.

### 9.3 Edge Cases Handled

| Scenario | Behavior |
| :--- | :--- |
| "What is the latest news on AI?" | `parametric` matches "what is" but `real_time` also matches "latest news" → **real-time takes priority** (proceed to Stage 2) |
| "Define photosynthesis" | `regex_overrides` matches `^define .+` → `PARAMETRIC_KEYWORD` (skip Stage 2) |
| "What does the word effervescent mean?" | `parametric` "what does * mean" + `regex` `^what does .+ mean` → `PARAMETRIC_KEYWORD` |
| "How do I change a tire?" | `parametric` "how to" → `PARAMETRIC_KEYWORD` |
| "How does the stock market work?" | `parametric` "how does" → `PARAMETRIC_KEYWORD` (general knowledge) |
| "What is the stock price of AAPL right now?" | `real_time` "stock" + `price` → `REALTIME_KEYWORD` → Stage 2 confirms web search |
| "Tell me about black holes" | No keyword match → `AMBIGUOUS` → Stage 2 LLM decides |
| "What's the weather like tomorrow?" | `real_time` regex `^what['’]s the (weather|temperature|forecast)` → `REALTIME_KEYWORD` → Stage 2 |

---

## 10. v4.0 Review Outcome — Deferred Items & Known Limits

| Item | Status |
| :--- | :--- |
| Native Ollama **tool-calling** for the search decision (problem statement §3) | **Deferred.** Intent remains keyword filter + JSON classifier. Planned: expose `web_search` as a tool for ambiguous queries with the classifier as fallback for models without tool support. |
| Live verification of DuckDuckGo `uddg` redirect decoding | Unit-tested against the documented href shape; not verified against a live response in the review environment (TLS interception blocked outbound HTTPS). Run `python scripts/bench.py --live` on a normal network. |
| Citation faithfulness scoring | Manual spot-check only; the bench reports routing, TTFT and latency. |
| Cancellation of an in-flight *search* | Only LLM generation is cancelled; a search/fetch in progress finishes (time-boxed). |
| NFR-01 (≤ 15 s) on slow hardware | Met for parametric and real-time paths with `think:false`; ambiguous queries on ≤ 14 tok/s hardware can reach ≈ 18 s. |
