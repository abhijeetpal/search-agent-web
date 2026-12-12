# Business Requirements Document: Local Web Search RAG Agent

## Version History

| Version | Date | Author | Description |
| :--- | :--- | :--- | :--- |
| 1.0 | 2026-09-26 | — | Initial draft |
| 2.0 | 2026-11-07 | QA Engineer | Added latency & response-time optimisation requirements (Phase 2) |
| 3.0 | 2026-11-08 | Business Analyst | Added minimalistic Material/modern web UI frontend requirements (Phase 3) |
| 4.0 | 2026-12-12 | Business Analyst | Practical-usage review (Phase 4): clarified FR-08/09/14/15/17/19 and NFR-03/18 to match delivered behaviour; added FR-22–FR-24 (page-text grounding, follow-up questions, answer-provenance notice) and NFR-19–NFR-21 (request isolation, cache correctness, measurable quality); added OBJ-9. |

---

## 1. Executive Summary

Local Large Language Models (LLMs) offer significant advantages in privacy, latency, and offline processing. However, their usefulness is limited by knowledge cutoffs — they cannot answer questions about recent events, breaking news, or dynamic factual data without external augmentation. This project aims to build a lightweight, autonomous agent that bridges this gap by enabling a locally running LLM to dynamically fetch live web context and produce grounded, citation-backed answers — all without relying on paid external APIs or cloud-hosted AI services.

**Phase 3** extends the project with a minimalistic, Material Design-inspired modern web UI that replaces the CLI as the primary user-facing layer. The web UI provides a responsive, accessible, and visually polished interface — including query input, streaming response display, chat history, theme support, and settings — while preserving the backend's privacy-first, zero-API-cost ethos.

---

## 2. Business Objectives

| # | Objective | Success Criteria |
| :-: | :--- | :--- |
| OBJ-1 | Provide users with accurate, up-to-date answers from a local LLM for queries that require real-time information. | The agent correctly identifies real-time queries and retrieves relevant web context ≥ 90% of the time. |
| OBJ-2 | Eliminate dependency on paid cloud-based LLM APIs or search APIs for query completion. | Entire pipeline runs on free / keyless search tools and local inference with zero API costs. |
| OBJ-3 | Preserve user privacy and data sovereignty by keeping all LLM inference on local hardware. | No user query or conversation data is transmitted to third-party AI platforms. |
| OBJ-4 | Deliver responses within an acceptable time frame on standard consumer hardware. | End-to-end response time (search + inference) ≤ 15 seconds on typical hardware. |
| OBJ-5 | Minimise perceived latency by streaming tokens and caching results across queries. | Time-to-first-token ≤ 3 seconds; semantic cache hit ratio ≥ 30% for repeated queries. |
| OBJ-6 | Deliver a minimalistic, Material Design-inspired web UI that is visually polished and responsive across devices. | UI is usable and uncluttered on desktop (≥1024 px) and mobile (≥360 px) viewports without horizontal scrolling. |
| OBJ-7 | Provide an accessible, theme-able interface that respects user preferences for dark/light mode and meets accessibility standards. | UI passes WCAG 2.1 AA colour contrast checks; theme toggle operates without page reload. |
| OBJ-9 | Make quality and speed *measurable and regression-proof*. | A repeatable benchmark reports routing accuracy (≥ 90 %, zero stale-answer skips on the golden set), TTFT (≤ 3 s warm), latency p50/p95 and cache savings; it runs offline (Stage 1) and live (full pipeline). |
| OBJ-8 | Keep the web UI fully self-contained with zero external asset CDN dependencies, preserving offline and privacy guarantees. | All UI assets (CSS, JS, icons, fonts) are served locally; no cross-origin requests to third-party CDNs. |

---

## 3. Business Requirements

### 3.1 Functional Business Requirements

