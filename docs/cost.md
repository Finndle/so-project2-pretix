# CPU 成本指标（补充）

日期：2026-11-20

## 方法

最佳配置（4 Gunicorn + Celery 2 + unpinned），200 单 / 50 并发，先 warm-up 30 单。  
用 cgroup v2 `cpu.stat` 的 `usage_usec` 在运行前后取差值，统计 pretix、PostgreSQL、Redis
的 CPU-seconds。

## 结果

| 服务 | CPU-seconds（200 单） | CPU-seconds / 1k orders |
|---|---:|---:|
| pretix（Gunicorn + Celery + Nginx） | 17.318 | 86.6 |
| PostgreSQL | 11.254 | 56.3 |
| Redis | 0.481 | 2.4 |
| **合计** | **29.053** | **145.3** |

本次运行：200/200 成功，35.2 orders/s，p95 1,396ms，wall 5.69s。

数据：`results/p1-cpu-cost.csv`；原始运行：
`results/20261120T154450Z-d17b04-smoke.csv`

## 解释

- 每 1,000 单约消耗 **145 CPU-seconds**，其中应用约 86.6、数据库约 56.3、Redis 约 2.4；
- 这是单次采样，用于量级参考，不作为严格成本模型；
- 成本必须和延迟/SLO 一起看：单 worker 的 CPU 总量可能更低，但 p95 会差很多；
- 生产环境还应计入网络、存储、空闲容量和后台任务。




