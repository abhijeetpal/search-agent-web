# Test Plan — Local Web Search RAG Agent

| Attribute | Detail |
|:----------|:-------|
| **Document** | RAG-QA-001 — Test Plan & Traceability Matrix |
| **Version** | 1.0 |
| **Date** | 2026-11-07 |
| **Author** | QA Engineer |
| **Phase** | P5 — QA & Acceptance |

---

## 1. Scope

This document defines the **test strategy, test cases, traceability matrix, and acceptance criteria** for the
Local Web Search RAG Agent. It covers all 7 functional requirements (FR‑01–FR‑06) and all 7 non‑functional
requirements (NFR‑01–NFR‑07) defined in `docs/business-requirements.md`.

### In Scope

- Unit tests for each module (keyword filter, intent classifier, LLM client, search providers, cache, CLI)
- Integration tests for the full agent pipeline (LangGraph orchestration)
- Edge-case tests covering Architecture §9.3 scenarios
- Non-functional tests (performance/latency, graceful degradation, privacy, offline readiness)
- Acceptance tests for business objectives (OBJ‑1–OBJ‑4)

### Out of Scope

- UI/UX testing beyond CLI (no web UI or graphical interface)
- Multi-modal capabilities
- Cross-browser or mobile testing

---

## 2. Test Environment

### 2.1 Hardware Matrix

| Profile | Spec | Minimum | Recommended |
|:--------|:-----|:--------|:------------|
| **Consumer Laptop** | CPU, RAM | 8 GB RAM, 4 cores | 16 GB RAM, 8 cores |
| **Desktop** | CPU, RAM, GPU | 16 GB RAM, 6 cores | 32 GB RAM, NVIDIA/AMD GPU |
| **Apple Silicon** | Apple M1+ | 16 GB RAM | 32 GB RAM |

### 2.2 Software Requirements

| Component | Version (min) | Notes |
|:----------|:---------------|:------|
| Python | ≥ 3.10 | CPython 3.10–3.12 |
| Ollama | ≥ 0.1.0 | Local inference daemon |
| duckduckgo-search | ≥ 6.0 | Keyless search |
| langgraph | ≥ 0.1.0 | Agent orchestration |
| httpx | ≥ 0.27.0 | Ollama HTTP client |
| OS | Windows 10+, macOS 13+, Linux kernel 5+ | Cross-platform |

### 2.3 Test Fixtures (`tests/conftest.py`)

```python
import pytest
from src.config import Settings, load_keyword_config
from src.intent.keyword_filter import KeywordFilter
from src.search.base import SearchResult
from src.cache.ttl_cache import TTLCache

@pytest.fixture
def settings() -> Settings:
    """Default application settings."""
    return Settings()

@pytest.fixture
def keyword_filter(settings) -> KeywordFilter:
    """KeywordFilter seeded from the real YAML config."""
    cfg = load_keyword_config(settings.keyword_filters_path)
    return KeywordFilter(cfg)

@pytest.fixture
def mock_search_provider():
    """Returns 3 fake SearchResult objects."""
    class _MockSearch:
        def search(self, query, top_k=5):
            return [
                SearchResult(title="Result 1", snippet="First snippet", url="https://ex.com/1"),
                SearchResult(title="Result 2", snippet="Second snippet", url="https://ex.com/2"),
                SearchResult(title="Result 3", snippet="Third snippet", url="https://ex.com/3"),
            ]
    return _MockSearch()

@pytest.fixture
def mock_llm_client():
    """Returns canned classification + answer."""
    from src.llm.client import GenerationResult
    class _MockLLM:
        def generate(self, system="", user="", stream=False, json_mode=False, on_token=None):
            if json_mode:
                return GenerationResult(
                    text='{"needs_search": true, "refined_query": "test query", "reason": "test"}',
                    raw={}, model="test", finish_reason="stop",
                )
            return GenerationResult(
                text="This is a test answer. [source 1]",
                raw={}, model="test", finish_reason="stop",
            )
    return _MockLLM()

@pytest.fixture
def mock_cache():
    """TTLCache with short TTL for testing."""
    return TTLCache(default_ttl=1.0, max_size=10)

@pytest.fixture
def mock_httpx_client(monkeypatch):
    """Mock httpx.Client for offline LLM testing."""
    import httpx
    return monkeypatch
```

---

## 3. Traceability Matrix

