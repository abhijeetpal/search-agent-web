"""Package entry point — ``python -m src``.

Delegates to ``src.ui.cli.main`` for CLI argument parsing and execution.
When ``--server`` or ``-w`` flag is passed, starts the web UI server instead.
"""

from __future__ import annotations

import argparse
import sys


def main() -> None:
    """CLI or Web UI entry point dispatcher."""
    from src.net import use_system_trust_store

    use_system_trust_store()
    parser = argparse.ArgumentParser(
        prog="python -m src",
        description="Local Web Search RAG Agent",
        add_help=False,
    )
    parser.add_argument(
        "--server", "-w",
        action="store_true",
        help="Start the web UI server (instead of CLI)",
    )
    parser.add_argument(
        "--port", "-p",
        type=int,
        default=None,
        help="Web server port (default: 8080)",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Web server bind address (default: localhost)",
    )

    args, remaining = parser.parse_known_args()

    if args.server:
        from src.config import Settings, load_settings
        from src.ui.server import start_server

        settings = load_settings()
        overrides: dict[str, object] = {}
        if args.port is not None:
            overrides["web_port"] = args.port
        if args.host is not None:
            overrides["web_host"] = args.host

        if overrides:
            base = {f.name: getattr(settings, f.name)
                    for f in settings.__class__.__dataclass_fields__.values()}
            base.update(overrides)
            settings = Settings(**base)

        start_server(settings)
    else:
        sys.argv = [sys.argv[0], *remaining]
        from src.ui.cli import main as cli_main
        cli_main()


if __name__ == "__main__":
    main()
