# Day 1 baseline — pretix hot-quota smoke

Date: 2026-11-17 (Asia/Shanghai)

## Environment

| Item | Value |
|---|---|
| Host | Windows, Docker Desktop 29.9.3 |
| CPU / RAM | 8 vCPU / 12.5 GB |
| pretix | `pretix/standalone:stable` (2026.x, pulled 2026-11-17) |
| Database | PostgreSQL 16-alpine |
| Redis | 7-alpine |
| pretix workers | `NUM_WORKERS=1` |
| Order path | `POST /api/v1/organizers/solab/events/hot-event/orders/` |
| Payment | `manual` (zero-price item; no real payment) |
| Email | disabled via `send_mail=false` |
| Quota | one hot quota, 1,000 tickets |

## Fixture

- Organizer: `solab`
- Event: `hot-event` (live, EUR)
- Item: `General Admission`, price 0
- Quota: `Hot quota`, size 1,000
- Token: team-level API token with all organizer/event permissions

## Results

All runs used unique emails, one position per order, and the same local pretix instance.
Raw CSV files are in `results/`. These are **single smoke runs**, not the final 5-repeat
measurement; variance is visible in the 4-worker rows.

### One worker (initial baseline)

| Concurrency | Orders | Success | p50 (ms) | p95 (ms) | p99 (ms) | Throughput (orders/s) | Wall (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 50 | 50/50 | 91.9 | 104.7 | 127.2 | 10.9 | 4.58 |
| 10 | 100 | 100/100 | 718.9 | 737.0 | 743.0 | 13.7 | 7.30 |
| 20 | 100 | 100/100 | 1,486.7 | 1,564.5 | 1,566.9 | 13.2 | 7.60 |

### Worker sweep (same hot quota)

| Workers | Concurrency | Orders | p50 (ms) | p95 (ms) | Throughput (orders/s) | Note |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 20 | 100 | 1,486.7 | 1,564.5 | 13.2 | single sync worker serializes |
| 4 | 20 | 100 | 630.0 | 1,693.1 | 22.8 | first/cold run |
| 4 | 20 | 100 | 572.0 | 605.2 | 32.7 | second/warm run |
| 4 | 50 | 200 | 1,461.3 | 1,531.5 | 32.8 | saturation |
| 4 | 50 | 200 | 1,537.6 | 2,581.5 | 26.9 | repeat, high variance |
| 8 | 50 | 200 | 1,489.9 | 2,654.4 | 26.7 | extra workers do not help |
| 8 | 50 | 200 | 1,544.5 | 1,587.3 | 31.7 | repeat |

### Lock evidence

During an 8-worker, 50-concurrent run, `pg_locks` showed:

```text
advisory | ExclusiveLock | granted=f | 5–6
advisory | ExclusiveLock | granted=t | 1
advisory | ShareLock     | granted=t | 6
```

So multiple pretix workers were waiting on the same hot-quota advisory lock while only one
held it. This is direct evidence for the quota critical section, not just CPU saturation.

### Sold-out check

- Quota reduced to exactly 101 (the current order count), then 10 more orders were attempted.
- All 10 returned HTTP 400: `There is not enough quota available ...`.
- Order count stayed at 101; quota availability `(0, 0)`. **No oversell.**

After reset: 0 orders, quota `(100, 1000)`.

## Interpretation

The single-request p50 is ~92 ms, implying a theoretical serial throughput of ~10.9 orders/s.
With one Gunicorn sync worker, throughput at concurrency 10/20 stays ~13 orders/s while p95
grows to 1.56 s: the request queue is at the application server.

With four workers, throughput rises to roughly 23–33 orders/s and p95 falls to 0.6–1.7 s,
depending on cache/warm-up state. With eight workers, throughput does **not** improve
(27–32 orders/s) and p95 is often worse. `pg_locks` shows 5–6 ungranted exclusive advisory
locks while one worker holds the lock: the hot quota is the serialization point.

So the early story is:

1. **1 worker**: Gunicorn sync worker is the first bottleneck.
2. **4 workers**: worker bottleneck is partially removed; the hot-quota advisory lock and the
   order transaction become the ceiling.
3. **8 workers**: extra workers mostly add lock waiters; no throughput gain.

This is exactly the kind of two-layer interaction the project should quantify: runtime
configuration helps until it exposes the database critical section.

## Notes / gotchas

- The first `docker compose up` pull was very slow on the default Docker Hub path. The
  explicit mirror `docker.1panel.live` was used to pull the same image, then tagged locally
  as `pretix/standalone:stable`.
- `reset_pretix.py` uses `TRUNCATE pretixbase_order CASCADE`; it is intentionally guarded by
  `ALLOW_DESTRUCTIVE_RESET=1` and must only be used on this disposable lab database.
- The zero-price/manual payment path avoids payment integration but still exercises order
  creation, quota locking, positions, and database writes. Record this as a limitation.
