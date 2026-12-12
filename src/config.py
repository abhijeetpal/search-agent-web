"""Central configuration module.

Provides immutable Settings dataclass loaded from YAML + environment variables.
Also exposes KeywordFilterConfig for the intent-detection subsystem.

Usage:
    from src.config import load_settings, Settings
    settings = load_settings()

Schema note:
    The ``KeywordFilterConfig`` dataclass and ``config/keyword_filters.yaml``
    use a **flat** schema (e.g. ``realtime_exact_phrases``, ``parametric_regex_patterns``).
    This is the **canonical schema** for the implementation. The nested schema shown
    in ``docs/architecture.md §9.1`` (``parametric:`` / ``real_time:`` / ``regex_overrides:``)
    is a higher-level design reference; deploy the flat schema below.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml

from src.exceptions import ConfigError


# ──────────────────────────────────────────────
def load_settings(
    yaml_path: str | None = None,
    env_prefix: str = "RAG_",
) -> Settings:
    """Load settings from YAML, then overlay environment variables.

    Args:
        yaml_path:  Path to a YAML config file.  If ``None``, defaults to
                    ``config/settings.yaml`` (the project-wide settings file).
        env_prefix: Prefix used for environment-variable overrides (default ``RAG_``).

    Returns:
        A frozen ``Settings`` instance.

    Raises:
        ConfigError: If the YAML file exists but cannot be parsed.
    """
    raw: dict[str, Any] = {}

    # 1. Load YAML if provided and exists
    if yaml_path is None:
        # Default to config/settings.yaml relative to this file's project root
        default_path = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
        if default_path.is_file():
            yaml_path = str(default_path)
    if yaml_path is not None:
        path = Path(yaml_path)
        if path.is_file():
            with path.open(encoding="utf-8") as fh:
                try:
                    data = yaml.safe_load(fh) or {}
                except yaml.YAMLError as exc:
                    raise ConfigError(
                        f"Failed to parse YAML config {yaml_path}: {exc}",
                    ) from exc
            # Flatten nested keys: "llm.model_name" -> raw["llm_model_name"]
            for key, value in _flatten_yaml(data).items():
                raw[key] = value

    # 2. Overlay environment variables
    for env_key, env_val in os.environ.items():
        if env_key.startswith(env_prefix):
            settings_key = env_key[len(env_prefix):].lower()
            raw[settings_key] = _coerce_env_value(settings_key, env_val)

    # 3. Build Settings, applying raw overrides on top of defaults
    field_map = {f.name: f for f in fields(Settings)}
    kwargs: dict[str, Any] = {}
    for key, val in raw.items():
        if key in field_map:
            kwargs[key] = val

    return Settings(**kwargs)


# ──────────────────────────────────────────────
#  KeywordFilterConfig
# ──────────────────────────────────────────────


@dataclass(frozen=True)
class KeywordFilterConfig:
    """Configuration loaded from ``config/keyword_filters.yaml``.

    This is the **canonical schema** for the keyword-filter subsystem.
    Field names use a flat convention (e.g. ``realtime_exact_phrases``)
    matching the YAML keys in ``config/keyword_filters.yaml``.

    .. note::
        ``min_matches`` here and ``Settings.min_matches_for_parametric_skip``
        serve the same purpose. The YAML value is used by ``KeywordFilter``;
        the ``Settings`` field is available for environment-based overrides
        (``RAG_MIN_MATCHES_FOR_PARAMETRIC_SKIP``). When both differ, the
        value passed to ``load_keyword_config()`` wins — see that function's
        ``min_matches`` parameter for details.
    """

    parametric_exact_phrases: tuple[str, ...] = ()
    parametric_single_words: tuple[str, ...] = ()
    realtime_exact_phrases: tuple[str, ...] = ()
    realtime_single_words: tuple[str, ...] = ()
    min_matches: int = 1
    parametric_regex_patterns: tuple[str, ...] = ()
    realtime_regex_patterns: tuple[str, ...] = ()
    realtime_strong_words: tuple[str, ...] = ()


def load_keyword_config(
    yaml_path: str = "config/keyword_filters.yaml",
    min_matches: int | None = None,
) -> KeywordFilterConfig:
    """Load keyword-filter configuration from a YAML file.

    Args:
        yaml_path:  Path to the YAML file.
        min_matches: Optional override for the ``min_matches`` threshold.
                     When ``None`` (default), the value is read from the
                     YAML file.  Pass a value to let callers enforce the
                     setting from ``Settings.min_matches_for_parametric_skip``
                     or an environment variable.

    Returns:
        A ``KeywordFilterConfig`` instance.

    Raises:
        ConfigError: If the file cannot be read or parsed.
    """
    path = Path(yaml_path)
    if not path.is_file():
        raise ConfigError(f"Keyword filters file not found: {yaml_path}")

    with path.open(encoding="utf-8") as fh:
        try:
            data = yaml.safe_load(fh) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"Failed to parse {yaml_path}: {exc}") from exc

    kw = data.get("keyword_filters", data)

    def _tuple(key: str) -> tuple[str, ...]:
        val = kw.get(key, [])
        if isinstance(val, list):
            return tuple(str(v) for v in val)
        return ()

    return KeywordFilterConfig(
        parametric_exact_phrases=_tuple("parametric_exact_phrases"),
        parametric_single_words=_tuple("parametric_single_words"),
        realtime_exact_phrases=_tuple("realtime_exact_phrases"),
        realtime_single_words=_tuple("realtime_single_words"),
        min_matches=int(min_matches if min_matches is not None else kw.get("min_matches", 1)),
        parametric_regex_patterns=_tuple("parametric_regex_patterns"),
        realtime_regex_patterns=_tuple("realtime_regex_patterns"),
        realtime_strong_words=_tuple("realtime_strong_words"),
    )


# ──────────────────────────────────────────────
#  Internal helpers
# ──────────────────────────────────────────────


def _flatten_yaml(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten a nested dict so that ``{'llm': {'model_name': 'foo'}}``
    becomes ``{'llm_model_name': 'foo'}``."""
    result: dict[str, Any] = {}
    for key, val in data.items():
        flat_key = f"{prefix}{key}" if not prefix else f"{prefix}_{key}"
        if isinstance(val, dict):
            result.update(_flatten_yaml(val, flat_key))
        else:
            result[flat_key] = val
    return result