| ID | Requirement | Priority | Description |
| :-: | :--- | :---: | :--- |
| FR-01 | Query Intent Detection | High | The system MUST evaluate each user input and autonomously decide whether the query demands real-time or verifiable factual context (as opposed to general knowledge the model already possesses). |
| FR-02 | Autonomous Web Search | High | When real-time context is needed, the system MUST formulate and execute a web search query without requiring manual intervention from the user. |
| FR-03 | Retrieval & Context Injection | High | The system MUST retrieve search results and inject them as grounded context into the LLM's prompt before generating a response. |
| FR-04 | Grounded Answer Synthesis | High | The system MUST produce an answer that is explicitly grounded in the retrieved search results rather than relying solely on the model's parametric knowledge. |
| FR-05 | Source Citation | Medium | The system MUST cite relevant sources (e.g., article titles, URLs) alongside the generated answer so the user can verify the information. |
| FR-06 | Search Result Structuring | Medium | Search results MUST be presented in a structured format that includes the article/snippet title, a text summary, and the source URL for each result. |
| FR-07 | Streaming Token Output | High | The system MUST stream generated tokens to the user as they are produced, enabling progressive display before the full response is complete, reducing perceived latency. |
| FR-08 | Semantic Query Caching | Medium | The system MUST cache search results keyed by normalised exact query and (when the optional embedding extra is installed) by semantic similarity, so that near-identical queries skip the web search. Caches MUST persist across requests for the life of the server process, and a semantic match MUST NOT merge queries that differ in a key entity (e.g. different city). |
| FR-09 | Immediate Search on Real-Time Signals | High | When the Stage‑1 keyword filter determines a query needs real‑time context, the system MUST begin the web search immediately, without waiting for (or paying for) a Stage‑2 LLM classification. Stage 2 is reserved for ambiguous queries and follow-ups. |
| FR-10 | Per‑Step Latency Budget Tracking | High | The system MUST track wall‑clock time spent in each pipeline stage (keyword filter, LLM classification, web search, context building, answer generation) and expose this data for debugging and tuning. |
| FR-11 | Web Application Server | High | The system MUST serve a web-based UI on a local port (e.g., `localhost`) that the user can open in their browser, without requiring any cloud hosting or external server infrastructure. |
| FR-12 | Material Design Component Library | High | The UI MUST use a Material Design-inspired component set including cards, elevated containers, typography scale (headline, subhead, body, caption), rounded corners, and subtle box-shadows to establish a clean, modern aesthetic. |
| FR-13 | Query Input with Submit | High | The UI MUST provide a prominent text input field with a submit button (or <kbd>Enter</kbd> key binding) for entering queries; the input MUST support multi-line entry and show a loading/spinner state while the query is being processed. |
| FR-14 | Streaming Response Rendering | High | The UI MUST render streamed tokens in real-time as they arrive from the backend via Server-Sent Events (SSE) delivered over `POST` (so the query is never placed in a URL), or equivalent chunked transfer, displaying partial responses progressively in a chat bubble without waiting for the complete answer. |
| FR-15 | Chat History Sidebar | Medium | The UI MUST display a scrollable conversation history sidebar listing all previous queries in the session, with the ability to click a past query to re-view its answer and citations. History MUST survive a page reload within the same tab. |
| FR-16 | Source Citation Card Display | Medium | Sources cited in an answer MUST be rendered as visually distinct citation cards (title, snippet, clickable URL) below the answer text, using the Material card component style. |
| FR-17 | Dark / Light Theme Toggle | Medium | The UI MUST provide a one-click toggle between light and dark colour themes, persisted across page reloads via local storage (a user preference shared by tabs), without requiring a page refresh. |
| FR-18 | Responsive Fluid Layout | High | The UI layout MUST adapt gracefully from desktop (sidebar + main panel side by side) to tablet/mobile (sidebar collapses off-screen, content fills viewport) using CSS media queries; no horizontal scroll on screens ≥ 360 px wide. |
| FR-19 | Settings Panel | Low | The UI MUST expose a settings drawer or modal that lets the user configure backend parameters — model name, temperature, max tokens, search top‑K — and persist those settings across sessions. Every exposed setting MUST take effect (e.g. top‑K changes the number of sources retrieved). |
| FR-20 | Accessibility Conformance | Medium | The UI MUST be operable by keyboard-only users (visible focus indicators, logical tab order), MUST include proper `aria` labels on all interactive elements, and MUST support screen-reader announcements for streaming response updates. |
| FR-21 | Pipeline Stage Status Indicator | Low | While a query is being processed, the UI SHOULD display a lightweight status indicator showing the current pipeline stage (e.g., "Detecting intent…", "Searching web…", "Generating answer…") to keep the user informed of progress. |
| FR-22 | Page-Text Grounding | High | The system SHOULD download the text of the top‑ranked result pages (bounded in number, size and time, never from local/private addresses) so that answers are grounded on page content rather than search snippets alone, and MUST fall back to snippets when a page cannot be fetched. |
| FR-23 | Follow-Up Questions | Medium | The system MUST accept a short window of prior turns (client-held) so that follow-up questions (e.g. "and tomorrow?") are resolved into standalone queries and answered in context. No server-side session storage is introduced. |
| FR-24 | Answer Provenance & Currency | High | The system MUST give the model the current date, instruct it to answer only from retrieved sources when a search was performed, show all retrieved sources as citation cards even when the model emits no markers, and tell the user visibly when web search failed and the answer comes from model knowledge only. |

### 3.2 Non-Functional Business Requirements

