# Local Web Search RAG Agent

<div align="center">

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MIT License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![CI](https://github.com/<your-username>/search-agent-web/actions/workflows/ci.yml/badge.svg)](https://github.com/<your-username>/search-agent-web/actions/workflows/ci.yml)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)

_A lightweight, fully local, autonomous RAG agent — zero API costs, total privacy._

</div>

A **Retrieval-Augmented Generation (RAG)** agent that augments a locally running LLM (via [Ollama](https://ollama.com)) with real-time, keyless web search (DuckDuckGo). No API keys, no data leaves your machine, and end-to-end latency is ≤ 15 seconds.

---

## Features

- **Two-stage intent detection** — Keyword/regex pre-filter (Stage 1) + LLM classifier (Stage 2) decide whether to search the web or answer from parametric knowledge.
- **Keyless web search** — Uses the DuckDuckGo HTML endpoint directly — no API keys, no registration, no cost.
- **RAG context injection** — Retrieved search results are structured into a prompt block and injected into the LLM for grounded, factual answers.
- **Source citations** — Every answer links back to the sources used.
- **Graceful degradation** — If search fails, the agent falls back to parametric-only answering without crashing.
- **Swappable backends** — Search providers (DuckDuckGo, SearXNG, custom) and LLM clients follow a protocol-based design.
- **Privacy-first** — No query or conversation data leaves your machine except standard HTTP search requests to DuckDuckGo.
- **Semantic caching** — Embedding-based cache detects similar queries to reduce latency and redundant search calls.
- **Pipeline instrumentation** — Built-in timing metrics per pipeline stage.
- **Material Design Web UI** — Modern browser-based interface with streaming responses.

## Requirements

| Dependency | Version | Notes |
| :--- | :--- | :--- |
| **Python** | ≥ 3.10 | Required |
| **Ollama** | ≥ 0.1.0 | Must be running locally with a model loaded |
| **DuckDuckGo** | — | Accessible via HTTPS (no API key needed) |

## Quick Start (one command)

Prerequisites: Python 3.10+, [Ollama](https://ollama.com/download) installed.

```bash
git clone https://github.com/<your-username>/search-agent-web.git
cd search-agent-web
```

| Platform | Command |
| :--- | :--- |
| **Linux/macOS** | `scripts/deploy.sh` |
| **Windows (PowerShell)** | `.\scripts\deploy.ps1` |

The script creates `.venv`, installs dependencies, starts Ollama if needed, **lists your installed models and lets you pick one** (or type a new name to download it), and saves the choice to `.env`. Then start the app:

```bash
scripts/run.sh            # Linux/macOS
.\scripts\run.ps1         # Windows
```

Open [http://localhost:8080](http://localhost:8080).

### Deploy script options

| Linux/macOS | Windows | Purpose |
| :--- | :--- | :--- |
| `--model NAME` | `-Model NAME` | Choose the model non-interactively (pulled if missing) |
| `--semantic` | `-Semantic` | Install the optional semantic-cache extra (sentence-transformers) |
| `--dev` | `-Dev` | Install test/lint tooling |
| `--no-pull` | `-NoPull` | Never download a model |
| `--run` | `-Run` | Start the web UI when setup finishes |

Examples: `scripts/deploy.sh --model llama3.2 --run` · `.\scripts\deploy.ps1 -Model qwen3:4b -Run`

Switch models later without re-deploying: `scripts/run.sh --model llama3.2`, edit `.env`, or pick a model per request in the web UI settings.

### Manual install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -e .                 # add ".[semantic]" for the semantic cache
ollama pull gemma4:e4b           # or any model you prefer
python -m src --server           # web UI   |   python -m src "your question"  # CLI
```

### Docker

```bash
docker build -t search-agent-web .
docker run -p 8080:8080 -e RAG_LLM_MODEL_NAME=llama3.2 search-agent-web
```

The container talks to Ollama on the host (`host.docker.internal:11434`); on Linux add `--add-host=host.docker.internal:host-gateway`, or set `RAG_OLLAMA_BASE_URL`.

### Corporate proxy / TLS errors

The app uses your operating-system certificate store (via `truststore`), so HTTPS inspection proxies work without extra setup.

## Usage

### CLI Options

| Argument | Short | Description |
| :--- | :--- | :--- |
| `query` | — | Direct query (omit for interactive mode) |
| `--model`, `-m` | — | Ollama model name (overrides config) |
| `--stream`, `-s` | — | Enable streaming output |
| `--no-stream` | — | Disable streaming output |
| `--config`, `-c` | — | Path to keyword-filters YAML (default: `config/keyword_filters.yaml`) |
| `--verbose`, `-v` | — | Enable debug logging |
| `--server`, `-w` | — | Start the web UI server |
| `--port`, `-p` | — | Web server port (default: `8080`) |
| `--host` | — | Web server bind address (default: `localhost`) |

### Examples

```bash
# Query with streaming
python -m src "who is the current president of France?" --stream

# Use a different model
python -m src "explain the theory of relativity" --model llama3.2

# Interactive mode with verbose logging
python -m src -v

# Start the web UI on a custom port
python -m src --server --port 3000 --host 0.0.0.0
```

## Web UI

The Material Design web interface provides a modern chat experience with:

- Real-time streaming token display via Server-Sent Events (SSE)
- Stage progress indicators (intent detection → searching → generating)
- Clickable source citations
- Timing breakdown per pipeline stage

Start it with:

```bash
python -m src --server
```

Then navigate to [http://localhost:8080](http://localhost:8080).

## Configuration

### Environment Variables

All settings can be overridden via environment variables with the `RAG_` prefix:

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `RAG_OLLAMA_BASE_URL` | `str` | `http://localhost:11434` | Ollama server URL |
| `RAG_LLM_MODEL_NAME` | `str` | `gemma4:e4b` | Model used for generation |
| `RAG_LLM_TEMPERATURE` | `float` | `0.0` | LLM temperature (0 = deterministic) |
| `RAG_LLM_MAX_TOKENS` | `int` | `2048` | Max tokens in generated response |
| `RAG_ANSWER_MAX_TOKENS` | `int` | `400` | Cap on answer length (keeps responses fast) |
| `RAG_FETCH_PAGES` | `int` | `2` | Result pages fetched for fuller context (0 disables) |
| `RAG_SEARXNG_URL` | `str` | `` | Optional SearXNG instance used as search fallback |
| `RAG_LLM_NUM_CTX` | `int` | `4096` | Context window size (tokens) |
| `RAG_SEARCH_TOP_K` | `int` | `5` | Number of search results to retrieve |
| `RAG_SEARCH_TIMEOUT_SECONDS` | `float` | `5.0` | Search request timeout |
| `RAG_CACHE_DEFAULT_TTL_SECONDS` | `int` | `300` | TTL cache expiry in seconds |
| `RAG_CACHE_MAX_SIZE` | `int` | `256` | Max entries in TTL cache |
| `RAG_CACHE_SEMANTIC_THRESHOLD` | `float` | `0.92` | Cosine similarity threshold for semantic cache |
| `RAG_LOG_LEVEL` | `str` | `INFO` | Logging level (DEBUG, INFO, WARNING) |
| `RAG_WEB_PORT` | `int` | `8080` | Web UI server port |
| `RAG_WEB_HOST` | `str` | `localhost` | Web UI bind address |

### Keyword Filters

The file `config/keyword_filters.yaml` defines the patterns used by the Stage 1 intent pre-filter. You can add or modify keywords and regex patterns to tune intent detection without touching code:

```yaml
keyword_filters:
  realtime_exact_phrases:
    - "what is the latest"
    - "current weather in"
  parametric_single_words:
    - "define"
    - "explain"
```

See the [configuration file](config/keyword_filters.yaml) for the full reference.

## Project Structure

```
search-agent-web/
├── config/
│   ├── settings.yaml              # Application settings
│   └── keyword_filters.yaml       # Stage 1 keyword/regex patterns
├── docs/                          # Design and project documentation
├── src/
│   ├── __init__.py                # Package marker + version
│   ├── __main__.py                # Entry point: CLI or Web UI dispatcher
│   ├── config.py                  # Settings loading (YAML + env vars)
│   ├── exceptions.py              # Custom exception hierarchy
│   ├── audit.py                   # Local PII-free audit logging
│   ├── agent/
│   │   ├── graph.py               # LangGraph pipeline definition
│   │   ├── nodes.py               # Graph node functions
│   │   ├── state.py               # AgentState TypedDict
│   │   └── prompts.py             # LLM prompt templates
│   ├── intent/
│   │   ├── keyword_filter.py      # Stage 1 keyword/regex filter
│   │   └── llm_classifier.py      # Stage 2 LLM-based classifier
│   ├── llm/
│   │   └── client.py              # Ollama HTTP client
│   ├── search/
│   │   ├── base.py                # SearchProvider protocol
│   │   └── duckduckgo.py          # DuckDuckGo HTML endpoint search
│   ├── cache/
│   │   ├── ttl_cache.py           # TTL-based in-memory cache
│   │   └── semantic_cache.py      # Embedding-based semantic cache
│   ├── instrumentation/
│   │   └── timer.py               # Pipeline timing instrumentation
│   └── ui/
│       ├── cli.py                 # CLI interface (argparse)
│       ├── server.py              # ASGI web server (Starlette)
│       └── static/                # Web UI assets (HTML, CSS, JS)
├── tests/                         # Test suites (pytest)
├── .github/workflows/ci.yml       # CI configuration
├── LICENSE                        # MIT License
├── README.md                      # This file
├── pyproject.toml                 # Project metadata & tool config
├── requirements.txt               # Pinned dependencies
└── .gitignore
```

## Development

### Setup for Development

```bash
git clone https://github.com/<your-username>/search-agent-web.git
cd search-agent-web
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -e ".[dev]"     # installs dev dependencies
```

### Running Tests

```bash
pytest tests/ -v --cov=src/
```

### Linting

```bash
ruff check src/ tests/
```

Ruff configuration is in `pyproject.toml`.

### Type Checking

```bash
mypy src/ --ignore-missing-imports
```

### Pre-commit Checklist

Before committing, run:

```bash
ruff check src/ tests/ && pytest tests/ -v --cov=src/
```

## Troubleshooting

### `ModuleNotFoundError: No module named 'src'`

Run commands from the project root directory, or install the package:

```bash
pip install -e .
```

### Ollama Connection Refused

Make sure Ollama is running:

```bash
ollama serve
```

Verify the base URL matches your config (default: `http://localhost:11434`).

### DuckDuckGo Rate-Limited

The free DuckDuckGo endpoint has usage limits. Wait a few minutes and retry. The app paces and retries automatically; for heavier use set `RAG_SEARXNG_URL` to a SearXNG instance as fallback.

## Swappable Backends

### Custom Search Provider

Implement the `SearchProvider` protocol from `src.search.base`:

```python
from src.search.base import SearchResult, SearchProvider

class MyCustomSearch:
    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        # Return SearchResult objects
        ...
```

Then wire it into the agent in `src/agent/graph.py` via `run_agent()`.

### Custom LLM Backend

The `LLMClient` in `src/llm/client.py` can be replaced with any client that exposes a `generate(system, user, stream, json_mode)` method.

## Architecture

See these documents for full design details:

- [`docs/architecture.md`](docs/architecture.md) — High-level architecture overview
- [`docs/low-level-design.md`](docs/low-level-design.md) — Detailed component design

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.

## Acknowledgments

- [Ollama](https://ollama.com) — Local LLM runtime
- [LangGraph](https://github.com/langchain-ai/langgraph) — Graph-based pipeline orchestration
- [DuckDuckGo](https://duckduckgo.com) — Privacy-respecting web search
- [Starlette](https://www.starlette.io/) — ASGI web framework
- [Material Design](https://material.io/) — Design system for the web UI