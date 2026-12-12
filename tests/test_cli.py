"""Unit tests for CLI entry point (RAG-503).

Covers CLI-001 through CLI-006.
"""
from __future__ import annotations

import pytest

from src.ui.cli import format_response, parse_args


class TestCliParseArgs:
    """CLI-001, CLI-004, CLI-005: Argument parsing."""

    def test_cli_001_single_query_mode(self) -> None:
        """CLI accepts query as positional argument."""
        args = parse_args(["test query"])
        assert args.query == "test query"

    def test_cli_002_interactive_mode(self) -> None:
        """CLI without query returns query=None (interactive)."""
        args = parse_args([])
        assert args.query is None

    def test_cli_004_help_output(self) -> None:
        """parse_args handles --help (SystemExit expected)."""
        with pytest.raises(SystemExit):
            parse_args(["--help"])

    def test_cli_005_model_override(self) -> None:
        """'--model' flag overrides default."""
        args = parse_args(["-m", "llama3.2", "query"])
        assert args.model == "llama3.2"

    def test_cli_005_model_without_query(self) -> None:
        """'--model' works without query (interactive)."""
        args = parse_args(["-m", "llama3.2"])
        assert args.model == "llama3.2"

    def test_stream_no_stream_mutual(self) -> None:
        """--stream and --no-stream set stream correctly."""
        args_stream = parse_args(["--stream", "q"])
        assert args_stream.stream is True
        args_no = parse_args(["--no-stream", "q"])
        assert args_no.stream is False
        args_default = parse_args(["q"])
        assert args_default.stream is None

    def test_config_flag(self) -> None:
        """'--config' sets custom config path."""
        args = parse_args(["-c", "/custom/path.yaml", "q"])
        assert args.config == "/custom/path.yaml"

    def test_verbose_flag(self) -> None:
        """'--verbose' sets verbose flag."""
        args = parse_args(["-v", "q"])
        assert args.verbose is True
        args2 = parse_args(["q"])
        assert args2.verbose is False


class TestFormatResponse:
    """CLI-003: Citation formatting."""

    def test_cli_003_citations_rendered(self) -> None:
        """format_response renders sources block with URL."""
        output = format_response("Answer", [("Title", "https://ex.com")], show_citations=True)
        assert "-- Sources --" in output
        assert "* Title" in output
        assert "https://ex.com" in output

    def test_format_response_no_citations(self) -> None:
        """Without citations flag, sources block omitted."""
        output = format_response("Answer", [("T", "U")], show_citations=False)
        assert "-- Sources --" not in output

    def test_format_response_empty_citations(self) -> None:
        """With citations=None or empty list, no sources block."""
        output = format_response("Answer", None)
        assert "-- Sources --" not in output
        output2 = format_response("Answer", [])
        assert "-- Sources --" not in output2

    def test_format_response_empty_answer(self) -> None:
        """Empty answer with citations still shows sources."""
        output = format_response("", [("T", "U")], show_citations=True)
        # The sources block is shown even when answer is empty
        assert "-- Sources --" in output
        assert "* T" in output

    def test_format_response_empty_answer_no_citations(self) -> None:
        """Empty answer without citations returns empty string."""
        assert format_response("") == ""
        assert format_response("", show_citations=False) == ""

    def test_format_response_no_url(self) -> None:
        """Citation without URL still shows title."""
        output = format_response("Answer", [("Just Title", "")], show_citations=True)
        assert "* Just Title" in output
        assert "-- Sources --" in output