| ID | Requirement | Priority | Description |
| :-: | :--- | :---: | :--- |
| NFR-01 | Performance | High | Total response latency (search + inference) should remain under 15 seconds on standard consumer hardware (e.g., 16 GB RAM, GPU or Apple Silicon recommended). |
| NFR-02 | Graceful Degradation | High | If the web search fails or returns zero results, the system MUST gracefully inform the user and fall back to the model's existing knowledge rather than crashing or producing an error. |
| NFR-03 | Privacy & Data Sovereignty | High | User queries and conversations MUST NOT be logged or transmitted to any third-party AI platforms. Queries MUST NOT appear in URLs, access logs or browser history (the UI uses `POST`; server access logging is disabled). Only standard HTTP requests to the search engine and to the result pages being read are permitted. |
| NFR-04 | Zero API Cost Operation | High | The entire pipeline — LLM inference, execution, and retrieval — MUST operate with zero reliance on paid APIs or cloud-hosted language model services. |
| NFR-05 | Usability | Medium | The system must provide a simple, intuitive interface (e.g., command-line or lightweight UI) that requires minimal configuration for end users to begin querying. |
| NFR-06 | Maintainability | Medium | The codebase and configuration should be structured so that users can easily swap the local LLM model, search provider, or orchestration components without rewriting the core logic. |
| NFR-07 | Offline Readiness | Low | For queries that do not require real-time context, the system should be capable of answering from the local model's knowledge alone, even when no internet connection is available. |
| NFR-08 | Sub‑Second Keyword Filter | High | The Stage‑1 keyword filter MUST complete its classification scan in under 1 millisecond on the target hardware (pure regex + dictionary lookup, no LLM call). |
| NFR-09 | Streaming Time‑to‑First‑Token | High | When streaming is enabled, the time between submitting a query and receiving the first token MUST NOT exceed 3 seconds on standard consumer hardware. |
| NFR-10 | Configurable Response Length | Medium | The system MUST allow the user to configure a maximum response‑length limit (in tokens) that caps the LLM output, preventing excessively long generation times on slow hardware. |
| NFR-11 | Model Quantisation Support | Medium | The system MUST support quantised model variants (e.g., Q4_K_M, Q5_K_M) that trade a small accuracy loss for a 2–4× generation speedup, and document the trade‑off. |
| NFR-12 | Pipeline Stage Instrumentation | Low | The system MUST emit a structured timing log entry for each completed pipeline run, showing the duration of each stage (filter, classify, search, context, answer) to enable latency debugging. |
| NFR-13 | UI Cold-Start Latency | High | The web UI MUST load and become interactive within 2 seconds on localhost (including server startup if lazy-initialised); assets (CSS, JS) MUST be minimised and served with cache headers. |
| NFR-14 | Mobile-First Responsiveness | Medium | The UI MUST be fully usable on mobile viewports down to 360 px width; the collapse/expand of sidebar and stack order of elements MUST NOT hide or clip core functionality (input field, submit, response display). |
| NFR-15 | Zero Third-Party CDN Dependency | High | All UI assets — CSS framework, icon set, webfont, JavaScript — MUST be bundled and served from the local server; no `@import`, `<link>`, or `<script>` references to external CDNs (Google Fonts, Material Icons CDN, etc.). |
| NFR-16 | Visual Consistency with Material Language | Medium | Every UI element MUST follow a consistent Material Design vocabulary — contained elevation (shadows), rounded 8–12 px corners, colour palette drawn from a predefined light/dark token set, and typography limited to a single sans-serif family at 3–4 weight/size steps. |
| NFR-17 | Accessibility Standard Compliance | Medium | The UI MUST conform to WCAG 2.1 Level AA for colour contrast (minimum 4.5:1 for body text, 3:1 for large text), focus visibility, and keyboard navigation; automated a11y checks MUST pass zero violations. |
| NFR-18 | Session Isolation | Low | Multiple browser tabs pointed at the same local server MUST each maintain independent chat histories without cross‑tab state leakage (per-tab storage that survives reload). Theme and settings are user preferences shared across tabs. |
| NFR-19 | Concurrent Request Isolation | High | Two simultaneous queries MUST NOT share streaming callbacks, timings or other mutable state; a disconnected browser MUST stop the in-flight generation. |
| NFR-20 | Cache Correctness | Medium | Cache keys MUST be normalised identically on read and write; empty or failed lookups MUST NOT be cached; the semantic cache MUST be optional and degrade silently (one warning) when its dependency is absent. |
| NFR-21 | Measurable Quality | Medium | The repository MUST include a golden query set and benchmark (offline + live) and an automated regression test for routing quality. |

---

## 4. Stakeholder Groups

| Stakeholder | Key Interest |
| :--- | :--- |
| **End Users (Technical)** | Privacy-preserved, real-time, accurate answers from a local AI tool without paying for cloud services. |
| **Developers / Contributors** | A modular, well-documented codebase they can extend or customize for their own use cases. |
| **Privacy-Conscious Organizations** | Complete data sovereignty — no sensitive queries leave the local machine. |
| **Open-Source Community** | A free, reproducible reference architecture for local agentic RAG that can be adapted to different models and search backends. |
| **UI/UX Designers** | A clean, accessible Material Design template they can brand, theme, or embed into larger applications. |
| **Non-Technical End Users** | A familiar browser-based interface that does not require terminal or command-line proficiency. |

