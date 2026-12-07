# Day 2 profiling — where does the order transaction spend DB time?

Date: 2026-11-17

## Setup

- pretix standalone, 4 Gunicorn workers
- PostgreSQL 16 with `pg_stat_statements`
- 200 orders, 50 concurrency, 200 unique synthetic users
- Same hot quota as the baseline
- `pg_stat_statements_reset()` immediately before the run

Run output: `results/20261117T072026Z-94f26a-smoke.csv`
Throughput: 24.4 orders/s (this run was slightly slower than the 26.7 orders/s baseline,
likely due to the DB restart/cold cache and `pg_stat_statements` overhead).

Additional runs:

- 8 workers, 20 concurrency: `results/20261117T072133Z-9c60dd-smoke.csv`
- 4 workers, 20 concurrency: `results/20261117T072204Z-82656f-smoke.csv`

## Aggregate

For queries tagged `url=api-v1:order-list`:

| Metric | Value |
|---|---:|
| distinct statements | 45 |
| total calls | 10,604 |
| calls per order | **53.0** |
| total DB execution time | 10,591 ms |
| DB time per order | **53.0 ms** |

So one external-checkout order triggers roughly **53 SQL statements** and ~53 ms of DB
execution time in this configuration.

## Top SQL by total execution time

| Calls | Total ms | Mean ms | Rows | Query (truncated) |
|---:|---:|---:|---:|---|
| 200 | 9,260.8 | **46.30** | 200 | `SELECT pg_advisory_xact_lock_shared($1), pg_advisory_xact_lock($2)` |
| 200 | 890.4 | 4.45 | 200 | order/position read for API response |
| 600 | 86.4 | 0.14 | 600 | webhook notification log lookup |
| 400 | 57.6 | 0.14 | 400 | notification log lookup |
| 400 | 43.2 | 0.11 | 400 | `UPDATE pretixbase_order SET last_modified ...` |
| 600 | 41.9 | 0.07 | 600 | `INSERT INTO pretixbase_logentry ...` |
| 600 | 37.9 | 0.06 | 600 | order position read |
| 600 | 32.4 | 0.05 | 600 | order payment read |
| 200 | 23.8 | 0.12 | 200 | `INSERT INTO pretixbase_orderposition ...` |
| 200 | 18.3 | 0.09 | 200 | `UPDATE pretixbase_order SET total ...` |
| 200 | 17.1 | 0.09 | 200 | `INSERT INTO pretixbase_order ...` |
| 200 | 15.7 | 0.08 | 200 | `UPDATE pretixbase_order SET code ...` |
| 200 | 12.2 | 0.06 | 200 | order payment read |
| 200 | 11.9 | 0.06 | 200 | `INSERT INTO pretixbase_transaction ...` |
| 200 | 10.8 | 0.05 | 200 | quota read |

## 4 vs 8 workers, same 20 concurrency

Both runs: 200 orders, 20 concurrency, one hot quota, `pg_stat_statements` reset immediately
before the run.

| Workers | Throughput | p95 | Lock query mean | Lock query total |
|---:|---:|---:|---:|---:|
| 4 | 24.5 orders/s | 1,583.9 ms | **45.72 ms** | 9,143.5 ms |
| 8 | 23.6 orders/s | 1,986.7 ms | **190.94 ms** | 38,187.2 ms |

This is the cleanest evidence for the project's central claim: **adding workers past the
knee does not add throughput; it multiplies lock wait time.** The 8-worker run has ~4.2×
the mean lock wait and a worse p95, with slightly lower throughput.

## Interpretation

The advisory-lock query alone accounts for **9.26 s of 10.59 s** of tagged order-API DB
time (~87%), with a mean of **46.3 ms per order**. The actual inserts/updates are cheap by
comparison. This is direct evidence that the hot-quota lock wait — not SQL complexity — is
the primary database-level bottleneck.

The order API still issues ~53 statements per order. That is a secondary optimization
target: reducing redundant reads / N+1 queries could shorten the critical section and improve
CPU efficiency, but it will not eliminate the fundamental single-quota serialization.

The next experiments should therefore separate:

1. **Lock-bound cost**: advisory lock wait (dominant for one hot quota).
2. **Work-inside-lock cost**: ~53 statements, order/position/payment/log writes.
3. **Post-lock/background cost**: webhook/notification queries, order API response reads.

## Caveats

- `pg_stat_statements` adds some overhead and the DB was restarted before this run.
- The timings are for one hot quota; multiple quotas/events will reduce lock contention.
- `url=api-v1:order-list` tags only the request path; celery/webhook work is tagged
  separately and not included in the 53 calls/order figure.




