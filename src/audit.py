"""Local audit logger (NFR-03 — no PII outbound).

Logs pipeline events to a local file so that operators can inspect,
troubleshoot, or audit behaviour without sending any data to external
services.

All log entries are written **only** to the local filesystem.  No data
is transmitted over the network.
"""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from typing import TextIO

# Module-level logger instance (lazily configured)
_logger: logging.Logger | None = None
_logger_lock: threading.Lock = threading.Lock()


class _StderrHandler(logging.StreamHandler):
    """Stream handler that always writes to the *current* ``sys.stderr``.

    A plain ``StreamHandler`` binds the stream at construction time, so
    anything that later swaps ``sys.stderr`` (pytest capture, embedding
    applications) would be bypassed by an already-created logger.
    """

    def __init__(self) -> None:
        super().__init__(sys.stderr)

    @property  # type: ignore[override]
    def stream(self) -> TextIO:
        return sys.stderr

    @stream.setter
    def stream(self, _value: TextIO) -> None:  # StreamHandler.__init__ assigns it
        pass


def get_audit_logger(
    name: str = "search_agent",
    level: str = "INFO",
    log_file: str = "",
    stream: TextIO | None = None,
) -> logging.Logger:
    """Return a configured audit logger instance.

    The logger writes structured (but PII-free) entries to stderr and,
    optionally, to a log file.

    Args:
        name:     Logger name (default ``"search_agent"``).
        level:    Log level string (``"DEBUG"``, ``"INFO"``, ``"WARNING"``, …).
        log_file: Optional path to a log file.  If empty, stderr-only.
        stream:   Output stream (defaults to ``sys.stderr``).

    Returns:
        A configured ``logging.Logger`` instance.
    """
    global _logger

    # Fast path: already initialised — no lock needed for the read.
    if _logger is not None:
        return _logger

    with _logger_lock:
        # Double-check after acquiring the lock to handle racy arrivals.
        if _logger is not None:
            return _logger

        logger = logging.getLogger(name)
        logger.setLevel(getattr(logging, level.upper(), logging.INFO))
        logger.propagate = False

        fmt = logging.Formatter(
            "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        # Console handler (always stderr)
        console = logging.StreamHandler(stream) if stream is not None else _StderrHandler()
        console.setFormatter(fmt)
        logger.addHandler(console)

        # File handler (optional)
        if log_file:
            path = Path(log_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            fh = logging.FileHandler(str(path), encoding="utf-8")
            fh.setFormatter(fmt)
            logger.addHandler(fh)

        _logger = logger
        return logger


def log_pipeline_event(
    event: str,
    details: str = "",
    level: str = "INFO",
) -> None:
    """Log a structured pipeline event.

    This is a convenience wrapper that ensures the logger is initialised
    with defaults before writing the entry.

    Args:
        event:   Short event name (e.g. ``"search_failure"``, ``"cache_hit"``).
        details: Optional human-readable description.
        level:   Log level (default ``"INFO"``).
    """
    logger = get_audit_logger()
    msg = f"[{event}] {details}" if details else f"[{event}]"
    log_fn = getattr(logger, level.lower(), logger.info)
    log_fn(msg)
