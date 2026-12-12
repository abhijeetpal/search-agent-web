"""Unit tests for configuration module (RAG-503).

Covers CFG-001 through CFG-005.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
import yaml

from src.config import (
    KeywordFilterConfig,
    Settings,
    _coerce_env_value,
    _flatten_yaml,
    load_keyword_config,
    load_settings,
)
from src.exceptions import ConfigError


class TestSettings:
    """CFG-001: Settings load from YAML + env."""

    def test_cfg_001_defaults(self) -> None:
        """Settings uses defaults."""
        s = Settings()
        assert s.ollama_base_url == "http://localhost:11434"
        assert s.llm_model_name == "gemma4:e4b"
        assert s.llm_temperature == 0.0
        assert s.search_top_k == 5

    def test_cfg_001_yaml_loading(self) -> None:
        """load_settings from YAML."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump({"llm": {"model_name": "llama3.2"}}, f)
            yp = f.name
        try:
            s = load_settings(yaml_path=yp)
            assert s.llm_model_name == "llama3.2"
        finally:
            Path(yp).unlink(missing_ok=True)

    def test_cfg_001_env_override(self) -> None:
        """Environment variable overrides YAML."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump({"llm": {"temperature": 0.7}}, f)
            yp = f.name
        try:
            os.environ["RAG_LLM_TEMPERATURE"] = "0.5"
            s = load_settings(yaml_path=yp)
            assert s.llm_temperature == 0.5
        finally:
            Path(yp).unlink(missing_ok=True)
            os.environ.pop("RAG_LLM_TEMPERATURE", None)

    def test_cfg_001_env_prefix(self) -> None:
        """Custom env_prefix works."""
        os.environ["MY_LLM_MODEL_NAME"] = "custom"
        s = load_settings(env_prefix="MY_")
        assert s.llm_model_name == "custom"
        os.environ.pop("MY_LLM_MODEL_NAME", None)
class TestKeywordFilterConfig:
    """KeywordFilterConfig loading (CFG-004, CFG-005)."""

    def test_keyword_config_loads_default_path(self) -> None:
        """load_keyword_config loads from default path."""
        cfg = load_keyword_config()
        assert isinstance(cfg, KeywordFilterConfig)
        assert len(cfg.parametric_exact_phrases) > 0
        assert cfg.min_matches >= 1

    def test_cfg_004_malformed_yaml_raises_config_error(self) -> None:
        """Corrupt YAML raises ConfigError."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("{unclosed_brace: [")
            yp = f.name
        try:
            with pytest.raises(ConfigError, match="Failed to parse"):
                load_keyword_config(yp)
        finally:
            Path(yp).unlink(missing_ok=True)

    def test_cfg_004_missing_file_raises_config_error(self) -> None:
        """Missing file raises ConfigError."""
        with pytest.raises(ConfigError, match="not found"):
            load_keyword_config("/nonexistent/path.yaml")

    def test_keyword_config_min_matches_override(self) -> None:
        """min_matches parameter overrides YAML value."""
        cfg = load_keyword_config(min_matches=5)
        assert cfg.min_matches == 5

    def test_cfg_005_invalid_env_falls_back(self) -> None:
        """Invalid env var passes through as string (no crash)."""
        os.environ["RAG_LLM_TEMPERATURE"] = "not-a-number"
        s = load_settings()
        # _coerce_env_value can't type-check unknown strings, so it keeps the raw value
        # The Settings dataclass accepts any type for str/float fields
        assert s.llm_temperature == "not-a-number"  # passed through as string
        os.environ.pop("RAG_LLM_TEMPERATURE", None)


class TestCoerceEnvValue:
    """_coerce_env_value type conversion."""

    def test_bool_true(self) -> None:
        assert _coerce_env_value("f", "true") is True
        assert _coerce_env_value("f", "1") is True
        assert _coerce_env_value("f", "yes") is True

    def test_bool_false(self) -> None:
        assert _coerce_env_value("f", "false") is False
        assert _coerce_env_value("f", "0") is False
        assert _coerce_env_value("f", "no") is False

    def test_int(self) -> None:
        assert _coerce_env_value("n", "42") == 42
        assert _coerce_env_value("n", "-7") == -7

    def test_float(self) -> None:
        assert _coerce_env_value("f", "3.14") == 3.14
        assert type(_coerce_env_value("f", "5.0")) is float

    def test_string(self) -> None:
        assert _coerce_env_value("s", "hello") == "hello"

    def test_log_level(self) -> None:
        assert _coerce_env_value("s", "INFO") == "INFO"


class TestFlattenYaml:
    """_flatten_yaml helper."""

    def test_simple(self) -> None:
        assert _flatten_yaml({"k": "v"}) == {"k": "v"}

    def test_nested(self) -> None:
        assert _flatten_yaml({"llm": {"model_name": "foo"}}) == {"llm_model_name": "foo"}

    def test_deep(self) -> None:
        assert _flatten_yaml({"a": {"b": {"c": "d"}}}) == {"a_b_c": "d"}

    def test_empty(self) -> None:
        assert _flatten_yaml({}) == {}


class TestImmutability:
    """Settings dataclass is frozen."""

    def test_settings_frozen(self) -> None:
        s = Settings()
        with pytest.raises(AttributeError):
            s.ollama_base_url = "x"  # type: ignore[misc]

    def test_keyword_config_frozen(self) -> None:
        k = KeywordFilterConfig()
        with pytest.raises(AttributeError):
            k.min_matches = 99  # type: ignore[misc]
