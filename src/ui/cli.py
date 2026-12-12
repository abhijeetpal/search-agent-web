"""CLI entry point for the Local Web Search RAG Agent.

Provides ``parse_args`` for argument parsing and ``run_cli`` as the main
loop (single-query or interactive mode).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from src.config import Settings

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
#  Response formatting
# ------------------------------------------------------------------


def format_response(
    answer: str,
    citations: list[tuple[str, str]] | None = None,
    show_citations: bool = True,
) -> str:
    """Format the final answer for CLI display.

    Args:
        answer:         The grounded answer text.
        citations:      Optional list of ``(title, url)`` tuples.
        show_citations: Whether to append the citations block.

    Returns:
        A formatted string ready for ``print()``.
    """
    lines: list[str] = []

    if answer:
        lines.append(answer.strip())

    if show_citations and citations:
        if lines:
            lines.append("")
        lines.append("-- Sources --")
        for title, url in citations:
            if url:
                base = f"  * {title or url}\n    {url}"
            else:
                base = f"  * {title or url}"
            lines.append(base)

    return "\n".join(lines).strip()


# ------------------------------------------------------------------
#  Argument parsing
# ------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments.

    Args:
        argv: Argument list (defaults to ``sys.argv[1:]``).

    Returns:
        Parsed namespace with fields: ``query``, ``model``, ``stream``,
        ``config``, ``verbose``.
    """
    parser = argparse.ArgumentParser(
        prog="search-agent",
        description="Local Web Search RAG Agent - query with real-time web augmentation",
        epilog='Example: search-agent "what is the latest news on AI?" --stream',
    )

    parser.add_argument(
        "query",
        nargs="?",
        help="Direct query (omit for interactive mode)",
    )
    parser.add_argument(
        "--model", "-m",
        default=None,
        help="Ollama model name (overrides config)",
    )
    parser.add_argument(
        "--stream", "-s",
        action="store_true",
        default=None,
        dest="stream",
        help="Enable streaming output",
    )
    parser.add_argument(
        "--no-stream",
        action="store_false",
        dest="stream",
        help="Disable streaming output",
    )
    parser.add_argument(
        "--config", "-c",
        default="config/keyword_filters.yaml",
        help="Path to keyword-filters YAML file",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )

    return parser.parse_args(argv)


# ------------------------------------------------------------------
#  Single-query execution
# ------------------------------------------------------------------


def _execute_single(
    settings: Settings,
    args: argparse.Namespace,
    query: str,
    history: list[dict[str, str]] | None = None,
) -> str:
    """Execute a single query, streaming the answer; returns the answer text."""
    from src.agent.graph import run_agent

    streamed = {"any": False}

    def on_token(tok: str) -> None:
        streamed["any"] = True
        sys.stdout.write(tok)
        sys.stdout.flush()

    answer = ""
    try:
        print(f"\nQuery: {query}")
        kwargs: dict[str, object] = {}
        if history:
            kwargs["history"] = history
        result = run_agent(
            query, settings,
            on_token=on_token if settings.ui_stream else None,
            **kwargs,  # type: ignore[arg-type]
        )
        answer = result.get("answer", "")
        citations = result.get("citations", [])
        if streamed["any"]:
            # The answer is already on screen; only append the sources block.
            sources = format_response("", citations, settings.ui_show_citations)
            print(f"\n\n{sources}" if sources else "")
        else:
            print(format_response(answer, citations, settings.ui_show_citations))
    except Exception as exc:
        logger.error("Query failed: %s", exc, exc_info=True)
        print("An error occurred while processing your query.")
        print(f"Details: {exc}")
    print()
    return answer


# ------------------------------------------------------------------
#  Interactive loop
# ------------------------------------------------------------------


def _run_interactive(settings: Settings, args: argparse.Namespace) -> None:
    """Run an interactive REPL session."""
    print("Local Web Search RAG Agent  (type '/quit' to exit)")
    print("-" * 50)

    history: list[dict[str, str]] = []
    while True:
        try:
            prompt = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not prompt:
            continue
        if prompt.lower() in ("/quit", "/exit", "/q"):
            break

        t0 = time.monotonic()
        answer = _execute_single(settings, args, prompt, history)
        history.extend([
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": answer[:600]},
        ])
        del history[:-(2 * max(1, settings.history_max_turns))]
        elapsed = time.monotonic() - t0
        logger.debug("Query completed in %.2f s", elapsed)


# ------------------------------------------------------------------
#  Main entry
# ------------------------------------------------------------------


def run_cli(settings: Settings, args: argparse.Namespace) -> None:
    """Run the CLI - interactive loop or single-query mode.

    Args:
        settings: Application settings.
        args:     Parsed CLI arguments.
    """
    query = args.query

    if query:
        _execute_single(settings, args, query)
    else:
        _run_interactive(settings, args)


def _build_settings(args: argparse.Namespace) -> Settings:
    """Build a ``Settings`` instance from CLI args + config."""
    from src.config import load_settings

    settings = load_settings(yaml_path=args.config)

    # CLI overrides
    overrides: dict[str, object] = {}
    if args.model:
        overrides["llm_model_name"] = args.model
    if args.stream is not None:
        overrides["ui_stream"] = args.stream
    if args.verbose:
        overrides["log_level"] = "DEBUG"

    if overrides:
        base = {f.name: getattr(settings, f.name)
                for f in settings.__class__.__dataclass_fields__.values()}
        base.update(overrides)
        settings = Settings(**base)

    return settings


def main() -> None:
    """Top-level entry point (called from ``python -m src``)."""
    args = parse_args()
    settings = _build_settings(args)

    # Configure logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    run_cli(settings, args)


if __name__ == "__main__":
    main()
