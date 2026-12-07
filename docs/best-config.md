# 当前最佳配置（基于 200 单 / 20–50 并发）

## 配置

| 项 | 值 |
|---|---|
| Gunicorn workers | **4** |
| Celery 并发 | **2**（不是默认 8） |
| CPU 绑核 | **不使用**（unpinned） |
| PostgreSQL | 默认配置（不启用本次测试的调优参数） |
| 热点数 | 1 个时锁等待明显；多热点只有在 CPU 有余量时才有收益 |

## 启动

```powershell
$env:PRETIX_PORT="18000"
$env:PRETIX_WORKERS="4"
docker compose --project-directory . -f deploy/docker-compose.yml -f docker-compose.celery2.yml up -d
```

## 主要数字

- Gunicorn 1 → 4：约 12.76 → 26.78 orders/s（5 reps）；
- Celery 8 → 2（5 次 A/B，20 并发）：33.30 → 39.17 orders/s，p95 624 → 528 ms；
- **10 次重复最终配置**：20 并发 31.40 orders/s、p95 658 ms；50 并发 29.66 orders/s、p95 1,665 ms；
- 相对 B0（10 reps）：20 并发 2.35×、p95 -56.3%；50 并发 2.28×、p95 -56.9%；
- 粗粒度 CPU 绑核：24.61 orders/s，差于 unpinned 32.95；
- PostgreSQL 配置调优：27.75 vs 27.7 orders/s，无收益。

## 注意

- Celery=2 可能让 webhook/通知/PDF 等后台任务排队更久；需要监控队列长度。
- 单热点 quota 仍是锁瓶颈；多热点消除锁后 CPU 成为上限。
- 该配置是 8 vCPU / 12.5 GB 单机 lab 的结果，不应直接外推到生产集群。




