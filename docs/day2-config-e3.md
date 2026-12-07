# E3 quick test — conservative PostgreSQL tuning (negative result)

Date: 2026-11-17

## Question

Do durability-preserving PostgreSQL settings improve the hot-quota order path?

Tested settings (`config/postgres-e1.sql`):

- `shared_buffers = 1GB` (from 128MB)
- `work_mem = 8MB` (from 4MB)
- `random_page_cost = 1.1` (from 4)
- `wal_compression = on`
- `checkpoint_timeout = 15min`
- `max_wal_size = 2GB`

`fsync=on` and `synchronous_commit=on` were kept. No durability trade.

## Method

- pretix standalone, 4 Gunicorn workers
- 200 orders, 20 concurrency, one hot quota
- 4 warm runs for default; 3 runs for tuned
- `pg_stat_statements` reset before each configuration
- DB and pretix restarted between configurations

## Results

| Config | Runs (orders/s) | Median orders/s | p95 range (ms) | Lock mean (ms) |
|---|---|---:|---:|---:|
| PostgreSQL defaults | 27.6, 27.9, 27.9, 27.6 | 27.75 | 722–744 | 50.12 |
| Tuned settings | 27.7, 27.3, 28.3 | 27.7 | 704–800 | 49.70 |

The first run after a DB restart was slower (24.5 orders/s, p95 1,584 ms) and is treated as
warm-up, not as a config effect.

## Conclusion

No meaningful improvement. The order path is **lock-bound**, not buffer/WAL-bound, so these
settings do not change throughput or p95. The default PostgreSQL configuration is retained
for the baseline. `config/postgres-e1.sql` is kept as a reproducible tested variant, not as
the recommended production configuration.

This is a useful negative result for the report: configuration optimization has a ceiling
when the workload is serialized on a single hot quota.




