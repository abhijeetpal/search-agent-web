"""Process-wide TLS trust setup.

On Windows/macOS corporate machines, outbound HTTPS is often intercepted by a
proxy whose root CA lives only in the OS certificate store.  Python's bundled
CA list (certifi) does not contain it, so every httpx call fails with
``CERTIFICATE_VERIFY_FAILED``.  ``truststore`` makes ``ssl`` verify against the
operating system's store instead.

Best effort: if ``truststore`` is not installed, nothing changes.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)
_done = False


def use_system_trust_store() -> bool:
    """Route ``ssl`` verification through the OS trust store. Idempotent."""
    global _done
    if _done:
        return True
    try:
        import truststore  # type: ignore[import-not-found]
    except ImportError:
        logger.debug("truststore not installed - using bundled CA certificates")
        return False
    truststore.inject_into_ssl()
    _done = True
    return True
