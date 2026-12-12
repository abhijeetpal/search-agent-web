"""Search provider interfaces and data structures.

Provides the abstract ``SearchProvider`` protocol and the ``SearchResult``
dataclass that all concrete providers must implement.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SearchResult:
    """A single structured search result.

    Attributes:
        title:   Result title.
        snippet: Text snippet / excerpt from the page.
        url:     Fully qualified page URL.
        content: Optional main-text extracted from the page itself (empty
                 when page fetching is disabled or failed).
    """

    title: str
    snippet: str
    url: str
    content: str = ""


class SearchProvider(Protocol):
    """Protocol for swappable search backends.

    Any concrete provider must implement ``search(query, top_k)`` and
    return a list of ``SearchResult`` instances.
    """

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        """Execute a search query and return structured results.

        Args:
            query:  The search query string.
            top_k:  Maximum number of results to return.

        Returns:
            A list of ``SearchResult`` instances (may be empty).

        Raises:
            SearchError: On network / API / rate-limit failures.
        """
        ...
