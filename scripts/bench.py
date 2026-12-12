"""Routing / latency benchmark (OBJ-1, OBJ-4, OBJ-5, NFR-09).

Offline (default, no Ollama needed): scores the Stage-1 keyword filter against
``tests/eval/golden_queries.yaml``.

    python scripts/bench.py

Live (needs Ollama running; uses the real search engine):

    python scripts/bench.py --live [--repeat 2]

reports routing accuracy of the full pipeline, time-to-first-token, total
latency p50/p95 and the exact-cache hit ratio over the repeated queries.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import Settings, load_keyword_config  # noqa: E402
from src.intent.keyword_filter import KeywordFilter  # noqa: E402

GOLDEN = ROOT / "tests" / "eval" / "golden_queries.yaml"


def load_golden() -> list[dict]:
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))


def stage1_report(settings: Settings) -> dict:
    kf = KeywordFilter(load_keyword_config(str(ROOT / settings.keyword_filters_path)))
    decided = correct = harmful_skips = wasted_searches = 0
    rows = load_golden()
    for row in rows:
        signal = kf.scan(row["q"]).signal
        if signal == "ambiguous":
            continue
        decided += 1
        predicted = "search" if signal == "realtime" else "no_search"
        if predicted == row["expect"]:
            correct += 1
        elif predicted == "no_search":
            harmful_skips += 1  # stale answer risk
        else:
            wasted_searches += 1
    return {
        "queries": len(rows),
        "decided_by_stage1": decided,
        "stage1_coverage": decided / len(rows),
        "stage1_accuracy": correct / decided if decided else 1.0,
        "harmful_skips": harmful_skips,
        "wasted_searches": wasted_searches,
    }


def live_report(settings: Settings, repeat: int) -> dict:
    from src.agent.context import get_app_context
    from src.agent.graph import run_agent

    app = get_app_context(settings)
    app.llm.warm_up()
    rows = load_golden()
    correct, totals, ttfts = 0, [], []
    searches = {"n": 0}
    real_search = app.search_provider.search

    def counting(q, top_k=5):
        searches["n"] += 1
        return real_search(q, top_k=top_k)

    app.search_provider.search = counting  # type: ignore[method-assign]
    for _ in range(repeat):
        for row in rows:
            first: list[float] = []
            t0 = time.perf_counter()
            state = run_agent(
                row["q"], settings, app=app,
                on_token=lambda _t, f=first, t=t0: f.append(time.perf_counter() - t) if not f else None,
            )
            totals.append(time.perf_counter() - t0)
            if first:
                ttfts.append(first[0])
            predicted = "search" if state.get("needs_search") else "no_search"
            correct += predicted == row["expect"]
    n = len(rows) * repeat
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")  # noqa: E731
    needing = sum(1 for r in rows if r["expect"] == "search") * repeat
    return {
        "runs": n,
        "pipeline_routing_accuracy": correct / n,
        "ttft_p50_s": q(ttfts, 0.5), "ttft_p95_s": q(ttfts, 0.95),
        "latency_p50_s": statistics.median(totals), "latency_p95_s": q(totals, 0.95),
        "live_searches": searches["n"], "searches_needed": needing,
        "search_cache_saved": max(0, needing - searches["n"]),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--repeat", type=int, default=2)
    args = ap.parse_args()
    settings = Settings()
    for k, v in stage1_report(settings).items():
        print(f"{k:28s} {v:.3f}" if isinstance(v, float) else f"{k:28s} {v}")
    if args.live:
        print("-- live --")
        for k, v in live_report(settings, args.repeat).items():
            print(f"{k:28s} {v:.3f}" if isinstance(v, float) else f"{k:28s} {v}")


if __name__ == "__main__":
    main()