---

## 5. Scope

### In Scope
- Local LLM inference that can autonomously decide when to use web search
- Free / keyless web search integration within the agent loop
- Automatic injection of search results as context (RAG) into the LLM prompt
- Citation-backed answer generation
- Graceful error handling for search failures
- Setup documentation and dependency listing
- **Streaming token output** for real-time progressive display of LLM responses
- **Semantic caching** of search results and generated answers keyed by both exact match and semantic similarity
- **Parallel execution** of web search and LLM classification to overlap I/O with inference
- **Per‑step latency instrumentation** for debugging response-time bottlenecks
- **Configurable response‑length limits** and **model quantisation support** for trade‑off between speed and quality
- **Material Design web UI** — responsive layout, query input, streaming response display, chat history sidebar, citation cards, dark/light theme toggle, settings panel, pipeline status indicator
- **Local web server** — self-contained HTTP server that serves the UI and proxies API requests to the backend

### Out of Scope
- Cloud-hosted or managed LLM services
- Paid search APIs beyond the initial free-tier mechanism
- Multi-modal capabilities (image/video search or generation)
- Persistent user session management or chat history storage
- Multi-user authentication, authorisation, or user accounts
- WebSocket-based real-time collaboration or shared sessions

---

## 6. Assumptions & Dependencies

| # | Assumption / Dependency |
| :-: | :--- |
| A-1 | The user has local hardware capable of running a modern LLM (minimum 8 GB RAM, GPU highly recommended). |
| A-2 | The user is willing to install the necessary local LLM runtime and download a model. |
| A-3 | An internet connection is available when the user asks queries that require real-time information. |
| A-4 | The free search provider remains accessible and does not introduce rate limits that prevent reasonable usage. |
| A-5 | The local LLM runtime supports JSON-mode output (used by the Stage‑2 classifier). Native tool-calling is a planned enhancement, not a current dependency. |
| A-6 | The user has a modern browser (latest two major versions of Firefox, Chrome, Edge, or Safari) that supports CSS Grid, CSS Custom Properties, and Server-Sent Events. |
| A-7 | The web UI runs on the same machine as the LLM backend; cross-machine or network deployments are out of scope. |

---

## 7. Constraints

| # | Constraint |
| :-: | :--- |
| C-1 | No budget — the solution must use free, open-source, and keyless tools exclusively. |
| C-2 | All LLM inference must happen on the user's local machine — use of cloud AI APIs is prohibited. |
| C-3 | The solution must be lightweight enough to run on a standard consumer laptop or desktop. |
| C-4 | The web UI must not introduce any new external network dependencies — all assets must be self-hosted, and the UI must function fully when accessed via `localhost` with no internet route. |

---

## 8. Glossary

| Term | Definition |
| :--- | :--- |
| **LLM** | Large Language Model — an AI model trained on vast text data to generate human-like text. |
| **RAG** | Retrieval-Augmented Generation — a technique where external information is retrieved and injected into an LLM's prompt to improve answer accuracy. |
| **Agent** | An autonomous system that can use tools (e.g., web search) to accomplish a goal. |
| **Knowledge Cutoff** | The date beyond which a pre-trained LLM has no training data and cannot answer accurately. |
| **Source Citation** | The practice of referencing the origin of information (e.g., a URL) alongside a generated answer. |
| **Streaming** | The technique of sending generated tokens to the client as they are produced, rather than waiting for the full response, reducing perceived latency. |
| **Semantic Cache** | A cache that stores results keyed by the semantic meaning of a query (using embeddings) rather than by exact string match, allowing near‑identical queries to reuse cached responses. |
| **Model Quantisation** | A technique that reduces the numerical precision of model weights (e.g., from 16‑bit to 4‑bit) to speed up inference and reduce memory usage, often with minimal accuracy loss. |
| **Time‑to‑First‑Token (TTFT)** | The elapsed time between submitting a query and receiving the first output token from the LLM — a key metric for perceived responsiveness. |
| **Material Design** | A design language developed by Google that uses grid-based layouts, responsive elements, elevation (shadows), rounded corners, and deliberate colour/typography choices to create a clean, modern interface. |
| **Server-Sent Events (SSE)** | A standard HTTP protocol where the server pushes text events to the client over a persistent connection, used here to stream LLM tokens to the browser in real time. |
| **WCAG** | Web Content Accessibility Guidelines — a set of standards for making web content accessible to people with disabilities. |
| **CSS Custom Properties** | CSS variables (e.g., `--md-sys-surface`) used to define a design-token palette for consistent theming across light and dark modes. |