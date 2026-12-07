# CPU 绑核实验（负结果）

日期：2026-11-19

## 问题

把 pretix、PostgreSQL、Redis 固定到不同 CPU 核，能否减少争用、提升吞吐/尾延迟？

## 配置

| 服务 | unpinned | pinned |
|---|---|---|
| pretix（含 Gunicorn + Celery） | 0–7 | 0–3 |
| PostgreSQL | 0–7 | 4–6 |
| Redis | 0–7 | 7 |

- 4 Gunicorn workers
- 200 单/次，5 次重复
- 并发 20 / 50
- quota 20,000；每个配置前 reset
- 两种配置都做 30 单 warm-up
- 中间重启容器，确保 cpuset 生效

实现：`deploy/docker-compose.affinity.yml` + `scripts/run_affinity.ps1`

## 结果（5 次中位数）

| 配置 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---|---:|---:|---:|---:|---:|
| unpinned | 20 | 1000/1000 | **616.5** | **32.95** | 32.06–33.74 |
| pinned | 20 | 1000/1000 | 891.2 | 24.61 | 23.23–24.95 |
| unpinned | 50 | 1000/1000 | **1,823.6** | **28.02** | 27.65–28.73 |
| pinned | 50 | 1000/1000 | 2,095.6 | 24.26 | 18.93–24.57 |

## 解释

绑核后吞吐下降约 **25%**（20 并发 32.95 → 24.61），p95 变差。原因很可能是：

1. pretix 容器里不只有 4 个 Gunicorn worker，还有 8 个 Celery 子进程；把它们全部限制在
   4 个核上，CPU 竞争更严重。
2. PostgreSQL 被限制在 3 个核，而它在负载下本来可以使用约 2.7–3.0 个核；余量很小。
3. 未绑核时 Linux 调度器可以在 8 个核之间动态分配，反而更适合这种 app/DB 混合负载。

因此，**粗粒度 cpuset 绑核不是这个负载的有效优化**。它作为一层“OS/CPU 实验”保留了
负结果，但不进入最终推荐配置；最终仍使用 unpinned。

补充：在 Celery=2 下再按同样布局绑核（pretix 0–3、PostgreSQL 4–6、Redis 7），一次
200 单/20 并发只有 35.1 orders/s（p95 588 ms），仍低于 unpinned Celery=2 的 39.17
orders/s（p95 528 ms）。所以降低 Celery 并发后，绑核仍然不是正向优化。

## 产物

- `deploy/docker-compose.affinity.yml`
- `scripts/run_affinity.ps1`
- `results/affinity-20261119-125910.csv`
- `results/affinity-summary-20261119-125910.csv`

## 后续

如果继续做 CPU 层，应只对 **PostgreSQL** 做更细的绑核（保留 pretix 全部核），或者缩小
Celery 并发后再绑核；但当前证据不支持把绑核作为主要优化，先不做。