| Req. ID | Requirement | Test Case(s) | Priority | Phase |
|:--------|:------------|:-------------|:---------|:------|
| **FR-01** | Query Intent Detection | KW-001–KW-012, IC-001–IC-004 | High | P5-2 |
| **FR-02** | Autonomous Web Search | SR-001–SR-003, AG-002a | High | P5-3 |
| **FR-03** | Retrieval & Context Injection | AG-004–AG-005 | High | P5-4 |
| **FR-04** | Grounded Answer Synthesis | AG-006, AG-006a | High | P5-4 |
| **FR-05** | Source Citation | AG-007, AG-009, CLI-003 | Medium | P5-4 |
| **FR-06** | Search Result Structuring | SR-004 | Medium | P5-3 |
| **NFR-01** | Performance (≤ 15 s) | PERF-001–PERF-006 | High | P5-5 |
| **NFR-02** | Graceful Degradation | AG-008, AG-008b, AG-008c, SR-002, SR-003, AG-010 | High | P5-4 |
| **NFR-03** | Privacy & Data Sovereignty | SEC-001, SEC-001a, SEC-002 | High | P5-6 |
| **NFR-04** | Zero API Cost | SEC-003, SEC-003a, SEC-003b | High | P5-6 |
| **NFR-05** | Usability | CLI-001–CLI-006 | Medium | P5-3 |
| **NFR-06** | Maintainability | CFG-001–CFG-005 | Medium | P5-3 |
| **NFR-07** | Offline Readiness | AG-011, KW-006 | Low | P5-4 |

---

## 4. Test Cases

### 4.1 Keyword Filter — Stage 1 (RAG-502)

**Test file:** `tests/test_keyword_filter.py`

#### KW-001: Real-time exact phrase match

| Section | Value |
|:--------|:------|
| **ID** | KW-001 |
| **Title** | Real-time exact phrase triggers "realtime" signal |
| **Req.** | FR-01 |
| **Input** | `"what is the latest news on AI"` |
| **Expected** | `IntentResult(signal="realtime", matched_phrases=non_empty, score >= 1)` |
| **Module** | `src/intent/keyword_filter.py:KeywordFilter.scan()` |

#### KW-002: Real-time single word match

| Section | Value |
|:--------|:------|
| **ID** | KW-002 |
| **Title** | Real-time single word triggers "realtime" |
| **Req.** | FR-01 |
| **Input** | `"stock price of AAPL"` |
| **Expected** | `IntentResult(signal="realtime")` — matched "stock" and/or "price" |

#### KW-003: Parametric exact phrase (skip Stage 2)

| Section | Value |
|:--------|:------|
| **ID** | KW-003 |
| **Title** | Parametric phrase >= min_matches → "parametric" |
| **Req.** | FR-01 |
| **Input** | `"what is the capital of France"` |
| **Expected** | `IntentResult(signal="parametric", score >= min_matches)` |

#### KW-004: Parametric single word

| Section | Value |
|:--------|:------|
| **ID** | KW-004 |
| **Title** | Parametric single word triggers "parametric" |
| **Req.** | FR-01 |
| **Input** | `"define photosynthesis"` |
| **Expected** | `IntentResult(signal="parametric")` |

#### KW-005: Ambiguous — no keyword match

| Section | Value |
|:--------|:------|
| **ID** | KW-005 |
| **Title** | No keyword match returns "ambiguous" |
| **Req.** | FR-01 |
| **Input** | `"tell me about black holes"` |
| **Expected** | `IntentResult(signal="ambiguous", matched_phrases=(), score=0)` |

#### KW-006: Empty prompt

| Section | Value |
|:--------|:------|
| **ID** | KW-006 |
| **Title** | Empty/blank prompt yields "ambiguous" |
| **Req.** | FR-01, NFR-07 |
| **Input** | `""`, `"   "`, `"\t\n"` |
| **Expected** | `IntentResult(signal="ambiguous", score=0)` |

#### KW-007: Wildcard `*` in phrase

| Section | Value |
|:--------|:------|
| **ID** | KW-007 |
| **Title** | Wildcard `*` matches any single token |
| **Req.** | FR-01 (Architecture §9.3) |
| **Input** | `"what does quantum mean"` |
| **Expected** | `"what does * mean"` matches → `score >= 1` |

#### KW-008: Case insensitivity

| Section | Value |
|:--------|:------|
| **ID** | KW-008 |
| **Title** | All matching is case-insensitive |
| **Req.** | FR-01 |
| **Input** | `"WHAT IS THE CAPITAL"`, `"What Is The Capital"` |
| **Expected** | Same `IntentResult(signal="parametric")` as lowercase variant |

#### KW-009: Real-time priority over parametric

| Section | Value |
|:--------|:------|
| **ID** | KW-009 |
| **Title** | When both realtime and parametric match, realtime wins |
| **Req.** | FR-01, Architecture §9.3 scenario 1 |
| **Input** | `"what is the latest news on AI"` |
| **Expected** | `IntentResult(signal="realtime")` — realtime checked first |

#### KW-010: Regex pattern match

