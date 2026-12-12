"""DuckDuckGo search provider.
Uses httpx directly to call DuckDuckGo's HTML endpoint.
Bypasses the duckduckgo-search library (v8.x incompatibility).
"""
from __future__ import annotations

import html as html_module
import re
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from src.exceptions import SearchError
from src.search.base import SearchResult

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
_SEARCH_URL = "https://html.duckduckgo.com/html/"


def _clean_url(href: str) -> str:
    """Resolve DuckDuckGo redirect links (``//duckduckgo.com/l/?uddg=<url>``)."""
    href = html_module.unescape(href).strip()
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg")
        if target:
            return unquote(target[0])
    return href


def _is_challenge(html_text: str) -> bool:
    """Detect DuckDuckGo's bot-challenge page (no results, 'anomaly' form)."""
    return "anomaly-modal" in html_text or "anomaly.js" in html_text


def _parse_ddg_html(html_text: str) -> list[dict[str, str]]:
    """Parse DuckDuckGo HTML search results."""
    results: list[dict[str, str]] = []
    title_pat = re.compile(
        r'<a[^>]+class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.DOTALL,
    )
    snippet_pat = re.compile(
        r'class="result__snippet"[^>]*>(.*?)</a>', re.DOTALL,
    )
    titles = list(title_pat.finditer(html_text))
    snippets = list(snippet_pat.finditer(html_text))

    for i, t in enumerate(titles):
        url = _clean_url(t.group(1))
        title = re.sub(r"<[^>]+>", "", t.group(2)).strip()
        title = html_module.unescape(title)
        snippet = ""
        if i < len(snippets):
            snippet = re.sub(r"<[^>]+>", "", snippets[i].group(1)).strip()
            snippet = html_module.unescape(snippet)
        results.append({"title": title, "snippet": snippet, "url": url})

    if not results:
        links = re.findall(
            r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>',
            html_text, re.DOTALL,
        )
        seen: set[str] = set()
        for url, text in links:
            if url in seen or not url.startswith("http"):
                continue
            seen.add(url)
            title = re.sub(r"<[^>]+>", "", text).strip()
            title = html_module.unescape(title)
            if title and len(title) > 10:
                results.append({"title": title, "snippet": "", "url": url})
                if len(results) >= 8:
                    break
    return results


# DuckDuckGo answers HTTP 202 ("throttled") when requests come too fast.  All
# searches in this process share one pacing lock so bursts are spread out.
_MIN_INTERVAL_SECONDS = 1.5
_RETRY_BACKOFF_SECONDS = (1.0, 2.5)  # sleeps before attempt 2 and 3
_pace_lock = threading.Lock()
_last_request_at = 0.0


def _wait_for_slot() -> None:
    """Block until at least ``_MIN_INTERVAL_SECONDS`` passed since the last request."""
    global _last_request_at
    with _pace_lock:
        wait = _MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


class DuckDuckGoSearch:
    """Concrete search provider backed by DuckDuckGo HTML endpoint."""

    def __init__(self, timeout: float = 5.0) -> None:
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        )

    def _post_with_retry(self, query: str) -> httpx.Response:
        """POST the query, paced and retried on transport errors or HTTP 202 (throttle)."""
        last_exc: httpx.HTTPError | None = None
        resp: httpx.Response | None = None
        attempts = len(_RETRY_BACKOFF_SECONDS) + 1
        for attempt in range(attempts):
            if attempt:
                time.sleep(_RETRY_BACKOFF_SECONDS[attempt - 1])
            _wait_for_slot()
            try:
                resp = self._client.post(_SEARCH_URL, data={"q": query})
                last_exc = None
            except httpx.HTTPError as exc:
                last_exc = exc
                resp = None
            if resp is not None and resp.status_code != 202:
                return resp
        if last_exc is not None:
            raise SearchError(f"DuckDuckGo search failed: {last_exc}") from last_exc
        assert resp is not None
        return resp

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        resp = self._post_with_retry(query)
        if resp.status_code != 200:
            raise SearchError(
                f"DuckDuckGo returned HTTP {resp.status_code}: "
                f"{resp.reason_phrase}",
            )
        if _is_challenge(resp.text):
            raise SearchError("DuckDuckGo bot challenge — search temporarily blocked")
        raw = _parse_ddg_html(resp.text)

        results: list[SearchResult] = []
        for r in raw[:top_k]:
            results.append(SearchResult(
                title=(r.get("title") or "").strip(),
                snippet=(r.get("snippet") or "").strip(),
                url=(r.get("url") or "").strip(),
            ))
        return results

    def close(self) -> None:
        self._client.close()
