"""Generate the latency-profile report + chart from `load_generator.py` output.

Reads `latency_results.json` (the structure written by load_generator.py),
renders a matplotlib chart of p50/p95/p99 vs load level, and emits a one-page
Markdown report containing the chart reference and a per-load-level table.

Honors Track — TODO implementations required. See README.md for the contract.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

import matplotlib.pyplot as plt

# Step-over-step p95 derivative threshold (ms per unit load level).
P95_DERIVATIVE_THRESHOLD_MS = 0.5


def load_results(path: str) -> list[dict[str, Any]]:
    """Read the load-generator output and return its `results` list."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Results file not found: {path}")
    try:
        with open(path) as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in {path}: {exc}") from exc
    if not isinstance(data, dict) or "results" not in data:
        raise ValueError(f"Expected top-level 'results' key in {path}")
    results = data["results"]
    if not isinstance(results, list):
        raise ValueError(f"'results' must be a list in {path}")
    if not results:
        raise ValueError(f"'results' list is empty in {path}")

    required_fields = ["load_level", "p50_ms", "p95_ms", "p99_ms", "error_rate", "requests_attempted"]
    for idx, item in enumerate(results):
        if not isinstance(item, dict):
            raise ValueError(f"Result item {idx} is not a dict in {path}")
        for field in required_fields:
            if field not in item:
                raise ValueError(f"Result item {idx} missing required field '{field}' in {path}")
        if not isinstance(item["load_level"], (int, float)):
            raise ValueError(f"Result item {idx} 'load_level' must be numeric in {path}")
        if not isinstance(item["p50_ms"], (int, float)):
            raise ValueError(f"Result item {idx} 'p50_ms' must be numeric in {path}")
        if not isinstance(item["p95_ms"], (int, float)):
            raise ValueError(f"Result item {idx} 'p95_ms' must be numeric in {path}")
        if not isinstance(item["p99_ms"], (int, float)):
            raise ValueError(f"Result item {idx} 'p99_ms' must be numeric in {path}")
        if not isinstance(item["error_rate"], (int, float)):
            raise ValueError(f"Result item {idx} 'error_rate' must be numeric in {path}")
        if not isinstance(item["requests_attempted"], (int, float)):
            raise ValueError(f"Result item {idx} 'requests_attempted' must be numeric in {path}")

    return results


def _sorted_by_load(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(results, key=lambda r: r["load_level"])


def find_latency_knee(
    results: list[dict[str, Any]],
) -> tuple[int, float, float]:
    """Return (knee_load_level, p95_derivative_at_knee, threshold_used)."""
    ordered = _sorted_by_load(results)
    if len(ordered) < 2:
        level = ordered[0]["load_level"] if ordered else 0
        return level, 0.0, P95_DERIVATIVE_THRESHOLD_MS

    best_level = ordered[1]["load_level"]
    best_derivative = 0.0
    knee_level: int | None = None
    knee_derivative = 0.0

    for prev, curr in zip(ordered, ordered[1:]):
        load_delta = curr["load_level"] - prev["load_level"]
        if load_delta <= 0:
            continue
        derivative = (curr["p95_ms"] - prev["p95_ms"]) / load_delta
        if derivative > best_derivative:
            best_derivative = derivative
            best_level = curr["load_level"]
        if derivative >= P95_DERIVATIVE_THRESHOLD_MS and knee_level is None:
            knee_level = curr["load_level"]
            knee_derivative = derivative

    if knee_level is None:
        return best_level, best_derivative, P95_DERIVATIVE_THRESHOLD_MS
    return knee_level, knee_derivative, P95_DERIVATIVE_THRESHOLD_MS


def render_chart(results: list[dict[str, Any]], chart_path: str) -> None:
    """Render p50/p95/p99 vs load_level to `chart_path` (PNG)."""
    ordered = _sorted_by_load(results)
    load_levels = [r["load_level"] for r in ordered]
    p50 = [r["p50_ms"] for r in ordered]
    p95 = [r["p95_ms"] for r in ordered]
    p99 = [r["p99_ms"] for r in ordered]

    knee_level, knee_derivative, threshold = find_latency_knee(results)
    knee_idx = load_levels.index(knee_level)
    knee_p95 = p95[knee_idx]

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(load_levels, p50, marker="o", label="p50")
    ax.plot(load_levels, p95, marker="o", label="p95")
    ax.plot(load_levels, p99, marker="o", label="p99")
    ax.scatter([knee_level], [knee_p95], color="red", zorder=5)
    ax.annotate(
        f"knee @ {knee_level}\nd(p95)/dload={knee_derivative:.2f} ms",
        xy=(knee_level, knee_p95),
        xytext=(knee_level + 5, knee_p95 + 2),
        arrowprops={"arrowstyle": "->", "color": "gray"},
        fontsize=9,
    )
    ax.set_xlabel("Load level (concurrent requests)")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("Latency vs Load")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(chart_path, dpi=150)
    plt.close(fig)


def render_report(
    results: list[dict[str, Any]],
    chart_relpath: str,
    report_path: str,
) -> None:
    """Write the one-page Markdown report with table + chart reference."""
    ordered = _sorted_by_load(results)
    knee_level, knee_derivative, threshold = find_latency_knee(results)

    lines = [
        "# Latency Profile Report",
        "",
        "Synthetic load profile against the fixture API (`POST /predict`), "
        "ramping concurrent in-flight requests across discrete load levels. "
        "Percentiles use `statistics.quantiles(..., n=100, method='inclusive')` "
        "(Hyndman & Fan type R7 / Excel PERCENTILE.INC).",
        "",
        "## Results",
        "",
        "| load_level | p50 | p95 | p99 | error_rate |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in ordered:
        lines.append(
            f"| {r['load_level']} | {r['p50_ms']:.2f} | {r['p95_ms']:.2f} | "
            f"{r['p99_ms']:.2f} | {r['error_rate']:.4f} |"
        )

    lines.extend(
        [
            "",
            f"![Latency vs load]({chart_relpath})",
            "",
            "## Latency Knee",
            "",
            f"The latency knee is at **load level {knee_level}**. Using a "
            f"step-over-step derivative threshold of **{threshold:.2f} ms per "
            f"unit load level** on p95, the derivative at that point is "
            f"**{knee_derivative:.2f} ms/load** — the first step where p95 "
            f"growth exceeds the threshold (or the steepest step if none "
            f"cross it).",
            "",
            "## Analysis",
            "",
            "Error rate tracks the fixture's ~1% injected failure rate and "
            "should remain low across load levels unless saturation drives "
            "transport timeouts. Flat p50/p95/p99 curves indicate the API "
            "still has headroom; a rising p95 with stable p50 signals "
            "queueing — the knee marks where that tail latency growth "
            "accelerates relative to added concurrency.",
            "",
        ]
    )

    with open(report_path, "w") as f:
        f.write("\n".join(lines))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="M11 Stretch-Tue report writer")
    p.add_argument("--input", default="latency_results.json")
    p.add_argument("--report-out", default="latency-profile-report.md")
    p.add_argument("--chart-out", default="charts/latency-vs-load.png")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    results = load_results(args.input)
    os.makedirs(os.path.dirname(args.chart_out) or ".", exist_ok=True)
    render_chart(results, args.chart_out)
    chart_relpath = os.path.relpath(
        args.chart_out, start=os.path.dirname(args.report_out) or "."
    )
    os.makedirs(os.path.dirname(args.report_out) or ".", exist_ok=True)
    render_report(results, chart_relpath, args.report_out)
    print(f"Wrote {args.report_out} and {args.chart_out}")


if __name__ == "__main__":
    main()
