# pretix lab setup notes

## Images

- `pretix/standalone:stable`
- `postgres:16-alpine`
- `redis:7-alpine`

The pretix image is large (~3.4 GB). On the lab machine the default Docker Hub path was
extremely slow; pulling the same image through the `docker.1panel.live` mirror and tagging it
locally worked:

```powershell
docker pull docker.1panel.live/pretix/standalone:stable
docker tag docker.1panel.live/pretix/standalone:stable pretix/standalone:stable
docker pull docker.1panel.live/library/postgres:16-alpine
docker tag docker.1panel.live/library/postgres:16-alpine postgres:16-alpine
```

Then `docker compose --project-directory . -f deploy/docker-compose.yml up -d` uses the local tags without pulling again.

The standalone image runs the pretix web process, worker, and cron in one container. It is
appropriate for the first baseline. For the scale-out experiment we will switch to separate
`web` and `taskworker` containers, as described in the pretix scaling guide:
<https://docs.pretix.eu/self-hosting/scaling/>.

## Configuration

`config/pretix.cfg` points at the Compose services:

- PostgreSQL: `db:5432`, database/user `pretix`
- Redis: `redis:6379`, DB 0 for cache/sessions, DB 1/2 for Celery
- Mail: intentionally dummy; order smoke tests pass `send_mail=false`
- `NUM_WORKERS=1` for the initial baseline; record it and change only in E1

The default standalone admin is `admin@localhost` / `admin`. Change it if the container is
ever exposed beyond localhost.

## Fixture

`scripts/bootstrap_pretix.py` creates:

- organizer `solab`
- event `hot-event` (live, EUR, one general-admission item, price 0)
- quota `Hot quota` with size `QUOTA_SIZE` (default 100)
- team `Load Test` with all organizer/event permissions
- team API token `load-test`

The fixture is intentionally small for the smoke test. For baseline runs, increase
`QUOTA_SIZE` and use `scripts/reset_pretix.py` between runs.

## Order API

`POST /api/v1/organizers/{organizer}/events/{event}/orders/`

The smoke script sends:

```json
{
  "email": "smoke+...@example.org",
  "locale": "en",
  "sales_channel": "web",
  "payment_provider": "manual",
  "send_mail": false,
  "positions": [{"item": 1, "attendee_name_parts": {"full_name": "Smoke User"}}]
}
```

If the `manual` payment provider is not enabled in the event, remove
`PRETIX_PAYMENT_PROVIDER` (or set it empty) and let pretix use the free-order path for a
zero-price item. Record which path was used — it affects the measured work.

## Known gotchas

- Do not run the smoke test against a public pretix instance. Local only.
- `pretix/standalone` auto-runs migrations; do not scale this container horizontally.
- Redis is part of pretix's normal deployment but is **out of scope** for this project's
  optimization claims; keep it at default settings.
- The first `docker compose up` can take a while because the pretix image is large.
- If `pretix shell -c` is unavailable in the image, use:
  `docker compose --project-directory . -f deploy/docker-compose.yml exec -T pretix pretix shell` and paste
  `exec(open('/scripts/bootstrap_pretix.py').read())`.




