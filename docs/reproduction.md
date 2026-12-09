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

全自动实验（smoke + baseline + hotspots + Celery A/B + 10次重复 + 汇总 + 图表 + manifest）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode all
```

`all` 会自己bootstrap fixture/token，不需要预先设置`PRETIX_TOKEN`；耗时较长（约50–70分钟，视机器而定），成功时输出`AUTOMATION_PASS`和`REPRO_PASS`。命令覆盖的步骤是：

```text
baseline, hotspots, celery-ab-8, celery-ab-2, p1-10reps, summary, figures, manifest
```

其中`make_figures.py`的绘图数组是冻结结果的中位数常量，用`-Mode all`重跑不会改变报告里的图，只重新生成同样的图；原始数据仍以`results/`下的CSV为准。

`best` 会启动 `deploy/docker-compose.celery2.yml`，跑 200 单 / 20 并发，并检查 200/200 成功、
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
docker compose --project-directory . -f deploy/docker-compose.yml up -d
docker compose --project-directory . -f deploy/docker-compose.yml ps
```

建 fixture：

```powershell
docker compose --project-directory . -f deploy/docker-compose.yml exec -T pretix pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
```

重置所有 `Hot quota`：

```powershell
docker compose --project-directory . -f deploy/docker-compose.yml exec -T -e ALLOW_DESTRUCTIVE_RESET=1 -e QUOTA_SIZE=20000 pretix `
  pretix shell -c "exec(open('/scripts/reset_pretix.py').read())"
```

跑压测（需要 token 和 IDs；见 `README` / `deploy/.env.example`）：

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

### 4.1 主结论的10次重复复测

`reproduce.ps1 -Mode best` 只验证最佳配置能正常下单、订单数和配额正确，**不重算2.35×**。报告里的2.35×/2.28×来自B0与final各10次重复；复测命令如下：

```powershell
$env:PRETIX_TOKEN="<bootstrap输出的token>"
$env:PRETIX_BASE_URL="http://localhost:18000"
$env:PRETIX_PORT="18000"
$env:PRETIX_IMAGE="pretix/standalone:2026.9.1"

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_p1_10reps.ps1 `
  -ConcurrencyLevels "20,50" -Orders 200 -Reps 10 -WarmupOrders 30
```

脚本会：

1. 依次启动B0（1 worker、Celery 8）和final（4 workers、Celery 2）；
2. 每个配置先跑30单warm-up；
3. 对每个并发各跑10次，每次200单；
4. 输出`results/p1-10reps-<timestamp>.csv`和`results/p1-10reps-summary-<timestamp>.csv`。

汇总：

```powershell
python scripts/summarize_p1.py `
  results/p1-10reps-<timestamp>.csv `
  results/p1-10reps-stats.json
```

`summarize_p1.py`对B0/final的吞吐、p95计算中位数和bootstrap置信区间；2.35×由同一并发下final/B0的吞吐中位数相除得到，p95降幅由两者中位数相减后除以B0得到。注意：这是单机实验，绝对值会随机器负载变化，比较时应使用同一批运行内的B0和final，不要跨机器直接比。

### 4.2 镜像固定

实验时`pretix/standalone:stable`解析到2026.9.1。为了复现时避免`stable`漂移，建议显式设置：

```powershell
$env:PRETIX_IMAGE="pretix/standalone:2026.9.1"
$env:POSTGRES_IMAGE="postgres:16-alpine"
$env:REDIS_IMAGE="redis:7-alpine"
```

如果本地没有该tag，可继续使用已缓存的`stable`镜像，并在`docs/environment.md`记录`docker image inspect`得到的镜像ID/digest；报告中的绝对数值以当时的镜像和数据为准。

## 5. 图表与报告

```powershell
python scripts/make_figures.py
python scripts/render_report_docx.py
```

输出：

- `report/figures/fig_*.png`
- Word 源（本地生成，不提交）
- `51290713114 葛逸涛 Pretix热门开票场景的性能优化 研究报告.pdf`（最终提交版）

## 6. 停止

```powershell
docker compose --project-directory . -f deploy/docker-compose.yml stop
```

不要使用 `docker compose --project-directory . -f deploy/docker-compose.yml down -v` 或 `docker system prune --volumes`；named volume 保存
PostgreSQL 与 pretix 数据。

## 7. 预期值与波动

- smoke：20/20 成功，quota 剩余 19,980；
- baseline：1 worker 约 12–13 orders/s，4 workers 约 26–27 orders/s；
- 8 workers 不再提升，可能出现 409；
- 绝对 p95 受冷/热缓存影响，比较时以相同配置的重复运行中位数为准。

所有原始数据在 `results/`，聚合数据在 `docs/`。