def _coerce_env_value(_key: str, val: str) -> Any:
    """Best-effort conversion of env-var string to the expected Python type."""
    # Booleans
    if val.lower() in ("true", "1", "yes"):
        return True
    if val.lower() in ("false", "0", "no"):
        return False
    # Integers
    if val.isdigit() or (val.startswith("-") and val[1:].isdigit()):
        return int(val)
    # Floats
    if re.match(r"^-?\d+\.\d+$", val):
        return float(val)
    # Strings
    return val


# ──────────────────────────────────────────────
#  Settings dataclass
# ──────────────────────────────────────────────


@dataclass(frozen=True)
class Settings:
    """Immutable application-wide configuration.

    Values are loaded from (in priority order):
      1. YAML config file  (lowest priority)
      2. Environment variables with prefix ``RAG_``  (overrides YAML)
      3. Hard-coded defaults in this dataclass
    """

    # --- LLM ---
    ollama_base_url: str = "http://localhost:11434"
    llm_model_name: str = "gemma4:e4b"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 2048
    llm_num_ctx: int = 4096  # Context window size (tokens)
    llm_quantisation: str = "Q4_K_M"  # Ollama model quantisation level (NFR-11)
    answer_max_tokens: int = 400  # Cap on answer length (~300 words); keeps replies within the latency budget
    llm_think: bool = False  # Let "thinking" models reason before answering (slow; off by default)
    llm_keep_alive: str = "30m"  # Keep the model resident between requests
    llm_warmup: bool = True  # Pre-load the model when the web server starts

    # --- Intent detection ---
    keyword_filters_path: str = "config/keyword_filters.yaml"
    min_matches_for_parametric_skip: int = 1
    # ^^ Used by ``load_keyword_config(..., min_matches=...)`` to override
    #    the YAML file's ``min_matches``.  Environment variable:
    #    ``RAG_MIN_MATCHES_FOR_PARAMETRIC_SKIP``.

    # --- Cache ---
    cache_default_ttl_seconds: int = 300
    cache_max_size: int = 256
    cache_semantic_threshold: float = 0.92  # Cosine-similarity threshold (FR-08)
    cache_semantic_max_entries: int = 50  # Semantic cache size bound

    # --- Search ---
    search_top_k: int = 5
    search_timeout_seconds: float = 5.0
    searxng_url: str = ""  # Optional SearXNG base URL used as a fallback provider
    fetch_pages: int = 2  # Top-N result pages to download for full-text context (0 = off)
    fetch_timeout_seconds: float = 3.0
    fetch_max_chars: int = 1200  # Max extracted characters kept per page

    # --- Conversation ---
    history_max_turns: int = 3  # Prior turns sent with a request (follow-up support)

    # --- UI ---
    ui_stream: bool = True
    ui_show_citations: bool = True

    # --- Web UI (Phase 3, FR-11) ---
    web_host: str = "localhost"  # Bind address for ASGI server
    web_port: int = 8080  # Port for ASGI server
    web_cors_origin: str = ""  # CORS origin (empty = localhost only)

    # --- Logging ---
    log_level: str = "INFO"
    log_file: str = ""  # empty = stderr only
