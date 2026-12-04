# SO Project 2 — pretix hot-event load lab

This repository is the working lab for the course project:

> **Pretix 热门开票场景的性能优化：从配额锁到 CPU 上限**

It runs a real pretix installation locally (pretix + PostgreSQL + Redis) and exercises
the real external-checkout order API against a single hot quota.

## Report

- [`report/report-draft.md`](report/report-draft.md) — 报告 Markdown 源（葛逸涛，51290713114）
- [`report/report.docx`](report/report.docx) — 课程模板 Word
- [`report/report.pdf`](report/report.pdf) — Word 导出的 PDF
- [`report/outline.md`](report/outline.md) — 大纲与证据矩阵
- [`report/figures/`](report/figures/) — 自动生成的图表

Render the DOCX/PDF with:

```powershell
python scripts/render_report_docx.py
# then convert report/report.docx to report/report.pdf via Word/WPS/LibreOffice
```

Schedule: [`docs/revised-timeline.md`](docs/revised-timeline.md).  
Reproduction: [`docs/reproduction.md`](docs/reproduction.md).  
Environment: [`docs/environment.md`](docs/environment.md).  
Final validation: [`docs/final-validation.md`](docs/final-validation.md).  
Scope freeze: [`docs/scope-freeze.md`](docs/scope-freeze.md).  
Code-patch evaluation: [`docs/code-patch-evaluation.md`](docs/code-patch-evaluation.md).  
Best known config: [`docs/best-config.md`](docs/best-config.md).  
Submission checklist: [`docs/submission-checklist.md`](docs/submission-checklist.md).  
Requirements audit: [`docs/requirements-audit.md`](docs/requirements-audit.md).  
Results freeze: [`docs/results-freeze.md`](docs/results-freeze.md).  
Freeze confirmation: [`docs/results-freeze-confirmation.md`](docs/results-freeze-confirmation.md).  
Submission email: [`docs/submission-email.md`](docs/submission-email.md).  
Final deliverables: [`docs/deliverables.md`](docs/deliverables.md).  
Final QA: [`docs/final-qa.md`](docs/final-qa.md).  
AI use: [`docs/ai-use.md`](docs/ai-use.md).

## Quick start

Requirements:

- Docker Desktop with Linux containers
- ~4 GB free disk for images, ~2 GB RAM for the stack
- PowerShell (Windows) or bash (WSL/Linux)

```powershell
docker compose up -d
docker compose ps
```

The lab uses host port **18000** (`http://localhost:18000/control/`); port 8000 is in a
Windows excluded port range on this machine. The stack ships with `PRETIX_WORKERS=4`. For the
B0 baseline, set `$env:PRETIX_WORKERS="1"` before `docker compose up -d`.

Result notes:

- [`docs/day1-baseline.md`](docs/day1-baseline.md) — first baseline smoke
- [`docs/day2-baseline.md`](docs/day2-baseline.md) — formal 5-repeat worker matrix
- [`docs/day2-profiling.md`](docs/day2-profiling.md) — SQL/lock profiling
- [`docs/day2-config-e3.md`](docs/day2-config-e3.md) — PostgreSQL config A/B
- [`docs/day2-hotspots.md`](docs/day2-hotspots.md) — single vs multi hotspot + CPU
- [`docs/day2-affinity.md`](docs/day2-affinity.md) — CPU cpuset affinity (negative result)
- [`docs/day2-split.md`](docs/day2-split.md) — split web/taskworker + cpuset (negative result)
- [`docs/day2-celery.md`](docs/day2-celery.md) — Celery concurrency 8 → 2 (positive result)

Wait until `pretix` is healthy, then open:

- Control panel: <http://localhost:18000/control/>
- Default login (standalone image): `admin@localhost` / `admin`

Create the lab fixture (organizer, event, item, quota, team token):

```powershell
docker compose exec -T pretix pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
```

The command prints a line starting with `BOOTSTRAP_JSON:` containing the token and IDs.
Set them as environment variables for the smoke script:

```powershell
$env:PRETIX_TOKEN = "<token>"
$env:PRETIX_ORGANIZER = "solab"
$env:PRETIX_EVENT = "hot-event"
$env:PRETIX_ITEM_ID = "<item_id>"
$env:PRETIX_QUOTA_ID = "<quota_id>"
$env:ORDERS = "100"
$env:CONCURRENCY = "10"
python scripts/order_smoke.py
```

Raw results are written to `results/<run-id>-smoke.csv`.

## Baseline matrix

After setting the env vars above, run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_baseline.ps1 `
  -Workers "1,2,4,8" -ConcurrencyLevels "20,50" -Orders 200 -Reps 5
```

This restarts pretix for each worker count, warms up, and writes
`results/baseline-matrix-*.csv` plus `results/baseline-summary-*.csv`.

## Single vs multiple hotspots

The lab ships four events (`hot-event` … `hot-event-4`), each with its own item and quota.
Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_hotspots.ps1 `
  -Hotspots "1,2,4" -ConcurrencyLevels "20,50" -Orders 200 -Reps 3
```

The order smoke script also accepts a direct target mapping:

```powershell
$env:PRETIX_TARGETS = "hot-event:1,hot-event-2:2"
python scripts/order_smoke.py
```

## Reset between runs

```powershell
$env:QUOTA_SIZE = "100"
docker compose exec -T pretix pretix shell -c "exec(open('/scripts/reset_pretix.py').read())"
```

The reset script deletes orders for the lab event and resets the quota. It is for this
isolated local lab only — never run it against a real installation.

## Layout

```text
config/pretix.cfg            pretix configuration (PostgreSQL + Redis)
docker-compose.yml           pretix, PostgreSQL, Redis
scripts/bootstrap_pretix.py  create lab fixture + API token
scripts/reset_pretix.py      delete lab orders + reset quota
scripts/order_smoke.py       stdlib-only concurrent order smoke test
docs/pretix-setup.md         setup notes and known gotchas
results/                     raw benchmark output (gitignored)
```

## Scope

- Real application: pretix (Django + PostgreSQL), not a synthetic ticket service.
- Real path: pretix external checkout API, which checks quotas and creates orders atomically.
- Out of scope for now: payment provider integration, email delivery, Redis optimization,
  seat maps, vouchers, production data.
