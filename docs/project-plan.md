# Project Plan: Local Web Search RAG Agent

## Version History

| Version | Date | Author | Description |
| :--- | :--- | :--- | :--- |
| 1.0 | 2026-11-01 | Project Manager | Initial project plan — WBS, role assignments, JIRA backlog, schedule |
| 2.0 | 2026-11-08 | Project Manager | Added Phase 2 latency & response-time optimisation workstream (FR-08–FR-10, NFR-08–NFR-12, OBJ-5) |

---

## 1. Project Overview

**Project:** Local Web Search RAG Agent

**Objective:** Build a lightweight, fully local, autonomous agent that augments a locally running LLM (Ollama / `gemma4:e4b`) with real-time, keyless web search (DuckDuckGo) using Retrieval-Augmented Generation (RAG) — with zero API cost, privacy preserved, and end-to-end latency ≤ 15 seconds.

**Inputs:** `docs/business-requirements.md`, `docs/problem-statement.md`, `docs/architecture.md`, `docs/high-level-design.md`.

**Current Status:** Design/architecture phase complete. Code has not yet been implemented (this plan proposes the build phase).

**Key Business Objectives being tracked:**
- **OBJ-1** — Accurate real-time answers with ≥ 90% correct intent detection + retrieval relevance.
- **OBJ-2** — Zero API cost (keyless tools + local inference only).
- **OBJ-3** — Privacy: no query/conv data leaves the machine (except standard HTTP search requests).
- **OBJ-4** — End-to-end response time ≤ 15 s on standard consumer hardware.
- **OBJ-5** — Minimise perceived latency: time-to-first-token ≤ 3 s; semantic cache hit ratio ≥ 30% for repeated queries.

---

## 2. Team & Role Responsibilities

| Role | Core Focus | Accountability |
| :--- | :--- | :--- |
| **Project Manager (PM)** | Planning, scheduling, dependency tracking, stakeholder reporting, risk mitigation | Deliver on time, scope, budget (zero-cost). |
| **Software Engineer (SE)** | Core Python engineering: search provider integration, caching, configuration, CLI/UI, error handling, project scaffolding, packaging | Deliverable code: `src/search`, `src/cache`, `src/ui`, `config/`, `requirements.txt`, `setup/pyproject.toml`. |
| **AI Front-End / AI Pipeline Developer (AI FDE)** | Agentic AI orchestration: LangGraph graph & state, two-stage intent detection (keyword filter + LLM classifier), Ollama client, RAG context injection, grounded answer synthesis + citations | Deliverable code: `src/agent`, `src/intent`, `src/llm`, prompt templates. |
| **QA Engineer (QA)** | Test planning, unit/integration/acceptance testing, latency (NFR-01) & performance validation, edge-case coverage, defect reporting, release verification | Test suites in `tests/`, test report, acceptance-criteria sign-off. |

---

## 3. Work Breakdown Structure (WBS)

### Phase 0 — Kick-off & Infrastructure (PM)
| Task | Description | Owner |
| :--- | :--- | :--- |
| P0-1 | Confirm environment matrix (Python 3.10+, Ollama, DuckDuckGo availability, hardware profiles) | PM |

### Phase 1 — Project Scaffolding & Foundations
| Task | Description | Owner |
| :--- | :--- | :--- |
| P1-1 | Repository structure, `.gitignore`, `pyproject.toml` / `setup.py` | SE |
| P1-2 | `requirements.txt` with pinned deps | SE |
| P1-3 | CI configuration (lint, unit tests) | SE |
| P1-4 | Central config module `src/config.py` + `config/keyword_filters.yaml` loader | SE |

