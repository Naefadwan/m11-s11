"""Synthetic load generator for the M11-instrumented `api`.

Ramps concurrent requests across a sequence of load levels, captures per-level
latency samples, and queries `/metrics` for error counts. Writes a structured
results JSON consumable by `report_writer.py`.

Honors Track — TODO implementations required. See README.md for the contract.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import asdict, dataclass
from typing import Iterable

import httpx

DEFAULT_TIMEOUT_S = 30.0


@dataclass
class LoadLevelResult:
    """Per-load-level summary of one ramp step."""

    load_level: int
    requests_attempted: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    error_rate: float


def percentile(samples: list[float], q: float) -> float:
    """Return the q-th percentile (q in [0, 100]) of a samples list.

    Uses statistics.quantiles with n=100 and method='inclusive', which maps
    the ordered sample range into 100 equal-probability intervals (Hyndman &
    Fan type R7 / Excel PERCENTILE.INC). See the report for rationale.
    """
    if not samples:
        return 0.0
    if len(samples) == 1:
        return samples[0]
    if q <= 0:
        return min(samples)
    if q >= 100:
        return max(samples)
    idx = int(q) - 1
    return statistics.quantiles(samples, n=100, method="inclusive")[idx]


async def run_one_request(client, base_url: str) -> tuple[float, bool]:
    """Issue one request to `{base_url}/predict` and return (latency_ms, was_error)."""
    url = f"{base_url.rstrip('/')}/predict"
    start = time.perf_counter()
    try:
        response = await client.post(url, json={"input": "load-test"})
        latency_ms = (time.perf_counter() - start) * 1000.0
        was_error = response.status_code < 200 or response.status_code >= 300
        return latency_ms, was_error
    except (httpx.HTTPError, asyncio.TimeoutError):
        latency_ms = (time.perf_counter() - start) * 1000.0
        return latency_ms, True


async def run_level(
    base_url: str,
    concurrency: int,
    requests_per_level: int,
) -> LoadLevelResult:
    """Drive `requests_per_level` requests at `concurrency` in-flight."""
    if concurrency <= 0:
        raise ValueError(f"concurrency must be positive, got {concurrency}")
    if requests_per_level < 0:
        raise ValueError(f"requests_per_level must be non-negative, got {requests_per_level}")
    semaphore = asyncio.Semaphore(concurrency)

    async def bounded_request(client: httpx.AsyncClient) -> tuple[float, bool]:
        async with semaphore:
            return await run_one_request(client, base_url)

    timeout = httpx.Timeout(DEFAULT_TIMEOUT_S)
    async with httpx.AsyncClient(timeout=timeout) as client:
        outcomes = await asyncio.gather(
            *(bounded_request(client) for _ in range(requests_per_level))
        )

    latencies = [latency_ms for latency_ms, _ in outcomes]
    error_count = sum(1 for _, was_error in outcomes if was_error)

    return LoadLevelResult(
        load_level=concurrency,
        requests_attempted=requests_per_level,
        p50_ms=percentile(latencies, 50),
        p95_ms=percentile(latencies, 95),
        p99_ms=percentile(latencies, 99),
        error_rate=error_count / requests_per_level if requests_per_level else 0.0,
    )


async def run_load_profile(
    base_url: str,
    load_levels: Iterable[int],
    requests_per_level: int,
) -> list[LoadLevelResult]:
    """Run each load level in sequence and return the aggregated results."""
    results: list[LoadLevelResult] = []
    for level in load_levels:
        results.append(await run_level(base_url, level, requests_per_level))
    return results


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="M11 Stretch-Tue load generator")
    p.add_argument("--base-url", required=True, help="Target API base URL")
    p.add_argument(
        "--load-levels",
        default="1,5,10,25,50",
        help="Comma-separated concurrency levels to ramp through",
    )
    p.add_argument("--requests-per-level", type=int, default=100)
    p.add_argument("--output", default="latency_results.json")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    levels = [int(x) for x in args.load_levels.split(",")]
    results = asyncio.run(
        run_load_profile(args.base_url, levels, args.requests_per_level)
    )
    with open(args.output, "w") as f:
        json.dump({"results": [asdict(r) for r in results]}, f, indent=2)
    print(f"Wrote {args.output} ({len(results)} levels)")


if __name__ == "__main__":
    main()