| Section | Value |
|:--------|:------|
| **ID** | KW-010 |
| **Title** | Regex patterns in config match correctly |
| **Req.** | FR-01 |
| **Input** | `"who wrote the theory of relativity"` |
| **Expected** | `IntentResult(signal="parametric")` — regex matches |

#### KW-011: Malformed regex

| Section | Value |
|:--------|:------|
| **ID** | KW-011 |
| **Title** | Invalid regex pattern caught not crashed |
| **Req.** | FR-01, NFR-02 |
| **Setup** | `KeywordFilterConfig(parametric_regex_patterns=["[invalid"])` |
| **Expected** | `re.error` during `KeywordFilter.__init__` |

#### KW-012: min_matches threshold

| Section | Value |
|:--------|:------|
| **ID** | KW-012 |
| **Title** | Below min_matches → not parametric |
| **Req.** | FR-01 |
| **Setup** | `min_matches=3`. Prompt: `"define meaning of life"` (2 matches) |
| **Expected** | `IntentResult(signal="ambiguous")` |

---

### 4.2 Intent Classifier — Stage 2 (RAG-502)

**Test file:** `tests/test_intent_classifier.py`

#### IC-001: Valid JSON parsed

| Section | Value |
|:--------|:------|
| **ID** | IC-001 |
| **Title** | Valid JSON → ClassifierResult |
| **Req.** | FR-01 |
| **Setup** | Mock `LLMClient.generate()` returns `{"needs_search": true, ...}` |
| **Expected** | `ClassifierResult(needs_search=True, refined_query="...")` |

#### IC-002: Malformed JSON fallback

| Section | Value |
|:--------|:------|
| **ID** | IC-002 |
| **Title** | Malformed JSON → needs_search=True |
| **Req.** | FR-01 |
| **Setup** | Mock returns `"not json"` |
| **Expected** | `ClassifierResult(needs_search=True, refined_query=<original>)` |

#### IC-003: LLM exception fallback

| Section | Value |
|:--------|:------|
| **ID** | IC-003 |
| **Title** | LLM exception → needs_search=True |
| **Req.** | FR-01, NFR-02 |
| **Setup** | Mock raises `LLMError` |
| **Expected** | `ClassifierResult(needs_search=True)` |

#### IC-004: Stage-1 hints forwarded

| Section | Value |
|:--------|:------|
| **ID** | IC-004 |
| **Title** | Stage-1 hint context included in LLM prompt |
| **Req.** | FR-01 |
| **Setup** | `IntentResult("realtime", ("latest news",), 1)` as hint |
| **Expected** | User prompt contains `"Keyword analysis: signal=realtime"` |

---

### 4.3 LLM Client (RAG-502)

**Test file:** `tests/test_llm_client.py`

#### LLM-001: Sync generation

| Section | Value |
|:--------|:------|
| **ID** | LLM-001 |
| **Title** | `generate(stream=False)` returns full text |
| **Req.** | FR-03, FR-04 |
| **Setup** | Mock httpx returns HTTP 200 with Ollama response |
| **Expected** | `GenerationResult.text == expected`; `.model == config.llm_model_name` |

#### LLM-002: Streaming invokes callback

| Section | Value |
|:--------|:------|
| **ID** | LLM-002 |
| **Title** | `generate(stream=True, on_token=fn)` calls fn per delta |
| **Req.** | NFR-01 |
| **Setup** | Mock httpx.stream() yields NDJSON deltas |
| **Expected** | Callback invoked per chunk; final `GenerationResult.text` has all deltas |

#### LLM-003: JSON mode

| Section | Value |
|:--------|:------|
| **ID** | LLM-003 |
| **Title** | `json_mode=True` adds format field to request |
| **Req.** | FR-01 |
| **Setup** | Capture payload via mocked httpx |
| **Expected** | Request body contains `"format": "json"` |

#### LLM-004: HTTP non-200

| Section | Value |
|:--------|:------|
| **ID** | LLM-004 |
| **Title** | HTTP error raises LLMError |
| **Req.** | NFR-02 |
| **Setup** | Mock returns HTTP 404 or 500 |
| **Expected** | `LLMError` raised |

#### LLM-005: Connection refused

| Section | Value |
|:--------|:------|
| **ID** | LLM-005 |
| **Title** | Connection error → LLMError |
| **Req.** | NFR-02 |
| **Setup** | Mock httpx raises `httpx.ConnectError` |
| **Expected** | `LLMError` raised |

---

### 4.4 Search & Cache — Unit Tests (RAG-503)

**Test files:** `tests/test_search.py`, `tests/test_cache.py`

#### SR-001: DuckDuckGo returns structured results

