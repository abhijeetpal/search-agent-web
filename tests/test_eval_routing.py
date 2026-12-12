"""Offline regression guard on Stage-1 routing quality (OBJ-1)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import bench  # noqa: E402

from src.config import Settings  # noqa: E402


def test_stage1_never_skips_a_needed_search_and_is_accurate() -> None:
    report = bench.stage1_report(Settings())
    assert report["harmful_skips"] == 0, report
    assert report["stage1_accuracy"] >= 0.95, report
    assert report["stage1_coverage"] >= 0.5, report
