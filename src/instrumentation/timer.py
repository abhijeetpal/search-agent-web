"""Pipeline stage timer — wall-clock tracking (FR-10, NFR-12).

Tracks time spent in each pipeline stage (keyword filter, LLM classification,
web search, context building, answer generation) and emits a structured summary.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class StageTiming:
    """Timing record for a single pipeline stage."""

    stage_name: str
    duration_ms: float
    start_time: float
    stopped: bool = False


@dataclass
class PipelineTimer:
    """Tracks wall-clock time per pipeline stage.

    Usage::

        timer = PipelineTimer()
        timer.start("keyword_filter")
        # ... run keyword filter ...
        timer.stop("keyword_filter")
        print(timer.summary())
    """

    _timings: list[StageTiming] = field(default_factory=list)

    def start(self, stage_name: str) -> None:
        """Record the wall-clock instant when a stage begins.

        Args:
            stage_name: A unique name for the stage (e.g. ``"keyword_filter"``).
        """
        self._timings.append(
            StageTiming(stage_name=stage_name, duration_ms=0.0, start_time=time.perf_counter())
        )

    def stop(self, stage_name: str) -> float:
        """Record the duration for the named stage and return elapsed ms.

        Args:
            stage_name: The name passed to the corresponding ``start()`` call.

        Returns:
            Duration in milliseconds, or ``0.0`` if no matching start exists.
        """
        now = time.perf_counter()
        for t in reversed(self._timings):
            if t.stage_name == stage_name:
                t.duration_ms = (now - t.start_time) * 1000
                t.stopped = True
                logger.debug("Stage '%s' completed in %.1f ms", stage_name, t.duration_ms)
                return t.duration_ms
        logger.warning("No matching start() found for stop('%s')", stage_name)
        return 0.0

    def summary(self) -> dict[str, float]:
        """Return a dict of ``{stage_name: duration_ms}`` for completed stages.

        Only stages that were started *and* stopped are included.
        """
        return {t.stage_name: round(t.duration_ms, 3) for t in self._timings if t.stopped}

    def total_ms(self) -> float:
        """Return the sum of all recorded stage durations."""
        return sum(t.duration_ms for t in self._timings if t.stopped)

    def reset(self) -> None:
        """Clear all recorded timings."""
        self._timings.clear()