### Phase 2 — AI Pipeline Core (agentic RAG loop)
| Task | Description | Owner |
| :--- | :--- | :--- |
| P2-1 | Typed agent state dataclass `src/agent/state.py` | AI FDE |
| P2-2 | LangGraph graph definition & conditional edges `src/agent/graph.py` | AI FDE |
| P2-3 | Graph node functions (intent, search, context, answer) `src/agent/nodes.py` | AI FDE |
| P2-4 | Keyword/regex pre-filter (Stage 1 intent) `src/intent/keyword_filter.py` | AI FDE |
| P2-5 | LLM-based intent classifier (Stage 2) `src/intent/llm_classifier.py` | AI FDE |
| P2-6 | Ollama client abstraction with streaming `src/llm/client.py` | AI FDE |
| P2-7 | RAG context builder — structured prompt injection | AI FDE |
| P2-8 | Grounded answer synthesis + source citations | AI FDE |
| P2-9 | Prompt templates & grounding engineering | AI FDE |
| P2-10 | Semantic query cache `src/cache/semantic_cache.py` — embedding-based lookup keyed by semantic similarity (FR-08, OBJ-5) | AI FDE |
| P2-11 | Parallel search & inference — overlap Stage-2 LLM classification with web-search I/O (FR-09) | AI FDE |
| P2-12 | Per‑step latency instrumentation module `src/instrumentation/timer.py` — wall‑clock tracking per pipeline stage (FR-10, NFR-12) | AI FDE |
| P2-13 | Configurable response‑length limit & streaming TTFT optimisation (NFR-09, NFR-10) | AI FDE |

### Phase 3 — Tools, Utilities & Interface
| Task | Description | Owner |
| :--- | :--- | :--- |
| P3-1 | Abstract search provider protocol `src/search/base.py` (swappable, NFR-06) | SE |
| P3-2 | DuckDuckGo search provider `src/search/duckduckgo.py` (FR-02, FR-06) | SE |
| P3-3 | TTL-based in-memory cache `src/cache/ttl_cache.py` | SE |
| P3-4 | Error handler / graceful degradation (NFR-02) | SE |
| P3-5 | CLI entry point `src/ui/cli.py` (argparse, NFR-05) | SE |
| P3-6 | Local audit logger (NFR-03 — no PII outbound) | SE |
| P3-7 | Async orchestration wiring (`asyncio`/`httpx`) for concurrency | SE + AI FDE |
| P3-8 | Model quantisation config & documentation support (NFR-11) | AI FDE |
---

## 4. JIRA Backlog & Assignments

JIRA Project Key: **RAG**

> **Epics:**
> - RAG-001 — *Build Local Web Search RAG Agent*
> - RAG-002 — *Two-Stage Intent Detection Pipeline*
> - RAG-003 — *Agentic RAG Orchestration (LangGraph)*
> - RAG-004 — *Search / Cache / Error-Handling Utilities*
> - RAG-005 — *CLI & Documentation*
> - RAG-006 — *QA, Testing & Acceptance*

