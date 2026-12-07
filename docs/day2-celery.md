# Celery 并发实验（正向）

日期：2026-11-19

## 假设

pretix 容器默认启动 8 个 Celery 子进程。它们和 4 个 Gunicorn worker 一起竞争 CPU；把
Celery 并发降到 2，可能把 CPU 让给订单路径，从而提升吞吐/降低 p95。

## 配置

- 4 Gunicorn workers
- unpinned（不绑核）
- 200 单/次，5 次重复
- 并发 20 / 50
- quota 20,000；每个配置前 reset
- 30 单 warm-up
- Celery 8：默认 supervisor 配置
- Celery 2：挂载 `config/supervisord-pretixtask.conf`，命令为
  `pretix taskworker --concurrency=2`

实现：

- `deploy/docker-compose.celery2.yml`
- `config/supervisord-pretixtask.conf`
- `scripts/run_celery.ps1`

## 结果（5 次中位数）

| Celery 并发 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---:|---:|---:|---:|---:|---:|
| 8 | 20 | 1000/1000 | 624.3 | 33.30 | 27.97–33.56 |
| **2** | 20 | 1000/1000 | **528.3** | **39.17** | 33.67–39.84 |
| 8 | 50 | 1000/1000 | 1,794.3 | 28.13 | 27.87–28.35 |
| **2** | 50 | 1000/1000 | **1,630.1** | **30.81** | 29.84–34.32 |

提升：

- 20 并发：**+17.6%** 吞吐，p95 **-15.4%**；
- 50 并发：**+9.5%** 吞吐，p95 **-9.2%**；
- 两种配置都 100% 成功。

注：这是 5 次 A/B 的方向性结果；39.17 偏乐观。10 次重复的最终配置为 20 并发 31.40、
50 并发 29.66 orders/s，见 `docs/p1-results.md`。

## 解释

Celery 8 个进程在订单高峰时和 Gunicorn/PostgreSQL 抢 CPU；降到 2 后，订单路径获得更多
CPU 时间，p95 下降。这是本项目第二个**正向**优化层：

1. Gunicorn worker 数（请求运行时）；
2. Celery 并发（后台任务/CPU 预算）。

## 代价与注意事项

- 降低 Celery 并发可能让 webhook、通知、PDF 等后台任务排队更久；
- 生产环境需要同时监控 Celery 队列长度和任务延迟；
- 本实验没有把 Celery 队列深度作为主指标，后续应补；
- 该配置对本 lab 的 200 单/次负载有效，不代表所有票务负载。

## 产物

- `results/celery8-summary-20261119-131059.csv`
- `results/celery2-summary-20261119-130849.csv`
- `results/celery8-20261119-131059.csv`
- `results/celery2-20261119-130849.csv`
- `scripts/run_celery.ps1`
- `deploy/docker-compose.celery2.yml`
- `config/supervisord-pretixtask.conf`




