# 拆分 web/taskworker + CPU 隔离（负结果）

日期：2026-11-19

## 目的

前面的 cpuset 实验把 pretix 容器里的 Gunicorn + Celery 一起绑到 4 个核，导致争用。这里
进一步把 `web` 和 `taskworker` 拆成两个容器，再分别绑核：

- web：Nginx + 4 Gunicorn
- task：Celery 2
- DB / Redis 独立

## 布局 A

| 服务 | cpuset |
|---|---|
| web | 0–3 |
| db | 4–6 |
| task | 7 |
| redis | 7 |

一次 200 单 / 20 并发：**37.5 orders/s，p95 541ms**。  
这是单次快速验证，没有做 10 次重复；37.5 与 unpinned 配置的 run-to-run 波动重叠，
不能据此证明稳定收益。

## 布局 B

| 服务 | cpuset |
|---|---|
| web | 0–4 |
| db | 5–7 |
| task | 7 |
| redis | 7 |

一次 200 单 / 20 并发：**33.4 orders/s，p95 638ms**，更差。

## 结论

- 拆分 web/task 并做 CPU 隔离没有做 10 次重复，不能证明稳定正向收益；
- 布局 A 的单次结果落在 unpinned 的波动范围内；布局 B 更差；
- 部署更复杂，因此不保留；
- 当前 8 vCPU 下，Linux 调度器 + Celery=2 的 unpinned 配置仍是默认选择。

因此硬件/OS 层的两个尝试（粗粒度 cpuset、web/task 拆分 + cpuset）都是负结果。最终保留：

```text
4 Gunicorn + Celery 2 + unpinned + PostgreSQL defaults
```

## 产物

- `deploy/docker-compose.split.yml`
- 布局 A/B 为单次快速验证；没有进入 5 次正式表
- 最佳配置见 `docs/best-config.md`