| JIRA ID | Summary | Req. Trace | Phase | Assignee | Prio. | Effort |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: |
| RAG-101 | Repo scaffolding, .gitignore, pyproject/setup | — | P1 | SE | High | 3 |
| RAG-102 | Pinned requirements.txt | NFR-04 | P1 | SE | High | 2 |
| RAG-103 | CI config (lint + unit tests) | NFR-06 | P1 | SE | Med | 3 |
| RAG-104 | Central config module + YAML loader | NFR-06 | P1 | SE | High | 5 |
| RAG-201 | Typed agent state dataclass | FR-03 | P2 | AI FDE | High | 3 |
| RAG-202 | LangGraph graph + conditional edges | FR-01 | P2 | AI FDE | High | 8 |
| RAG-203 | Graph node functions (intent→search→context→answer) | FR-01-04 | P2 | AI FDE | High | 8 |
| RAG-204 | Keyword/regex pre-filter (Stage 1) | FR-01 | P2 | AI FDE | High | 8 |
| RAG-205 | LLM intent classifier (Stage 2) | FR-01 | P2 | AI FDE | High | 5 |
| RAG-206 | Ollama client with streaming | FR-03, NFR-01 | P2 | AI FDE | High | 5 |
| RAG-207 | RAG context injection (structured prompt) | FR-03, FR-06 | P2 | AI FDE | High | 5 |
| RAG-208 | Grounded answer synthesis + citations | FR-04, FR-05 | P2 | AI FDE | High | 5 |
| RAG-209 | Prompt templates & grounding engineering | FR-04 | P2 | AI FDE | High | 3 |
| RAG-210 | Semantic query cache (embedding-based, FR-08, OBJ-5) | FR-08 | P2 | AI FDE | High | 8 |
| RAG-211 | Parallel search & inference — overlap I/O with Stage-2 (FR-09) | FR-09 | P2 | AI FDE | High | 5 |
| RAG-212 | Per‑step latency instrumentation module (FR-10, NFR-12) | FR-10, NFR-12 | P2 | AI FDE | Med | 5 |
| RAG-213 | Configurable response length & streaming TTFT optimisation (NFR-09, NFR-10) | NFR-09, NFR-10 | P2 | AI FDE | Med | 3 |
| RAG-301 | Abstract search provider protocol | NFR-06 | P3 | SE | High | 3 |
| RAG-302 | DuckDuckGo provider (structured results) | FR-02, FR-06 | P3 | SE | High | 5 |
| RAG-303 | TTL in-memory cache | NFR-01 | P3 | SE | Med | 3 |
| RAG-304 | Error handler / graceful degradation | NFR-02 | P3 | SE | High | 5 |
| RAG-305 | CLI entry point (argparse) | NFR-05 | P3 | SE | Med | 5 |
| RAG-306 | Local audit logger (no PII outbound) | NFR-03 | P3 | SE | Med | 3 |
| RAG-307 | Async concurrency wiring | NFR-01 | P3 | SE+FDE | Med | 5 |
| RAG-308 | Model quantisation support & configuration (NFR-11) | NFR-11 | P3 | AI FDE | Med | 3 |
| RAG-401 | README — setup/install/usage | NFR-05 | P4 | SE | High | 5 |
| RAG-402 | Model & search-provider swap guide | NFR-06 | P4 | AI FDE | Med | 3 |
| RAG-403 | keyword_filters.yaml docs | NFR-06 | P4 | AI FDE | Med | 3 |
| RAG-501 | Test plan + traceability matrix | All | P5 | QA | High | 8 |
| RAG-502 | Intent-detection tests (incl. edge cases §9.3) | FR-01 | P5 | QA | High | 5 |
| RAG-503 | Search + cache unit tests | FR-02/06 | P5 | QA | Med | 5 |
| RAG-504 | Full agent-loop integration tests | FR-03-05 | P5 | QA | High | 8 |
| RAG-505 | Latency validation vs ≤ 15 s (NFR-01, OBJ-4) | NFR-01 | P5 | QA | High | 5 |
| RAG-506 | Acceptance: relevance, zero-cost, privacy | OBJ-1/2/3 | P5 | QA | High | 8 |
| RAG-507 | Release readiness & regression sign-off | — | P5 | QA | Med | 3 |
| RAG-508 | Semantic cache hit-ratio & TTFT validation (OBJ-5) | OBJ-5 | P5 | QA | High | 5 |
| RAG-509 | Latency budget instrumentation test (FR-10, NFR-12) | FR-10 | P5 | QA | Med | 5 |
| RAG-510 | Parallel execution correctness & overlap test (FR-09) | FR-09 | P5 | QA | Med | 3 |
---

## 5. Dependencies & Sequencing

- **Phase 1** must complete before Phases 2 & 3 (scaffolding enables code).
- **SE** (Phase 3) and **AI FDE** (Phase 2) work in parallel after Phase 1.
- **P2-10** (semantic cache) depends on P3-3 (TTL cache) being available as the underlying storage layer.
- **P2-11** (parallel execution) depends on P2-5 (LLM classifier) and P3-2 (DuckDuckGo provider) being functional.
- **P2-12** (latency instrumentation) is a cross-cutting utility consumed by all graph nodes in P2-2/P2-3.
- **QA** begins test planning at M0 (test-first approach), writes tests in Phase 5.
- **RAG-307** (async wiring) is the last shared dependency before integration build.
- **RAG-504/506** (integration + acceptance tests) are on the critical path to release.

