# Problem Statement: Local Web Search RAG Agent

## 1. Context & Background
Local Large Language Models (LLMs) running on personal hardware (via runtimes like Ollama, LM Studio, or llama.cpp) offer significant advantages regarding privacy, latency, data sovereignty, and offline processing capabilities. However, pre-trained base models suffer from a fundamental limitation: **knowledge cutoff constraints and hallucinations on dynamic or real-time information**.

Standard Retrieval-Augmented Generation (RAG) addresses this by querying static vector databases. However, static RAG fails when users require real-time web context, breaking news, or dynamic factual verification. To resolve this, local LLMs must be augmented with an autonomous, tool-calling web search agent capable of dynamically fetching live web context and utilizing it as RAG input without relying on cloud-hosted LLM APIs.

---

## 2. Problem Description
Currently, there is a lack of a lightweight, end-to-end open-source pipeline that enables a locally hosted LLM to:
1. Dynamically evaluate whether a user's prompt requires external real-time or up-to-date information.
2. Formulate and execute search queries using free/local tools without external LLM API dependencies.
3. Automatically inject retrieved search results as context (RAG) back into the local model's prompt pipeline.
4. Synthesize an accurate, grounded answer containing web-backed references while maintaining fast, local execution.

---

## 3. Goals & Key Deliverables

### Primary Goals
* **Autonomous Reasoning:** Build a local agent framework that decides when to perform a web search versus relying on parametric knowledge. *(Implementation status: a two-stage keyword filter + local-LLM JSON classifier; native Ollama tool-calling is planned.)*
* **API-Free Web Search Integration:** Integrate a free, keyless web search mechanism (e.g., DuckDuckGo) into the agent loop.
* **Agentic RAG Pipeline:** Automatically wrap, parse, and inject raw search snippets into the local LLM’s context window as retrieved context before generating a response.
* **Privacy & Cost Optimization:** Ensure the entire pipeline (LLM inference, execution, and RAG loop) runs locally with zero API cost for the language model.

### Key Deliverables
* `src/` package (`python -m src` for the CLI, `python -m src --server` for the web UI): Python implementation wiring Ollama, LangGraph, and search tools (supersedes the original single-file `search_agent.py` idea).
* `requirements.txt`: Environment dependencies required to run the pipeline.
* `README.md`: Setup guide, installation instructions, and architecture breakdown.

---

## 4. Technical Requirements & Stack

| Component | Choice / Specification | Justification |
| :--- | :--- | :--- |
| **Local LLM Engine** | Ollama (`gemma4:e4b`) | Low footprint, native tool-calling / JSON support |
| **Orchestration Framework** | LangChain / LangGraph | Simplifies agent loops, tool definition, and prompt injection |
| **Search Engine API** | DuckDuckGo HTML endpoint via `httpx` (+ optional SearXNG fallback) | Free, keyless; the `duckduckgo-search` library was dropped as unreliable. Result pages are also fetched for richer grounding |
| **Runtime Environment** | Python 3.10+ | Compatibility with modern agentic and machine learning SDKs |

---

## 5. Functional Requirements

1. **Query Intent Detection:** The agent MUST evaluate user inputs and call the search tool only when the query demands real-time or verifiable factual context.
2. **Search Result Formatting:** The search module MUST return a structured payload containing:
   * Article / Snippet Title
   * Text snippet/summary
   * Source URL
3. **Context Injection (RAG):** The framework MUST inject the retrieved search payload directly into the system/user prompt context as reference grounding.
4. **Citation & Synthesis:** The local model MUST produce an answer grounded in the provided search context and cite relevant sources/URLs where applicable. The prompt MUST include the current date, and when a search was performed the answer MUST rely only on the retrieved sources (saying so if they do not answer the question).
5. **Page-Level Context:** Where possible the agent SHOULD enrich the top results with extracted page text (bounded size/time), falling back to snippets.
6. **Follow-Ups:** The agent SHOULD resolve short follow-up questions using the last few turns of the conversation.

---

## 6. Non-Functional Requirements

* **Performance / Latency:** Total response latency (search + inference) should remain under 15 seconds on standard consumer hardware (16GB RAM, GPU/Apple Silicon recommended).
* **Reliability:** If web search fails or yields no results, the agent MUST gracefully degrade and inform the user rather than crashing.
* **Privacy:** User queries and conversations MUST NOT be logged or sent to third-party AI platforms (excluding standard HTTP search queries sent to the search engine and requests for the result pages being read). Queries are never placed in URLs or access logs.
* **Isolation:** Concurrent queries MUST NOT interfere with one another.

---
