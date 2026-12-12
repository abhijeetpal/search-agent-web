"""Fallback chain of search providers."""

from __future__ import annotations

import logging

from src.exceptions import SearchError
from src.search.base import SearchProvider, SearchResult

logger = logging.getLogger(__name__)


class FallbackSearch:
    """Try providers in order; return the first non-empty result list.

    Raises ``SearchError`` only if every provider failed.  If some provider
    answered with zero results (and none failed afterwards), ``[]`` is returned.
    """

    def __init__(self, providers: list[SearchProvider]) -> None:
        self._providers = providers

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        errors: list[str] = []
        answered_empty = False
        for provider in self._providers:
            try:
                results = provider.search(query, top_k=top_k)
            except SearchError as exc:
                logger.warning("Search provider %s failed: %s", type(provider).__name__, exc)
                errors.append(str(exc))
                continue
            if results:
                return results
            answered_empty = True
        if answered_empty:
            return []
        raise SearchError("; ".join(errors) or "No search provider available")

    def close(self) -> None:
        for p in self._providers:
            close = getattr(p, "close", None)
            if callable(close):
                close()