| Section | Value |
|:--------|:------|
| **ID** | SR-001 |
| **Title** | `search()` returns `list[SearchResult]` with title, snippet, url |
| **Req.** | FR-02, FR-06 |
| **Setup** | Mock `DDGS.text()` returns dicts |
| **Expected** | Each result has `title`, `snippet`, `url` strings; count ≤ top_k |

#### SR-002: DuckDuckGo exception → SearchError

| Section | Value |
|:--------|:------|
| **ID** | SR-002 |
| **Title** | API error raises SearchError |
| **Req.** | FR-02, NFR-02 |
| **Setup** | Mock `DDGS.text()` raises `DuckDuckGoSearchException` |
| **Expected** | `SearchError("DuckDuckGo search failed: ...")` raised |

#### SR-003: Zero results

| Section | Value |
|:--------|:------|
| **ID** | SR-003 |
| **Title** | No results → empty list (no exception) |
| **Req.** | FR-02, NFR-02 |
| **Setup** | Mock `DDGS.text()` returns `[]` |
| **Expected** | `search()` returns `[]` |

#### SR-004: Missing fields default to empty string

| Section | Value |
|:--------|:------|
| **ID** | SR-004 |
| **Title** | Missing title/snippet/url → `""` |
| **Req.** | FR-06 |
| **Setup** | Mock returns `[{"title": None}]` |
| **Expected** | `SearchResult(title="", snippet="", url="")` |

#### CA-001: Cache put/get round-trip

| Section | Value |
|:--------|:------|
| **ID** | CA-001 |
| **Title** | `put(k, v)` → `get(k)` returns v within TTL |
| **Req.** | NFR-01 |
| **Expected** | Same object returned |

#### CA-002: Expired entry returns None

| Section | Value |
|:--------|:------|
| **ID** | CA-002 |
| **Title** | Past TTL returns None (lazy eviction) |
| **Req.** | NFR-01 |
| **Setup** | `put("k", "v", ttl=0.001)` → sleep → `get("k")` |
| **Expected** | `None`; entry removed from store |

#### CA-003: Max_size eviction

| Section | Value |
|:--------|:------|
| **ID** | CA-003 |
| **Title** | Exceeding max_size evicts oldest |
| **Req.** | NFR-01 |
| **Setup** | `TTLCache(max_size=2)`. Put 3 entries. |
| **Expected** | Oldest evicted; newest 2 accessible |

#### CA-004: Empty key raises CacheError

| Section | Value |
|:--------|:------|
| **ID** | CA-004 |
| **Title** | `put("", value)` raises CacheError |
| **Req.** | — |
| **Expected** | `CacheError("Cache key must be a non-empty string")` |

#### CA-005: Concurrent access

| Section | Value |
|:--------|:------|
| **ID** | CA-005 |
| **Title** | Threaded get/put does not corrupt |
| **Req.** | — |
| **Setup** | 10 threads × 100 ops each |
| **Expected** | No exception; state consistent |

---

### 4.5 CLI — Usability (RAG-503)

**Test file:** `tests/test_cli.py`

#### CLI-001: Single-query mode

| Section | Value |
|:--------|:------|
| **ID** | CLI-001 |
| **Title** | CLI accepts query as positional argument |
| **Req.** | NFR-05 |
| **Input** | `python -m src "test query"` |
| **Expected** | `args.query == "test query"` |

#### CLI-002: Interactive mode

| Section | Value |
|:--------|:------|
| **ID** | CLI-002 |
| **Title** | CLI without query enters interactive REPL |
| **Req.** | NFR-05 |
| **Expected** | Prompt displayed; `/quit` exits |

#### CLI-003: Citation formatting

| Section | Value |
|:--------|:------|
| **ID** | CLI-003 |
| **Title** | `format_response` renders sources block |
| **Req.** | FR-05 |
| **Input** | `format_response("a", [("T","https://x.com")], True)` |
| **Expected** | Output contains `-- Sources --` and URL |

#### CLI-004: Help output

| Section | Value |
|:--------|:------|
| **ID** | CLI-004 |
| **Title** | `--help` displays usage with all arguments |
| **Req.** | NFR-05 |
| **Input** | `parse_args(["--help"])` or `python -m src --help` |
| **Expected** | Output contains `usage:`, `--model`, `--stream`, `--config`, `--verbose`, and epilog |

#### CLI-005: Model override flag

| Section | Value |
|:--------|:------|
| **ID** | CLI-005 |
| **Title** | `--model` flag overrides default model name |
| **Req.** | NFR-05, NFR-06 |
| **Input** | `parse_args(["-m", "llama3.2", "query"])` |
| **Expected** | `args.model == "llama3.2"`; passed to `_build_settings` as `llm_model_name: "llama3.2"` |

#### CLI-006: Error output format