---

## 6. Milestones & Schedule

| Milestone | Exit Criteria | Target |
| :--- | :--- | :---: |
| **M0 — Kick-off** | Environment matrix; JIRA board ready | Day 1 |
| **M1 — Foundations** | Repo, deps, config loader, CI green | Week 1 |
| **M2 — AI Pipeline + Latency Optimisation** | Two-stage intent + LangGraph loop runnable; semantic cache, parallel execution, latency instrumentation wired; streaming TTFT ≤ 3 s on reference hardware | Week 4 |
| **M3 — Tools, Interface & Quantisation** | DuckDuckGo, cache, error handling, CLI end-to-end; model quantisation guide published | Week 5 |
| **M4 — Docs** | README + swappability guides published | Week 6 |
| **M5 — QA Complete** | All tests pass; latency ≤ 15 s; cache hit ratio ≥ 30%; acceptance criteria met | Week 8 |
| **M6 — Release** | Regression pass; release artifact; stakeholder sign-off | Week 9 |

---

## 7. Acceptance Criteria (traceable to requirements)

| Req. | Validation Gate | Owner |
| :--- | :--- | :--- |
| FR-01 / OBJ-1 | Intent detection accuracy ≥ 90% on curated question set | QA |
| FR-02 | Search triggered autonomously without user action | QA |
| FR-03 | Retrieved context injected into prompt before generation | QA |
| FR-04 | Answer grounded in retrieved context (not purely parametric) | QA / AI FDE |
| FR-05 | Citations (title + URL) present alongside answer | QA |
| FR-06 | Results structured as {title, snippet, URL} | QA |
| FR-07 / NFR-09 / OBJ-5 | Tokens streamed progressively; time-to-first-token ≤ 3 s on reference hardware | QA |
| FR-08 / OBJ-5 | Semantic cache returns cached results for near-identical queries; hit ratio ≥ 30% | QA / AI FDE |
| FR-09 | Web search I/O overlaps with Stage-2 LLM classification (verified via timing logs) | QA / AI FDE |
| FR-10 / NFR-12 | Per-step wall-clock durations emitted and summable to total latency | QA / AI FDE |
| NFR-01 / OBJ-4 | End-to-end latency ≤ 15 s on reference hardware | QA |
| NFR-02 | Search failure → graceful fallback, no crash | QA |
| NFR-03 / OBJ-3 | No PII/query to third-party AI; only HTTP to search engine | QA / SE |
| NFR-04 / OBJ-2 | Zero paid API keys / zero cloud LLM calls | QA |
| NFR-05 | User can query with minimal config (CLI) | QA |
| NFR-06 | Model/search/orchestration swappable without core rewrite | QA / AI FDE |
| NFR-07 | Offline parametric-only answering works without internet | QA |
| NFR-08 | Stage-1 keyword filter completes in < 1 ms (pure regex + dict lookup) | QA |
| NFR-10 | Configurable max-token cap is enforced and prevents over-long generation | QA |
| NFR-11 | Quantised model variant runs with documented speed/accuracy trade-off | QA / AI FDE |

---

## 8. QA Strategy Summary

1. **Unit tests** — isolate each module; mock network + Ollama offline.
2. **Edge-case tests** — cover §9.3 of architecture (mixed phrases, regex, ambiguity).
3. **Integration tests** — full loop with real DuckDuckGo + local Ollama.
4. **Non-functional tests** — latency per scenario; assert per-node budgets.
5. **Phase 2 latency tests** — TTFT measurement, semantic cache hit-ratio validation, parallel overlap verification, instrumentation correctness.
6. **Privacy / zero-cost audit** — code review + traffic inspection; assert no API keys.
7. **Defect workflow** — QA files defects in JIRA; SE/AI FDE fix; QA retests.

