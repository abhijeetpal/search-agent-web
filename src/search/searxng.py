"""SearXNG search provider (optional self-hosted fallback)."""

from __future__ import annotations

import httpx

from src.exceptions import SearchError
from src.search.base import SearchResult


class SearxngSearch:
    """Query a SearXNG instance's JSON API (``/search?format=json``)."""

    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        self._base = base_url.rstrip("/")
        self._client = httpx.Client(timeout=httpx.Timeout(timeout), follow_redirects=True)

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        try:
            resp = self._client.get(
                f"{self._base}/search", params={"q": query, "format": "json"}
            )
            if resp.status_code != 200:
                raise SearchError(f"SearXNG returned HTTP {resp.status_code}")
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SearchError(f"SearXNG search failed: {exc}") from exc
        return [
            SearchResult(
                title=str(r.get("title", "")).strip(),
                snippet=str(r.get("content", "")).strip(),
                url=str(r.get("url", "")).strip(),
            )
            for r in data.get("results", [])[:top_k]
        ]

    def close(self) -> None:
        self._client.close()
