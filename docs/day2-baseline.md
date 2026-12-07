# Day 2 (started early) — formal baseline matrix

Date: 2026-11-17 afternoon

## Goal

Move from single smoke runs to a repeatable baseline matrix:

- worker counts: 1, 2, 4, 8
- concurrency: 20, 50
- 200 orders per run
- 5 repetitions per cell
- same hot quota, same item, same external checkout API
- 30-order warmup per worker configuration

Raw data: `results/baseline-matrix-20261117-151112.csv`
Aggregated: `results/baseline-summary-20261117-151112.csv`

## Results (median of 5 runs)

| Workers | Concurrency | Success | p95 median (ms) | Throughput median (orders/s) | Throughput min–max |
|---:|---:|---:|---:|---:|---:|
| 1 | 20 | 1000/1000 | 1,598.1 | 12.76 | 12.52–12.91 |
| 1 | 50 | 1000/1000 | 4,231.5 | 12.30 | 10.61–12.33 |
| 2 | 20 | 1000/1000 | 925.0 | 22.68 | 20.74–23.65 |
| 2 | 50 | 1000/1000 | 2,291.3 | 21.74 | 21.33–21.93 |
| 4 | 20 | 1000/1000 | 804.7 | 26.78 | 26.62–27.50 |
| 4 | 50 | 1000/1000 | 1,908.6 | 26.74 | 26.23–27.26 |
| 8 | 20 | 996/1000 | 789.6 | 26.32 | 24.64–26.57 |
| 8 | 50 | 1000/1000 | 1,916.0 | 26.07 | 25.93–26.35 |

## What the data says

1. **1 → 2 workers** is a large win: ~12.3 → ~22 orders/s.
2. **2 → 4 workers** still helps, but sublinearly: ~22 → ~26.8 orders/s.
3. **4 → 8 workers** gives no throughput gain: ~26.8 → ~26.1–26.3 orders/s.
   p95 at concurrency 20 is roughly unchanged, p95 at 50 is unchanged.
4. At **8 workers / 20 concurrency**, one run had **4 HTTP 409** responses:
   `"The server was too busy to process your request. Please try again."`
   This is consistent with the 3-second pretix lock acquisition timeout: adding workers
   increases the number of waiters on the same hot-quota advisory lock and can turn
   queueing into hard failures.

So the working point is **4 Gunicorn workers** for this 8-vCPU box, not 8. Extra workers
do not add useful parallelism once the hot quota lock is the bottleneck; they mostly add
lock waiters and tail risk.

## Caveats

- One hot quota is the intentional worst case. Multiple quotas/events may scale differently.
- The zero-price + `manual` payment path avoids payment integration but still exercises
  quota locking, order creation, positions, transactions, and DB writes.
- These runs use the pretix standalone container with `NUM_WORKERS` set explicitly. The
  container was recreated between worker counts.
- The 4-worker result is the current best operating point, not yet a tuned PostgreSQL result.

## Profiling started

After enabling `pg_stat_statements`, a 4-worker / 50-concurrency / 200-order run showed:

- ~**53 SQL statements per order**
- ~**53 ms DB execution time per order**
- the advisory-lock query alone: **46.3 ms mean**, **9.26 s of 10.59 s** of tagged order-API DB time (~87%)

See [`day2-profiling.md`](day2-profiling.md) for the top-query table and interpretation.

## Next

- Enable `pg_stat_statements` and capture the SQL mix inside the order transaction.
- Measure lock wait time and timeout rate at 4/8 workers.
- Try PostgreSQL configuration changes (`shared_buffers`, `max_connections`, `work_mem`,
  WAL/checkpoint settings) while keeping durability on.
- Inspect whether the critical section can be shortened without changing quota semantics.




