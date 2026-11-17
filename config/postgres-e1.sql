-- Conservative, durability-preserving PostgreSQL settings for the pretix lab.
-- Apply with:
--   docker compose exec -T db psql -U pretix -d pretix < config/postgres-e1.sql
-- Then restart PostgreSQL and pretix.
ALTER SYSTEM SET shared_buffers = '1GB';
ALTER SYSTEM SET work_mem = '8MB';
ALTER SYSTEM SET random_page_cost = 1.1;
ALTER SYSTEM SET wal_compression = 'on';
ALTER SYSTEM SET checkpoint_timeout = '15min';
ALTER SYSTEM SET max_wal_size = '2GB';
-- Keep synchronous_commit = on and fsync = on: durability is not traded for benchmark numbers.