| Section | Value |
|:--------|:------|
| **ID** | CLI-006 |
| **Title** | Errors shown as user-friendly messages, not tracebacks |
| **Req.** | NFR-05 |
| **Setup** | Run pipeline with Ollama unreachable (mock connection error) |
| **Expected** | `stderr` contains no Python traceback; user-facing message explains the issue |

---

### 4.6 Agent Pipeline — Integration (RAG-504)

**Test file:** `tests/test_agent.py`

#### AG-001: Parametric keyword path

| Section | Value |
|:--------|:------|
| **ID** | AG-001 |
| **Title** | Parametric → skip search → answer |
| **Req.** | FR-01, FR-03, FR-04, NFR-07 |
| **Expected** | `needs_search == False`; `search_results == []`; answer populated |

#### AG-002: Real-time cache miss

| Section | Value |
|:--------|:------|
| **ID** | AG-002 |
| **Title** | Realtime → search → context → answer |
| **Req.** | FR-01, FR-02, FR-03, FR-04 |
| **Expected** | `needs_search == True`; results; context formatted |

#### AG-002a: Autonomy — no user prompt during pipeline

| Section | Value |
|:--------|:------|
| **ID** | AG-002a |
| **Title** | Pipeline runs without any user input prompt |
| **Req.** | FR-02 |
| **Setup** | Patch builtins `input()` to record calls; run full pipeline with realtime query |
| **Expected** | `input()` was never called during pipeline execution |

#### AG-003: Real-time cache hit

| Section | Value |
|:--------|:------|
| **ID** | AG-003 |
| **Title** | Cache hit skips live search |
| **Req.** | FR-02, NFR-01 |
| **Setup** | Pre-populate cache; repeat query |
| **Expected** | Results from cache; no live search |

#### AG-004: Context block formatting

| Section | Value |
|:--------|:------|
| **ID** | AG-004 |
| **Title** | build_context formats with Source labels |
| **Req.** | FR-03, FR-06 |
| **Expected** | Context has "Source 1", "Source 2", etc. |

#### AG-005: Zero results → fallback

| Section | Value |
|:--------|:------|
| **ID** | AG-005 |
| **Title** | No results → fallback disclaimer |
| **Req.** | FR-03, NFR-02 |
| **Expected** | Context contains "No search results retrieved" |

#### AG-006: Grounded prompt used

| Section | Value |
|:--------|:------|
| **ID** | AG-006 |
| **Title** | Results exist → grounded template |
| **Req.** | FR-04 |
| **Expected** | LLM receives context_block AND user_prompt |

#### AG-006a: Answer content references search context

| Section | Value |
|:--------|:------|
| **ID** | AG-006a |
| **Title** | Generated answer contains citations referencing search results |
| **Req.** | FR-04, FR-05 |
| **Setup** | Mock search returns 2 results; mock LLM returns `"According to [source 1] the answer is 42. [source 2]"` |
| **Expected** | `citations` list contains exactly 2 entries; `answer` contains `[source 1]` and `[source 2]` |

#### AG-007: Citation extraction

| Section | Value |
|:--------|:------|
| **ID** | AG-007 |
| **Title** | `[source N]` markers → title+url list |
| **Req.** | FR-05 |
| **Expected** | `citations == [(result.title, result.url)]` |

#### AG-008: Search failure → fallback

| Section | Value |
|:--------|:------|
| **ID** | AG-008 |
| **Title** | Search error → graceful fallback |
| **Req.** | NFR-02 |
| **Setup** | Mock search raises `SearchError` |
| **Expected** | `search_error` set; answer populated; no crash |

#### AG-008b: Cache error → proceeds to live search

| Section | Value |
|:--------|:------|
| **ID** | AG-008b |
| **Title** | Cache error does not block the pipeline; proceeds to live search |
| **Req.** | NFR-02 (LLD §5.2) |
| **Setup** | Mock `TTLCache.get()` raises `CacheError`; search provider returns results |
| **Expected** | `search_results` contains live results; pipeline proceeds to answer generation |

#### AG-008c: DuckDuckGo rate-limited → fallback

| Section | Value |
|:--------|:------|
| **ID** | AG-008c |
| **Title** | HTTP 429 (rate-limited) → graceful fallback |
| **Req.** | NFR-02 |
| **Setup** | Mock `DDGS.text()` raises `DuckDuckGoSearchException` (simulating HTTP 429) |
| **Expected** | `SearchError` raised; `search_error` contains explanatory message; answer populated from parametric knowledge |

#### AG-009: No citations → empty

| Section | Value |
|:--------|:------|
| **ID** | AG-009 |
| **Title** | No `[source N]` markers → `citations == []` |
| **Req.** | FR-05 |
| **Expected** | `citations == []` |

#### AG-010: LLM failure