---

## 9. Assumptions & Risks

### Assumptions
- Local hardware meets minimum spec (≥ 8 GB RAM; GPU recommended) — A-1/A-2.
- DuckDuckGo remains keyless without heavy rate limits — A-4.
- Ollama model supports tool-calling / JSON mode — A-5.
- Sentence-transformers embedding model (or equivalent) is available for semantic cache — memory overhead acceptable on target hardware.
- Quantised model variants (Q4_K_M, Q5_K_M) are available for the chosen LLM on Ollama.

### Risks & Mitigations
| Risk | Likelihood | Impact | Mitigation | Owner |
| :--- | :---: | :---: | :--- | :--- |
| DuckDuckGo rate-limited/blocked | Med | High | Abstract provider; fallback + cache; SearXNG swap docs | SE |
| Latency > 15 s on mid-tier hw | Med | High | Streaming; pre-filter reduces LLM calls; cache; early load-test | FDE + QA |
| Keyword filter false +/- degrade OBJ-1 | Med | High | Edge-case suite; tunable `min_matches`; regex overrides | QA + FDE |
| Ollama tool output inconsistencies | Med | Med | Robust parsing + fallback; validate at M2 | FDE + QA |
| Scope creep (multi-modal, chat history) | Low | Med | Gate via acceptance; PM controls scope | PM |
| Semantic cache false positives return stale answers | Low | High | Embedding similarity threshold (≥ 0.92); TTL expiry on cached entries; test with adversarial paraphrases | FDE + QA |
| Latency instrumentation overhead skews budget | Low | Low | Use lightweight `time.monotonic()`; measure overhead in unit tests; exclude from budget if < 5 ms | FDE + QA |
| Parallel execution race condition between search & classification | Low | High | Atomic state updates via AgentState; integration test with artificial delays | FDE + QA |

---

## 10. Definition of Done (per task)

- Code reviewed and merged.
- Unit tests written & passing for the module.
- No PII outbound / no paid-API usage introduced.
- Config changes documented (NFR-06).
- JIRA ticket updated with status, PR/test links, QA sign-off where required.

**Effort total:** ~165 story points.

### Phase 4 — Documentation & Packaging
| Task | Description | Owner |
| :--- | :--- | :--- |
| P4-1 | `README.md` — setup, install, usage (NFR-05, NFR-06) | SE |
| P4-2 | Model swap / search-provider swap developer guide (NFR-06) | AI FDE |
| P4-3 | `keyword_filters.yaml` configuration documentation | AI FDE |
| P4-4 | Model quantisation guide — supported formats, speed/accuracy trade-offs, recommended variants per hardware profile (NFR-11) | AI FDE |

### Phase 5 — QA & Acceptance
| Task | Description | Owner |
| :--- | :--- | :--- |
| P5-1 | Test plan & traceability matrix (BR/FR/NFR → test cases) | QA |
| P5-2 | Unit/edge-case tests: intent detection `tests/test_intent.py` | QA |
| P5-3 | Unit tests: search & cache `tests/test_search.py`, `tests/test_cache.py` | QA |
| P5-4 | Integration tests: full agent loop `tests/test_agent.py` | QA |
| P5-5 | Latency/performance validation vs NFR-01 (≤ 15 s) & OBJ-4 | QA |
| P5-6 | Acceptance test on OBJ-1/OBJ-2/OBJ-3 (privacy, zero-cost, relevance) | QA |
| P5-7 | Release readiness & regression sign-off | QA |
| P5-8 | Semantic cache hit-ratio & TTFT acceptance test (OBJ-5, FR-08) | QA |
| P5-9 | Parallel execution overlap correctness test (FR-09) | QA |
| P5-10 | Latency budget instrumentation validation (FR-10, NFR-12) | QA |