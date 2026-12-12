"""UI package — exports CLI and web server entry points."""

from src.ui.cli import format_response, parse_args, run_cli
from src.ui.server import create_app, start_server

__all__ = [
    "run_cli",
    "format_response",
    "parse_args",
    "create_app",
    "start_server",
]
