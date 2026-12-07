# Single hotspot vs multiple hotspots

Date: 2026-11-18

## Question

If the single-hot-quota advisory lock is the bottleneck, does splitting traffic over multiple
hot events/quotas restore scaling?

## Setup

- pretix standalone, **4 Gunicorn workers**
- 200 orders per run
- 3 repetitions per cell
- 1 / 2 / 4 hot events, each with its own item and `Hot quota` (20,000 capacity)
- requests are interleaved round-robin across the selected events
- concurrency 20 and 50
- same API, payment path, and email settings as the baseline

Raw data: `results/hotspots-20261118-163810.csv`
Summary: `results/hotspots-summary-20261118-163810.csv`

## Results (median of 3 runs)

| Hotspots | Concurrency | Success | p95 (ms) | Throughput (orders/s) | Min–max |
|---:|---:|---:|---:|---:|---:|
| 1 | 20 | 600/600 | 643.9 | **31.67** | 31.36–32.33 |
| 1 | 50 | 600/600 | 1,855.4 | 26.92 | 26.68–27.99 |
| 2 | 20 | 600/600 | 728.6 | 28.99 | 26.53–30.71 |
| 2 | 50 | 600/600 | 2,227.7 | 25.58 | 24.12–32.43 |
| 4 | 20 | 600/600 | 699.6 | 30.02 | 29.94–34.08 |
| 4 | 50 | 600/600 | 1,633.3 | **31.00** | 30.96–31.08 |

The 1-hotspot / 20-concurrency result is now faster than the earlier 5-repeat baseline
(31.7 vs 26.8 orders/s), because the database was reset and warmed differently. The relative
comparison within this table is what matters.

## Lock wait disappears with multiple hotspots

One 200-order run per configuration, `pg_stat_statements` reset before each:

| Hotspots | Concurrency | Throughput | Lock query mean | Lock query total |
|---:|---:|---:|---:|---:|
| 1 | 20 | 29.5 orders/s | **41.68 ms** | 8,336 ms |
| 4 | 50 | 35.5 orders/s | **0.26 ms** | 52.9 ms |

Splitting the traffic over four quotas reduces mean advisory-lock wait by ~160×. However,
the throughput gain is **not reliable**: a repeat 4-hotspot/50 run produced 27.3 orders/s
(p95 2,528 ms), and the 3-run median in the table is 31.0 orders/s — essentially the same as
the 1-hotspot/20 median (31.7 orders/s). The lock wait disappears, but the system does not
become 4× faster.

## CPU becomes the next bottleneck

During 4-hotspot / 50-concurrency runs, `docker stats` sampled:

- pretix: ~**393–403% CPU** (3.9–4.0 cores)
- PostgreSQL: ~**288–298% CPU** (2.9–3.0 cores)
- total: ~**6.8–7.0 of 8 cores**

At 8 workers / 4 hotspots / 50 concurrency, throughput fell to **30.6 orders/s** and p95 rose
to **2,581 ms**. More workers do not help once CPU is saturated; they add contention.

## Interpretation

The project has a clean two-stage bottleneck story:

1. **One hot quota**: advisory lock serializes orders; adding workers increases lock wait
   (4 vs 8 workers: 45.7 ms vs 190.9 ms mean) and can trigger 3-second lock timeouts.
2. **Multiple hot quotas**: lock wait collapses (0.26 ms), but the application + database
   CPU becomes the ceiling. Throughput stays around 27–35 orders/s; more workers make p95
   worse.

So partitioning by event/quota removes the lock bottleneck but is **not sufficient** on this
8-vCPU box. The next optimization target is CPU work in the order path: ~53 SQL
statements/order and the Python/Django work around them. A larger host or multiple app/DB
nodes would be needed to turn the lock removal into real throughput.

## Caveats

- 200 orders is short; 3 repetitions only. The 1-hotspot/20 cell may be affected by warm cache.
- Round-robin across events changes the workload mix, not just the lock count.
- CPU sampling is coarse (`docker stats`), not a full `perf` profile.
- Four events on one PostgreSQL instance still share DB CPU, WAL, and connection capacity.




