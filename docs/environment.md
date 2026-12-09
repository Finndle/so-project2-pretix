# 环境与配置清单

## 主机

| 项 | 值 |
|---|---|
| OS | Windows（Docker Desktop Linux containers） |
| Docker Desktop | 29.9.3 |
| CPU | 8 vCPU |
| RAM | 12.5 GB |
| 端口 | pretix `18000 -> 80`（8000 被 Windows excluded range 占用） |
| Python（host） | 3.12.4 |
| PowerShell | 5.1 |
| 绘图 | matplotlib 3.8.4 |
| PDF 渲染 | Edge/Chrome headless |

## 容器

| 服务 | 镜像 | 说明 |
|---|---|---|
| pretix | `pretix/standalone:stable`（实验中为2026.9.1） | Nginx + Gunicorn + Celery + cron；可用`PRETIX_IMAGE`固定版本 |
| db | `postgres:16-alpine` | 默认 PostgreSQL 配置；可用`POSTGRES_IMAGE`覆盖 |
| redis | `redis:7-alpine` | 缓存/队列；可用`REDIS_IMAGE`覆盖 |

启动：

```powershell
$env:PRETIX_PORT="18000"
$env:PRETIX_WORKERS="4"
$env:PRETIX_IMAGE="pretix/standalone:2026.9.1"
docker compose --project-directory . -f deploy/docker-compose.yml up -d
```

最佳配置：

```powershell
docker compose --project-directory . -f deploy/docker-compose.yml -f deploy/docker-compose.celery2.yml up -d
```

## 关键配置

| 项 | 基线 | 最佳配置 |
|---|---|---|
| Gunicorn workers | 1 | **4** |
| Celery 并发 | 8 | **2** |
| CPU 绑核 | 无 | **无** |
| PostgreSQL | 默认 | 默认 |
| 端口 | 18000 | 18000 |

## 数据

- 原始/中间/结果数据：`results/`
- 数据 manifest：`results/data-manifest.json`（由 `scripts/make_manifest.py` 生成）
- 聚合结果：`docs/*.md`、`docs/*.csv`
- 图表：`report/figures/`

## 复现脚本

- `scripts/reproduce.ps1 -Mode smoke|full|best`
- `scripts/run_baseline.ps1`
- `scripts/run_hotspots.ps1`
- `scripts/run_affinity.ps1`
- `scripts/run_celery.ps1`
- `scripts/make_figures.py`
- `scripts/render_report_docx.py`

## 前置条件

- Docker Desktop 已启动；
- 首次运行需拉取约 3.4 GB 的 pretix 镜像；
- 端口 18000 空闲；
- 运行完整矩阵建议 8 vCPU、12 GB+ RAM；
- 脚本是 PowerShell 5.1+；Linux 用户可按 `docs/reproduction.md` 逐步执行。





