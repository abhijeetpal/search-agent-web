"""Page fetcher — downloads top results and extracts readable text.

Search-engine snippets are ~150 characters, which is rarely enough to
ground an answer.  ``PageFetcher`` enriches the top-N results with the main
text of the page (stdlib ``html.parser`` only, no extra dependencies).
Every failure is swallowed: a page that cannot be fetched simply keeps its
snippet, so enrichment can never break the pipeline (NFR-02).
"""

from __future__ import annotations

import concurrent.futures
import ipaddress
import logging
import re
from dataclasses import replace
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from src.search.base import SearchResult

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_MAX_BYTES = 400_000
_SKIP_TAGS = {"script", "style", "nav", "header", "footer", "aside", "form",
              "noscript", "svg", "iframe", "button", "select"}
_TEXT_TAGS = {"p", "li", "h1", "h2", "h3", "td", "blockquote"}
_MIN_FRAGMENT = 40


class _TextExtractor(HTMLParser):
    """Collects text of content-bearing tags, ignoring boilerplate blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._in_text = 0
        self._buf: list[str] = []
        self.fragments: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _TEXT_TAGS and not self._skip:
            self._in_text += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _TEXT_TAGS and self._in_text:
            self._in_text -= 1
            if self._in_text == 0:
                self._flush()

    def handle_data(self, data: str) -> None:
        if self._in_text and not self._skip:
            self._buf.append(data)

    def _flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        self._buf = []
        if len(text) >= _MIN_FRAGMENT:
            self.fragments.append(text)


def extract_main_text(html_text: str, max_chars: int = 1200) -> str:
    """Return up to *max_chars* of readable body text from *html_text*."""
    parser = _TextExtractor()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:  # malformed markup — use what was collected
        logger.debug("HTML parse error during extraction", exc_info=True)
    out: list[str] = []
    total = 0
    for frag in parser.fragments:
        if total >= max_chars:
            break
        out.append(frag)
        total += len(frag) + 1
    return " ".join(out)[:max_chars].strip()


def _is_public_http_url(url: str) -> bool:
    """Reject non-http(s) URLs and obvious local/private targets (SSRF guard)."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True  # a normal DNS name
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved)


class PageFetcher:
    """Enrich search results with extracted page text.

    Args:
        top_n:     How many of the leading results to fetch (0 disables).
        timeout:   Per-request and overall wall-clock limit in seconds.
        max_chars: Characters of extracted text kept per page.
    """

    def __init__(self, top_n: int = 2, timeout: float = 3.0, max_chars: int = 1200) -> None:
        self._top_n = top_n
        self._timeout = timeout
        self._max_chars = max_chars
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": _USER_AGENT, "Accept": "text/html"},
            follow_redirects=True,
        )

    @property
    def enabled(self) -> bool:
        return self._top_n > 0

    def enrich(self, results: list[SearchResult]) -> list[SearchResult]:
        """Return *results* with ``content`` filled in for the top-N pages."""
        if not self.enabled or not results:
            return results

        # One page per domain, in rank order.
        targets: list[int] = []
        seen: set[str] = set()
        for i, r in enumerate(results):
            host = (urlparse(r.url).hostname or "").lower()
            if host in seen or not _is_public_http_url(r.url):
                continue
            seen.add(host)
            targets.append(i)
            if len(targets) >= self._top_n:
                break

        enriched = list(results)
        pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, len(targets)), thread_name_prefix="fetch"
        )
        try:
            futures = {pool.submit(self._fetch_text, results[i].url): i for i in targets}
            done, _ = concurrent.futures.wait(futures, timeout=self._timeout + 1.0)
            for fut in done:
                i = futures[fut]
                try:
                    text = fut.result()
                except Exception:
                    text = ""
                if text:
                    enriched[i] = replace(results[i], content=text)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return enriched

    def _fetch_text(self, url: str) -> str:
        try:
            with self._client.stream("GET", url) as resp:
                if resp.status_code != 200:
                    return ""
                ctype = resp.headers.get("content-type", "")
                if "html" not in ctype and "text" not in ctype:
                    return ""
                raw = b""
                for chunk in resp.iter_bytes():
                    raw += chunk
                    if len(raw) >= _MAX_BYTES:
                        break
                encoding = resp.encoding or "utf-8"
        except Exception as exc:  # network, TLS, decode...
            logger.debug("Page fetch failed (%s)", type(exc).__name__)
            return ""
        return extract_main_text(raw.decode(encoding, errors="replace"), self._max_chars)

    def close(self) -> None:
        self._client.close()
