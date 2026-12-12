# Code Review Report: Local Web Search RAG Agent (SE Scope)

**Reviewer:** Technical Software Lead  
**Date:** 2026-11-07  
**Documents referenced:**
- `docs/architecture.md`
- `docs/low-level-design.md`
- `docs/project-plan.md`
- `docs/business-requirements.md`

**Scope:** All Software Engineer (SE) files under `src/`, `config/`, `.github/`, `pyproject.toml`, `requirements.txt`, `.gitignore`, `README.md`

---

## Executive Summary

22 files were reviewed. The code follows the LLD well for the SE-scoped modules (config, cache, search, CLI, audit) but has **4 critical, 5 high, and 5 medium/low issues** that must be addressed before the AI FDE can integrate downstream or the project can be packaged/released.

| Severity | Count |
|:---------|:-----:|
| Critical | 4 |
| High | 5 |
| Medium | 5 |
| Low | 4 |

---

## Table of Contents

1. [Critical Issues](#1-critical-issues)
2. [High Issues](#2-high-issues)
3. [Medium Issues](#3-medium-issues)
4. [Low Issues](#4-low-issues)
5. [Summary by SE Task](#5-summary-by-se-task)
6. [Traceability Matrix](#6-traceability-matrix)
7. [Priority Order for Fixes](#7-priority-order-for-fixes)

---

## 1. Critical Issues

### C1. `pyproject.toml` — build-backend is invalid (BLOCKER)

| Attribute | Detail |
|:----------|:-------|
| **File** | `pyproject.toml` line 3 |
| **Current** | `build-backend = "setuptools.backends._legacy:_Backend"` |
| **Expected** | `build-backend = "setuptools.build_meta"` |
| **References** | project-plan P1-1 "Repository structure, .gitignore, pyproject.toml/setup.py" |
| **Impact** | `pip install -e .` will fail with a `ModuleNotFoundError`. This blocks all downstream testing, CI, and AI FDE integration. |
| **Fix** | Change line 3 to `build-backend = "setuptools.build_meta"` |

---

### C2. `config/keyword_filters.yaml` — Regex escaping broken

| Attribute | Detail |
|:----------|:-------|
| **File** | `config/keyword_filters.yaml` lines 49-55, 83-88 |
| **Current** | `"\\\\b(?:news?|headlines?|breaking)\\\\b"` (4 backslashes) |
| **Expected** | `"\\b(?:news?|headlines?|breaking)\\b"` (2 backslashes) |
| **Root Cause** | YAML parses `\\\\` into the Python string `\\b`, which is **literal backslash + b** — NOT the regex word-boundary metacharacter `\b`. The keyword filter (Stage 1) will **never** match any pattern correctly. |
| **Impact** | Stage 1 regex matching is completely broken, defeating the entire two-stage intent detection optimisation. |
| **Fix** | Replace every `\\\\b` with `\\b` and every `\\\\w` with `\\w` in the YAML file. |

**Affected lines (49-55, realtime_regex_patterns) — current (broken):**

```yaml
- "\\\\b(?:news?|headlines?|breaking)\\\\b"
- "\\\\b(?:weather|temperature|forecast)\\\\b"
- "\\\\b(?:stock|price|rate|quote|market)\\\\b"
- "\\\\b(?:election|poll|vote\\\\w*)\\\\b"
- "\\\\bwho (?:is|was|are|were) the\\\\b"
- "\\\\bwhat (?:is|was|are|were) the\\\\b.*\\\\b(?:latest|current|today)\\\\b"
```

**Affected lines (83-88, parametric_regex_patterns) — same pattern of `\\\\b` needing to be `\\b`.**

---

### C3. `config/keyword_filters.yaml` — Schema mismatch with Architecture S9.1

| Attribute | Detail |
|:----------|:-------|
| **File** | `config/keyword_filters.yaml` |
| **Current (implementation)** | Nested under `keyword_filters:` with flat key names like `parametric_exact_phrases`, `realtime_single_words`, `min_matches`, `parametric_regex_patterns`, `realtime_regex_patterns` |
| **Expected (architecture.md S9.1)** | Top-level sections `parametric:` / `real_time:` with nested `exact_phrases:`, `single_words:`, and `min_matches_for_parametric_skip: 1`, `regex_overrides:` with `parametric_patterns:` / `real_time_patterns:` |
| **Also (LLD S7)** | `KeywordFilterConfig` dataclass fields: `parametric_exact_phrases`, `parametric_single_words`, `realtime_exact_phrases`, `realtime_single_words`, `min_matches`, `parametric_regex_patterns`, `realtime_regex_patterns` |
| **Impact** | Three different schemas exist across **three documents** (architecture.md, low-level-design.md, and the implemented YAML). The AI FDE's `KeywordFilter` needs to load from this file — if they use `load_keyword_config()`, they get LLD-schema fields; if they parse the raw YAML expecting architecture.md schema, they get wrong data. |
| **Fix** | **Decide ONE canonical schema.** Options: <br> **Option A** — Architecture schema is canonical: Rewrite YAML to match S9.1, rewrite `load_keyword_config()` to parse the nested structure into `KeywordFilterConfig`. <br> **Option B** — LLD/implementation schema is canonical: Update `architecture.md S9.1` to reflect the actual schema. |
## 2. High Issues

### H1. `pyproject.toml` — Ruff config duplication (`[tool.ruff]` vs `[tool.ruff.lint]`)

| Attribute | Detail |
|:----------|:-------|
| **File** | `pyproject.toml` lines 58-69 |
| **Current** | Both `[tool.ruff]` and `[tool.ruff.lint]` define a `select` key: <br> `[tool.ruff]` -> `select = ["E", "F", "I", "N", "W"]` <br> `[tool.ruff.lint]` -> `select = ["E", "F", "I", "N", "W", "UP"]` |
| **Explanation** | Modern ruff (>=0.28) migrates lint configuration under `[tool.ruff.lint]`. Having `select` in both locations causes confusion — the `[tool.ruff] select` may be silently ignored or override the lint section. |
| **Fix** | Remove `select` and `ignore` from `[tool.ruff]`. Keep only `[tool.ruff.lint]`. |

---

### H2. `requirements.txt` — No version pinning / dev dependencies missing

| Attribute | Detail |
|:----------|:-------|
| **File** | `requirements.txt` |
| **Current** | Unpinned ranges: `langgraph>=0.1.0`, `duckduckgo-search>=6.0`, `httpx>=0.27.0`, `pyyaml>=6.0` |
| **Project Plan P1-2 expects** | "`requirements.txt` with pinned deps" |
| **Impact** | Builds are not reproducible — different CI runs or developer machines may receive different dependency versions. |
| **Fix options** | <br> **Option A** — Pin exact versions: `langgraph==0.1.0` (but verify compatibility) <br> **Option B** — Keep wide ranges but add `requirements-dev.txt` or an `[project.optional-dependencies] dev` section in `pyproject.toml` with `pytest`, `pytest-cov`, `ruff`, `mypy`. |

---

### H3. `.github/workflows/ci.yml` — Mypy `--ignore-missing-imports` is over-permissive

| Attribute | Detail |
|:----------|:-------|
| **File** | `.github/workflows/ci.yml` line 34 |
| **Current** | `mypy src/ --ignore-missing-imports --python-version ${{ matrix.python-version }}` |
| **Impact** | `--ignore-missing-imports` tells mypy to **skip type-checking for any module whose imports can't be resolved** — including `src` package imports. This effectively neuters type-checking for the entire codebase. |
| **Fix** | Remove `--ignore-missing-imports`. If specific third-party packages still cause issues, use a per-module mypy config or `# type: ignore[import]` comments. |

---

### H4. `src/ui/cli.py` — Missing PEP 8 blank lines between top-level functions

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/ui/cli.py` lines 53-54, 133-134 |
| **Current** | `format_response()` ends at line 53. Line 54 immediately starts the next section — no blank lines in between. Same issue after `_execute_single`. |
| **Expected (PEP 8)** | Two blank lines between top-level function/class definitions. |
| **Fix** | Add two blank lines between the closing `return` of `format_response` and the next section comment. Same for `_execute_single` end. |

---

### H5. `src/config.py` — Import after module-level code violates PEP 8

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/config.py` line 169 |
| **Current** | `from src.exceptions import ConfigError  # noqa: F401` appears at **line 169** — after `load_settings()`, `KeywordFilterConfig`, `load_keyword_config()`, `_flatten_yaml()`, `_coerce_env_value()` — all of which use `ConfigError`. |
| **PEP 8 S3** | All imports must be at the top of the module, after the module docstring and before any other code. |
| **Impact** | Breaks tooling (ruff, autoformatters, IDE static analysis). The `# noqa: F401` is a workaround for a self-inflicted problem. |
| **Fix** | Move `from src.exceptions import ConfigError` to line 20 (after `import yaml`). Remove the `# noqa: F401` comment. |

---

### C4. `src/config.py` — `load_keyword_config()` key lookup mismatch with architecture

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/config.py` lines 119-127 |
| **Current** | Hard-coded string keys: `"parametric_exact_phrases"`, `"parametric_single_words"`, `"realtime_exact_phrases"`, `"realtime_single_words"`, `"min_matches"`, `"parametric_regex_patterns"`, `"realtime_regex_patterns"` |
| **Architecture S9.1 expects** | Keys inside `parametric:` / `real_time:` sections with names like `exact_phrases`, `single_words`, plus `min_matches_for_parametric_skip`, and `regex_overrides.parametric_patterns` / `regex_overrides.real_time_patterns` |
| **Impact** | Direct consequence of **C3**. The parser will either return empty tuples (if nested structure doesn't match) or fail entirely. |
| **Fix** | Resolve C3 first; then update `load_keyword_config()` to match the chosen schema. |
## 3. Medium Issues

### M1. `src/exceptions.py` — Missing `LLMError` from hierarchy

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/exceptions.py` |
| **LLD S5.1** | Exception hierarchy includes `LLMError` (Ollama API failure, AI FDE scope) |
| **Current** | Only `AgentError`, `ConfigError`, `SearchError`, `CacheError` are defined. |
| **Impact** | AI FDE's `src/llm/client.py` will need to define its own `LLMError` or import from `src.exceptions` — it won't exist. |
| **Fix** | Add `LLMError` to `src/exceptions.py`: `class LLMError(AgentError): """Raised when the Ollama API fails (connection, HTTP error, etc.)."""` |

---

### M2. `src/config.py` — Unused parameter in `_coerce_env_value`

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/config.py` line 148 |
| **Current** | `def _coerce_env_value(key: str, val: str) -> Any:` — `key` is received but never used. |
| **Fix** | Either rename to `_key` (convention for unused params) or remove the parameter. |

---

### M3. `src/search/duckduckgo.py` — No explicit `SearchProvider` protocol implementation

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/search/duckduckgo.py` line 18 |
| **Current** | `class DuckDuckGoSearch:` — no base class or protocol declaration. |
| **Note** | Protocols use structural subtyping so this works. IDE "find implementations" won't connect them. Acceptable as-is. |

---

### M4. No `setup.py` shim provided

| Attribute | Detail |
|:----------|:-------|
| **Project plan P1-1** | "Repository structure, .gitignore, pyproject.toml / setup.py" |
| **Current** | Only `pyproject.toml` exists. |
| **Fix** | Add a minimal shim: `from setuptools import setup; setup()` |

---

### M5. README lists AI FDE files that don't exist yet

| Attribute | Detail |
|:----------|:-------|
| **File** | `README.md` — Project Structure section |
| **Problem** | Lists `src/agent/`, `src/intent/`, `src/llm/` entries with files like `graph.py`, `state.py`, `keyword_filter.py`, `llm_classifier.py`, `client.py` — but these **do not exist** (AI FDE deliverables). |
| **Fix options** | Annotate them with `# (AI FDE - upcoming)` or add a note: "AI Pipeline modules are under active development by the AI FDE team." |
## 4. Low Issues

### L1. `src/__init__.py` — Empty package marker, no version string

| Attribute | Detail |
|:----------|:-------|
| **File** | `src/__init__.py` |
| **Current** | `# Package marker - empty` |
| **Suggestion** | Add `__version__ = "0.1.0"` so consumers can check the version. |

---

### L2. README — No Troubleshooting section

| Attribute | Detail |
|:----------|:-------|
| **File** | `README.md` |
| **Suggestion** | Add a "Troubleshooting" section covering: Ollama connection refused, DuckDuckGo rate-limited, ImportError, ModuleNotFoundError. |

---

### L3. CI workflow — Dev dependencies not tracked in pyproject

| Attribute | Detail |
|:----------|:-------|
| **File** | `.github/workflows/ci.yml` line 28 |
| **Current** | `pip install ruff mypy pytest pytest-cov` — hardcoded in CI. |
| **Fix** | Pin these in a dev requirements file or `[project.optional-dependencies]` in `pyproject.toml`. |

---

### L4. `tests/__init__.py` — Only a placeholder

| Attribute | Detail |
## 5. Summary by SE Task

| WBS Task | JIRA ID | Files | Status | Issues |
|:---------|:--------|:------|:------:|:-------|
| **P1-1** Repo scaffold | RAG-101 | `.gitignore`, `pyproject.toml` | Needs fix | **C1** (build-backend broken), **M4** (no setup.py shim) |
| **P1-2** requirements.txt | RAG-102 | `requirements.txt` | Needs fix | **H2** (no version pinning) |
| **P1-3** CI configuration | RAG-103 | `.github/workflows/ci.yml` | Needs fix | **H3** (mypy over-permissive), **L3** (dev deps not tracked) |
| **P1-4** Config module | RAG-104 | `src/config.py`, `config/keyword_filters.yaml` | Needs fix | **C2**, **C3**, **C4**, **H5**, **M2** |
| **P3-1** Search protocol | RAG-301 | `src/search/base.py` | Created | -- |
| **P3-2** DuckDuckGo | RAG-302 | `src/search/duckduckgo.py` | Created | **M3** (minor) |
| **P3-3** TTL cache | RAG-303 | `src/cache/ttl_cache.py` | Created | -- |
| **P3-4** Error handler | RAG-304 | `src/exceptions.py` | Needs fix | **M1** (missing LLMError) |
| **P3-5** CLI entry | RAG-305 | `src/ui/cli.py` | Needs fix | **H4** (formatting) |
| **P3-6** Audit logger | RAG-306 | `src/audit.py` | Created | -- |
| **P3-7** Async wiring | RAG-307 | -- | Not started | Shared SE+FDE task |
| **P4-1** README | RAG-401 | `README.md` | Needs fix | **M5**, **L2** |

---

## 6. Traceability Matrix

### Functional Requirements (FR)

| Requirement | Description | Covered? | SE File(s) |
|:-----------|:------------|:--------:|:-----------|
| **FR-01** | Query Intent Detection | Partial | `config/keyword_filters.yaml` — schema misaligned (C3, C4); regex broken (C2) |
| **FR-02** | Autonomous Web Search | Yes | `src/search/duckduckgo.py` |
| **FR-03** | Retrieval & Context Injection | N/A (AI FDE) | AI FDE scope |
| **FR-04** | Grounded Answer Synthesis | N/A (AI FDE) | AI FDE scope |
| **FR-05** | Source Citation | Partial (UI) | `src/ui/cli.py` formatting ready |
| **FR-06** | Search Result Structuring | Yes | `src/search/base.py:SearchResult` (title, snippet, url) |

### Non-Functional Requirements (NFR)

| Requirement | Description | Covered? | SE File(s) |
|:-----------|:------------|:--------:|:-----------|
| **NFR-01** | Performance (<= 15 s) | Yes | `src/cache/ttl_cache.py`, `src/config.py` budget fields |
| **NFR-02** | Graceful Degradation | Partial | `src/exceptions.py` — LLMError missing (M1) |
| **NFR-03** | Privacy & Data Sovereignty | Yes | `src/audit.py` — all local, no PII outbound |
| **NFR-04** | Zero API Cost | Yes | DuckDuckGo keyless; Ollama local |
| **NFR-05** | Usability (CLI) | Yes | `src/ui/cli.py` — argparse, help, interactive |
| **NFR-06** | Maintainability | Partial | Search protocol swappable; build broken (C1) |
| **NFR-07** | Offline Readiness | N/A (AI FDE) | AI FDE scope |

---

## 7. Priority Order for Fixes

### Sprint 1 — Blockers (must fix before any other work)

| Priority | Issue | File(s) | Effort |
|:--------:|:------|:--------|:------:|
| **P0** | **C1** — Fix `build-backend` in `pyproject.toml` | `pyproject.toml` | 1 min |
| **P0** | **C2** — Fix regex escaping in YAML | `config/keyword_filters.yaml` | 5 min |
| **P0** | **C3** — Resolve YAML schema alignment (architecture vs LLD) | `config/keyword_filters.yaml` + docs | 30 min |
| **P0** | **C4** — Align `load_keyword_config()` with chosen schema | `src/config.py` | 10 min |

### Sprint 1 — High

| Priority | Issue | File(s) | Effort |
|:--------:|:------|:--------|:------:|
| **P1** | **H1** — Fix ruff config duplication | `pyproject.toml` | 2 min |
| **P1** | **H2** — Pin requirements versions + add dev deps | `requirements.txt` (+ optional `pyproject.toml`) | 10 min |
| **P1** | **H3** — Remove over-permissive mypy flag | `.github/workflows/ci.yml` | 2 min |
| **P1** | **H4** — Fix PEP 8 blank lines in cli.py | `src/ui/cli.py` | 3 min |
| **P1** | **H5** — Move import to top of config.py | `src/config.py` | 2 min |

### Sprint 2 — Medium

| Priority | Issue | File(s) | Effort |
|:--------:|:------|:--------|:------:|
| **P2** | **M1** — Add LLMError to exceptions.py | `src/exceptions.py` | 2 min |
| **P2** | **M2** — Fix unused parameter in config.py | `src/config.py` | 1 min |
| **P2** | **M3** — Optional: annotate DuckDuckGoSearch | `src/search/duckduckgo.py` | 5 min |
| **P2** | **M4** — Add setup.py shim | `setup.py` | 1 min |
| **P2** | **M5** — Fix README project structure | `README.md` | 5 min |

### Sprint 3 — Low (nice to have)

| Priority | Issue | File(s) | Effort |
|:--------:|:------|:--------|:------:|
| **P3** | **L1** — Add version to `src/__init__.py` | `src/__init__.py` | 1 min |
| **P3** | **L2** — Add troubleshooting section | `README.md` | 15 min |
| **P3** | **L3** — Track dev deps in pyproject | `.github/workflows/ci.yml` + `pyproject.toml` | 5 min |
| **P3** | **L4** — Add conftest.py fixtures (optional) | `tests/conftest.py` | 30 min |

---

*End of review report — 2026-11-07*