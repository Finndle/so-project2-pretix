# Experiment log

## 2026-11-17 — Day 1: local pretix lab + first baseline

### Done

- [x] Docker Desktop started; pretix + PostgreSQL 16 + Redis 7 running.
- [x] pretix control panel reachable at <http://localhost:8000/control/>.
- [x] Lab fixture created: organizer `solab`, event `hot-event`, item `1`, quota `Hot quota` (size 1000), team API token.
- [x] First order via real external-checkout API: HTTP 201, quota 1000 -> 999.
- [x] 100 orders at concurrency 10: 100/100 success, p95 737 ms, 13.7 orders/s.
- [x] 100 orders at concurrency 20: 100/100 success, p95 1,564 ms, 13.2 orders/s.
- [x] 50 orders at concurrency 1: 50/50 success, p95 105 ms, 10.9 orders/s.
- [x] Worker sweep: 1 / 4 / 8 Gunicorn workers; 4 workers best, 8 workers no gain.
- [x] `pg_locks` during 8-worker load: 5–6 exclusive advisory locks waiting, 1 held.
- [x] Sold-out test: 10 attempts after quota exhausted all rejected with HTTP 400; zero oversell.
- [x] Reset path verified: 0 orders, quota `(100, 1000)` (later 2000 for the worker sweep).

### Key finding

With one sync Gunicorn worker, throughput is flat at ~13 orders/s from concurrency 10 to 20
while p95 doubles. Four workers raise throughput; eight workers do not help and often increase
p95. During the 8-worker run, `pg_locks` showed 5–6 ungranted exclusive advisory locks while
one worker held the lock. The hot quota is the serialization point; extra application workers
mostly add lock waiters.

### Artifacts

- `results/20261117T025358Z-840242-smoke.csv` — first order.
- `results/20261117T025433Z-6a6981-smoke.csv` — 100 orders @ 10.
- `results/20261117T025501Z-8aa9b6-smoke.csv` — sold-out attempts.
- `results/20261117T025538Z-e79621-smoke.csv` — 100 orders @ 20.
- `results/20261117T025556Z-521739-smoke.csv` — 50 orders @ 1.
- `results/20261117T025658Z-1dae23-smoke.csv` — 4 workers, 100 @ 20.
- `results/20261117T025706Z-1fd8a5-smoke.csv` — 4 workers, 100 @ 20 (warm).
- `results/20261117T025721Z-d5ba1a-smoke.csv` — 4 workers, 200 @ 50.
- `results/20261117T025756Z-ff5f65-smoke.csv` — 8 workers, 200 @ 50.
- `results/20261117T025807Z-6c1082-smoke.csv` — 8 workers, 200 @ 50 (lock observation).
- `results/20261117T025845Z-d0f251-smoke.csv` — 4 workers, 200 @ 50 (repeat).
- `docs/day1-baseline.md` — summary and interpretation.

## 2026-11-17 — Day 2 (early start): formal baseline matrix

### Done

- [x] Added `scripts/run_baseline.ps1`: 1/2/4/8 workers × 20/50 concurrency × 5 reps × 200 orders.
- [x] Ran 40 measured runs plus warmups against one hot quota.
- [x] Results: 1/2/4/8 workers ≈ 12.3 / 21.7–22.7 / 26.7 / 26.1–26.3 orders/s.
- [x] 4 workers is the knee; 8 workers give no throughput gain.
- [x] At 8 workers/20 concurrency, one run produced 4 HTTP 409 lock-timeout-style failures.
- [x] Read pretix `_perform_order` / `_check_positions` / `lock_objects`; confirmed the quota
  advisory lock is held for the whole durable order transaction.
- [x] Enabled `pg_stat_statements`; measured ~53 SQL statements and ~53 ms DB time per order.
- [x] 4 vs 8 workers at 20 concurrency: lock mean 45.7 ms vs 190.9 ms; throughput 24.5 vs 23.6 orders/s.
- [x] E3 quick test: conservative PostgreSQL tuning (`shared_buffers` 1GB, `work_mem` 8MB,
  `random_page_cost` 1.1, WAL compression/checkpoint settings) gave no meaningful gain;
  defaults retained.
- [x] Multi-hotspot experiment: 1/2/4 hot events at 20/50 concurrency, 3 reps.
  4 hotspots reduce lock wait from 41.68 ms to 0.26 ms, but throughput stays roughly
  27–35 orders/s; CPU becomes the ceiling (~6.8–7.0/8 cores).

### Key finding

The application tier scales from 1 to 4 workers, then saturates at ~26–27 orders/s. Beyond
4 workers, the hot-quota advisory lock is the ceiling; extra workers add waiters and can
cause 409 failures after the 3-second lock timeout. In the controlled 4-vs-8 comparison,
doubling workers increased mean lock wait ~4.2× and did not improve throughput.

### Next

- Enable `pg_stat_statements`; capture top SQL by total time/calls during a 4-worker run.
- Measure lock wait duration and timeout rate at 4 vs 8 workers.
- Try durable PostgreSQL configuration changes (no `fsync=off`) and re-run the matrix.
- Inspect whether any work can be moved outside the quota-lock transaction safely.

### Artifacts

- `docs/day2-baseline.md`
- `docs/day2-profiling.md`
- `docs/day2-config-e3.md`
- `docs/day2-hotspots.md`
- `results/baseline-matrix-20261117-151112.csv`
- `results/baseline-summary-20261117-151112.csv`
- `results/hotspots-20261118-163810.csv`
- `results/hotspots-summary-20261118-163810.csv`
- `scripts/run_baseline.ps1`
- `scripts/run_hotspots.ps1`
- `config/postgres-e1.sql`

### Harness note

`powershell -File script.ps1 -Workers 1,2,4,8` parsed the comma list as the integer `1248`,
which briefly started an absurd number of Gunicorn workers. Docker was restarted, named
volumes survived, and the script was changed to accept a comma-separated string and split it
explicitly. The formal matrix above uses the fixed version.
