# Latency Profile Report

Synthetic load profile against the fixture API (`POST /predict`), ramping concurrent in-flight requests across discrete load levels. Percentiles use `statistics.quantiles(..., n=100, method='inclusive')` (Hyndman & Fan type R7 / Excel PERCENTILE.INC).

## Results

| load_level | p50 | p95 | p99 | error_rate |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 16.48 | 23.19 | 23.91 | 0.0300 |
| 5 | 17.38 | 23.55 | 25.53 | 0.0200 |
| 10 | 19.80 | 27.71 | 34.27 | 0.0100 |
| 25 | 63.60 | 209.82 | 258.84 | 0.0100 |
| 50 | 93.79 | 141.18 | 153.90 | 0.0300 |

![Latency vs load](charts/latency-vs-load.png)

## Latency Knee

The latency knee is at **load level 10**. Using a step-over-step derivative threshold of **0.50 ms per unit load level** on p95, the derivative at that point is **0.83 ms/load** — the first step where p95 growth exceeds the threshold (or the steepest step if none cross it).

## Analysis

Error rate tracks the fixture's ~1% injected failure rate and should remain low across load levels unless saturation drives transport timeouts. Flat p50/p95/p99 curves indicate the API still has headroom; a rising p95 with stable p50 signals queueing — the knee marks where that tail latency growth accelerates relative to added concurrency.