| Section | Value |
|:--------|:------|
| **ID** | AG-010 |
| **Title** | LLM error → graceful error message |
| **Req.** | NFR-02 |
| **Setup** | Mock LLM raises `LLMError` |
| **Expected** | Answer contains "I'm sorry, I encountered an error" |

#### AG-011: Offline parametric

| Section | Value |
|:--------|:------|
| **ID** | AG-011 |
| **Title** | Parametric answer without internet/search |
| **Req.** | NFR-07 |
| **Setup** | No search provider configured |
| **Expected** | `needs_search == False`; answer from LLM |

---

### 4.7 Latency / Performance (RAG-505)

**Test file:** `tests/test_performance.py`

#### PERF-001: Keyword filter < 1 ms

| Section | Value |
|:--------|:------|
| **ID** | PERF-001 |
| **Title** | `KeywordFilter.scan()` averages < 1 ms |
| **Req.** | NFR-01 |
| **Input** | 100 mixed prompts |
| **Expected** | Average ≤ 0.001 s |

#### PERF-002: Cache get < 10 ms

| Section | Value |
|:--------|:------|
| **ID** | PERF-002 |
| **Title** | Cache hit in < 10 ms |
| **Req.** | NFR-01 |
| **Setup** | 1 000 pre-populated entries |
| **Expected** | Average `get()` ≤ 0.01 s |

#### PERF-003: End-to-end ≤ 15 s

| Section | Value |
|:--------|:------|
| **ID** | PERF-003 |
| **Title** | Real-time cache-miss within budget |
| **Req.** | NFR-01 (OBJ-4) |
| **Setup** | Reference hardware; real Ollama + DDG |
| **Input** | `"latest news on AI 2026"` |
| **Expected** | Average wall-clock ≤ 15.0 s (5 runs) |

#### PERF-004: Budget enforcement

| Section | Value |
|:--------|:------|
| **ID** | PERF-004 |
| **Title** | execute_search stops when budget exceeded |
| **Req.** | NFR-01 |
| **Setup** | `latency_budget_ms = 1`; inject 1 s delay |
| **Expected** | `search_error == "Latency budget exceeded."`; `search_results == []` |

#### PERF-005: Parametric path latency

| Section | Value |
|:--------|:------|
| **ID** | PERF-005 |
| **Title** | Parametric keyword path completes < 10.1 s |
| **Req.** | NFR-01 (Architecture §5) |
| **Setup** | Reference hardware; keyword filter loaded; mock search provider |
| **Input** | `"what is the capital of France"` (triggers parametric skip) |
| **Expected** | Average wall-clock ≤ 10.1 s (5 runs); no search executed |

#### PERF-006: Streaming time-to-first-token

| Section | Value |
|:--------|:------|
| **ID** | PERF-006 |
| **Title** | LLMClient.stream() delivers first token < 1 s |
| **Req.** | NFR-01 (Architecture §5) |
| **Setup** | Mock httpx.stream(); measure elapsed to first on_token() call |
| **Expected** | Average time-to-first-token ≤ 1.0 s (10 runs) |
---

### 4.8 Security & Privacy (RAG-506)

**Test file:** `tests/test_acceptance.py`

#### SEC-001: No PII in logs

| Section | Value |
|:--------|:------|
| **ID** | SEC-001 |
| **Title** | Audit logger does not log user query |
| **Req.** | NFR-03, OBJ-3 |
| **Setup** | Run pipeline with known query `"test_query_123"`; capture all log records via `caplog` fixture at `INFO` level |
| **Expected** | No log record message contains substring `"test_query_123"`; no log record argument tuple contains it either |

#### SEC-001a: Exception messages contain no PII

| Section | Value |
|:--------|:------|
| **ID** | SEC-001a |
| **Title** | Exception/error messages do not leak user query text |
| **Req.** | NFR-03, OBJ-3 |
| **Setup** | Run pipeline with query `"my secret query"`; capture all `SearchError`, `LLMError`, `ConfigError` messages |
| **Expected** | No exception string or logged error contains `"my secret query"`

#### SEC-002: Only localhost + DuckDuckGo outbound

| Section | Value |
|:--------|:------|
| **ID** | SEC-002 |
| **Title** | HTTP goes only to localhost and DuckDuckGo |
| **Req.** | NFR-03, OBJ-3 |
| **Expected** | URLs match only `localhost:11434` and `duckduckgo.com` |

#### SEC-003: Zero paid-API dependencies

| Section | Value |
|:--------|:------|
| **ID** | SEC-003 |
| **Title** | No paid API dependencies in BOM |
| **Req.** | NFR-04, OBJ-2, C-1, C-2 |
| **Setup** | Audit `requirements.txt` and `pyproject.toml` dependencies |
| **Expected** | No dependency on `openai`, `anthropic`, `google-cloud`, `boto3`, `cohere`, `ai21`, or any paid API SDK |

