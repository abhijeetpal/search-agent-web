"""Custom exception hierarchy for the search-agent.

All agent-specific exceptions inherit from ``AgentError``, allowing
callers to catch a single base type when appropriate.

Hierarchy::

    Exception
    ├── AgentError          (base for all agent exceptions)
    │   ├── ConfigError     (invalid configuration)
    │   ├── SearchError     (search provider failure)
    │   ├── LLMError        (Ollama API failure)
    │   └── CacheError      (cache corruption / invariant violation)
    └── (stdlib)
"""


class AgentError(Exception):
    """Base exception for all search-agent errors."""


class ConfigError(AgentError):
    """Raised when configuration is invalid or cannot be loaded."""


class SearchError(AgentError):
    """Raised when a search provider fails (network, timeout, rate-limit)."""


class LLMError(AgentError):
    """Raised when the Ollama API fails (connection, HTTP error, etc.)."""


class CacheError(AgentError):
    """Raised on cache corruption or invariant violation (defensive only)."""
