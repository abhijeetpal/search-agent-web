"""Search package — exports."""

from src.search.base import SearchProvider, SearchResult
from src.search.chain import FallbackSearch
from src.search.duckduckgo import DuckDuckGoSearch
from src.search.fetcher import PageFetcher
from src.search.searxng import SearxngSearch

__all__ = [
    "SearchResult",
    "SearchProvider",
    "DuckDuckGoSearch",
    "FallbackSearch",
    "PageFetcher",
    "SearxngSearch",
]