#### SEC-003a: No paid API keys in environment

| Section | Value |
|:--------|:------|
| **ID** | SEC-003a |
| **Title** | No paid API key environment variables present |
| **Req.** | NFR-04, OBJ-2, C-1, C-2 |
| **Setup** | Scan `os.environ` for well-known paid API key patterns |
| **Expected** | No env var matches `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `AZURE_OPENAI_KEY`, `GOOGLE_API_KEY`, `COHERE_API_KEY`, `AI21_API_KEY`, `REPLICATE_API_TOKEN` |

#### SEC-003b: Runtime import assertion

| Section | Value |
|:--------|:------|
| **ID** | SEC-003b |
| **Title** | Paid API SDKs cannot be imported at runtime |
| **Req.** | NFR-04, OBJ-2, C-1, C-2 |
| **Setup** | Within the venv, attempt `__import__` on paid API package names |
| **Expected** | `__import__('openai')` raises `ModuleNotFoundError` (or similar for each paid SDK)

---

### 4.9 Configuration & Maintainability (RAG-506)

**Test file:** `tests/test_config.py`

#### CFG-001: Settings load from YAML + env

| Section | Value |
|:--------|:------|
| **ID** | CFG-001 |
| **Title** | `load_settings()` merges YAML + env + defaults |
| **Req.** | NFR-06 |
| **Input** | YAML: `llm_model_name: llama3.2`; env: `RAG_LLM_TEMPERATURE=0.5` |
| **Expected** | `Settings.llm_model_name == "llama3.2"`; `.llm_temperature == 0.5` |

#### CFG-002: Search provider swappable

| Section | Value |
|:--------|:------|
| **ID** | CFG-002 |
| **Title** | Any class with `search()` works via protocol |
| **Req.** | NFR-06 |
| **Input** | `class MySearch: def search(self, q, k=5): return []` |
| **Expected** | Agent runs without error; no DDG-specific code |

#### CFG-003: LLM model swappable via settings

| Section | Value |
|:--------|:------|
| **ID** | CFG-003 |
| **Title** | Changing `llm_model_name` routes to a different Ollama model |
| **Req.** | NFR-06 |
| **Input** | `Settings(llm_model_name="llama3.2")`; verify `LLMClient._model == "llama3.2"` |
| **Expected** | Request payload sent to Ollama contains `"model": "llama3.2"` |

#### CFG-004: Malformed YAML → ConfigError

| Section | Value |
|:--------|:------|
| **ID** | CFG-004 |
| **Title** | Corrupt keyword_filters.yaml raises ConfigError, not crash |
| **Req.** | NFR-06 |
| **Setup** | Write temporary invalid YAML (`{unclosed_brace: [`); call `load_keyword_config(path)` |
| **Expected** | `ConfigError` raised with descriptive message; process does not crash |

#### CFG-005: Invalid env var values handled gracefully

| Section | Value |
|:--------|:------|
| **ID** | CFG-005 |
| **Title** | Invalid type in env var (e.g., `RAG_LLM_TEMPERATURE=not-a-number`) falls back to default |
| **Req.** | NFR-06 |
| **Setup** | Set env `RAG_LLM_TEMPERATURE=not-a-number`; call `load_settings()` |
| **Expected** | `Settings.llm_temperature` uses default value `0.0` (no crash) |

---

## 5. Architecture §9.3 Edge-Case Coverage

| # | Scenario | Test Case(s) | Status |
|:-:|:---------|:-------------|:-------|
| 1 | `"What is the latest news on AI?"` — realtime priority | KW-009 | ✅ |
| 2 | `"Define photosynthesis"` — regex → parametric | KW-004 | ✅ |
| 3 | `"What does effervescent mean?"` — wildcard+regex | KW-007 | ✅ |
| 4 | `"How do I change a tire?"` — "how to" → parametric | KW-003 | ✅ |
| 5 | `"How does stock market work?"` — general knowledge | KW-003 | ✅ |
| 6 | `"Stock price of AAPL?"` — realtime keywords | KW-002 | ✅ |
| 7 | `"Tell me about black holes"` — ambiguous → Stage 2 | KW-005 | ✅ |
| 8 | `"What's the weather?"` — realtime regex | KW-010 | ✅ |

---

## 6. Acceptance Criteria

| Req. | Validation Gate | Test ID | Pass/Fail |
|:-----|:----------------|:--------|:----------|
| FR-01 / OBJ-1 | Intent detection ≥ 90% | KW-001–KW-012, IC-001–IC-004 | All pass |
| FR-02 | Search autonomous | SR-001–SR-003, AG-002, AG-002a | All pass |
| FR-03 | Context injection | AG-004, AG-005 | All pass |
| FR-04 | Grounded answer | AG-006, AG-006a | All pass |
| FR-05 | Citations present | AG-007, AG-009, AG-006a, CLI-003 | All pass |
| FR-06 | Structured results | SR-001, SR-004 | All pass |
| NFR-01 / OBJ-4 | Latency ≤ 15 s | PERF-001–PERF-006 | All pass |
| NFR-02 | Graceful fallback | AG-008, AG-008b, AG-008c, AG-010, SR-002 | All pass |
| NFR-03 / OBJ-3 | No PII outbound | SEC-001, SEC-001a, SEC-002 | All pass |
| NFR-04 / OBJ-2 | Zero API cost | SEC-003, SEC-003a, SEC-003b | All pass |
| NFR-05 | Minimal config | CLI-001–CLI-006 | All pass |
| NFR-06 | Swappable | CFG-001–CFG-005 | All pass |
| NFR-07 | Offline parametric | AG-011, KW-006 | All pass |

---

## 7. Test Execution Plan

### 7.1 Execution Order

| Phase | Tests | Effort (SP) |
|:------|:------|:------------|
| P5-2 | KW-001–KW-012, IC-001–IC-004, LLM-001–LLM-005 | 5 |
| P5-3 | SR-001–SR-004, CA-001–CA-005, CLI-001–CLI-006, CFG-001–CFG-005 | 5 |
| P5-4 | AG-001–AG-011, AG-002a, AG-006a, AG-008b, AG-008c | 8 |
| P5-5 | PERF-001–PERF-006 | 5 |
| P5-6 | SEC-001, SEC-001a, SEC-002, SEC-003, SEC-003a, SEC-003b, full regression | 8 |

### 7.2 Mocking Strategy

| Service | Mock | Technique |
|:--------|:-----|:----------|
| **Ollama** | `httpx.Client` | Monkeypatch `.post()` and `.stream()` |
| **DuckDuckGo** | `SearchProvider` | Mock class in conftest.py |
| **Time** | `time.monotonic()` | `monkeypatch.setattr('time.monotonic', ...)` |
| **Cache** | `TTLCache` | Fixture with short TTL |

### 7.3 Test Runner

```bash
# All unit tests
pytest tests/ -v --cov=src/ --cov-report=term-missing

# Keyword filter only
pytest tests/test_keyword_filter.py -v

# Integration (skip if Ollama missing)
pytest tests/test_agent.py -v -m "not needs_ollama"

# Performance
pytest tests/ -v -m perf

# Acceptance
pytest tests/ -v -m acceptance
```

---

## 8. Risk-Based Prioritisation

| Risk | Tests | Priority |
|:-----|:------|:---------|
| FR-01 accuracy (OBJ-1) | KW-001–KW-012, IC-001–IC-004 | **Critical** |
| NFR-02 crash on failure | AG-008, AG-008b, AG-008c, SR-002 | **Critical** |
| NFR-01 latency > 15 s | PERF-001–PERF-006 | **High** |
| NFR-03 privacy leak | SEC-001, SEC-001a, SEC-002 | **High** |
| FR-05 citations missing | AG-007, AG-009, AG-006a, CLI-003 | **High** |
| NFR-06 swappability | CFG-001–CFG-005 | Medium |
| NFR-07 offline | AG-011, KW-006 | Medium |
| CLI edge cases | CLI-001–CLI-006 | Low |
| Cache concurrent | CA-005 | Low |

---

## 9. Defect Workflow

1. QA runs test suite → test failure
2. QA files JIRA bug with: test ID, assertion, environment, logs, expected vs actual
3. SE / AI FDE fixes → QA retests
4. Regression pass required before M6 sign-off

---

## 10. Target File Structure

```
tests/
├── __init__.py
├── conftest.py              # Shared fixtures
├── test_keyword_filter.py   # KW-001–KW-012   (RAG-502)
├── test_intent_classifier.py # IC-001–IC-004   (RAG-502)
├── test_llm_client.py       # LLM-001–LLM-005  (RAG-502)
├── test_search.py           # SR-001–SR-004   (RAG-503)
├── test_cache.py            # CA-001–CA-005   (RAG-503)
├── test_cli.py              # CLI-001–CLI-006  (RAG-503)
├── test_config.py           # CFG-001–CFG-005  (RAG-503)
├── test_agent.py            # AG-001–AG-011, AG-002a, AG-006a, AG-008b, AG-008c (RAG-504)
├── test_performance.py      # PERF-001–PERF-006 (RAG-505)
└── test_acceptance.py       # SEC-001, SEC-001a, SEC-002, SEC-003, SEC-003a, SEC-003b (RAG-506)
```
