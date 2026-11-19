# 复现指南

本指南对应 2026-11-19 的仓库状态。实验环境是 Windows + Docker Desktop；pretix 暴露在
**18000** 端口（本机 8000 落在 Windows 的 excluded port range 中）。

## 1. 前置条件

- Docker Desktop（Linux containers）已启动；
- Python 3.10+（仅用于压测脚本和图表；脚本使用标准库 + matplotlib）；
- 约 4 GB 磁盘（pretix 镜像约 3.4 GB）；
- PowerShell 5.1+。

## 2. 一键 smoke 复现

```powershell
cd E:\first_year_master\system_optimize\SO-project2
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 `
  -Mode smoke -Orders 20 -Concurrency 5
```

最佳配置（4 Gunicorn + Celery 2）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best
```

`best` 会启动 `docker-compose.celery2.yml`，跑 200 单 / 20 并发，并检查 200/200 成功、
DB 订单 200、剩余 quota 19,800。

脚本会：

1. 启动/检查 Docker Compose；
2. 等待 pretix 在 <http://localhost:18000/control/> 就绪；
3. 创建/复用 fixture（organizer、event、item、quota、token）；
4. 清空 lab 订单，把 quota 重置为 20,000；
5. 跑 20 单、5 并发；
6. 检查 `success=20`、DB 订单数=20、剩余 quota=19,980。

成功时输出：

```text
REPRO_PASS
  mode=smoke orders=20 concurrency=5 success=20
  ...
  db_orders=20 quota_left=19980
```

失败会输出 `REPRO_FAIL` 并以非零码退出。

## 3. 逐步执行

```powershell
docker compose up -d
docker compose ps
```

建 fixture：

```powershell
docker compose exec -T pretix pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
```

重置所有 `Hot quota`：

```powershell
docker compose exec -T -e ALLOW_DESTRUCTIVE_RESET=1 -e QUOTA_SIZE=20000 pretix `
  pretix shell -c "exec(open('/scripts/reset_pretix.py').read())"
```

跑压测（需要 token 和 IDs；见 `README` / `.env.example`）：

```powershell
$env:ORDERS="200"
$env:CONCURRENCY="20"
python scripts/order_smoke.py
```

## 4. 完整实验

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_baseline.ps1 `
  -Workers "1,2,4,8" -ConcurrencyLevels "20,50" -Orders 200 -Reps 5

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_hotspots.ps1 `
  -Hotspots "1,2,4" -ConcurrencyLevels "20,50" -Orders 200 -Reps 3
```

预计时间：baseline 约 15–20 分钟；hotspot 约 5–8 分钟（视机器负载）。

## 5. 图表与报告

```powershell
python scripts/make_figures.py
python scripts/render_report.py
```

输出：

- `report/figures/fig_*.png`
- `report/report-draft.pdf`

## 6. 停止

```powershell
docker compose stop
```

不要使用 `docker compose down -v` 或 `docker system prune --volumes`；named volume 保存
PostgreSQL 与 pretix 数据。

## 7. 预期值与波动

- smoke：20/20 成功，quota 剩余 19,980；
- baseline：1 worker 约 12–13 orders/s，4 workers 约 26–27 orders/s；
- 8 workers 不再提升，可能出现 409；
- 绝对 p95 受冷/热缓存影响，比较时以相同配置的重复运行中位数为准。

所有原始数据在 `results/`，聚合数据在 `docs/`。
