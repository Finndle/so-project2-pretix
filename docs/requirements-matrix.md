# 作业要求对照

时间线修订见 [`revised-timeline.md`](revised-timeline.md)。

| 课程要求 | 当前落点 | 状态 |
|---|---|---|
| 真实应用负载 | pretix（Django + PostgreSQL）真实票务订单 API | 已有 |
| 明确业务性能指标 | 下单成功率、p95/p99、吞吐、零超卖、409 率 | 已有 |
| 完整测量 | 1/2/4/8 workers，20/50 并发，5 reps，200 单/次 | 已有 |
| 完整分析 | `pg_stat_statements`、`pg_locks`、SQL/order、CPU 采样 | 已有 |
| 完整优化 | worker 数；保守 PostgreSQL 配置；多 hotspot 对照 | 已有 |
| 完整验证 | 零超卖、售罄 400、409 计数、最终配置 REPRO_PASS | 已有 |
| 至少两个软硬件层次 | Gunicorn 请求运行时 + Celery 后台任务/CPU 预算 | 两层正向（均为运行时软件层） |
| 与相关工作对比 | 报告表 1 对照工作 + 本文结果 | 初稿完成 |
| 报告 + 代码 | `report/` + `scripts/` + `docs/` | 初稿 + 验证完成 |
| 环境与配置清单 | `docs/environment.md`、`docker-compose.yml`、`config/` | 已有 |
| 原始/中间/结果数据 | `results/*.csv`、`docs/pg-stat-statements-top.csv`、`results/data-manifest.json` | 已有 |
| 一键/逐步测量脚本 | `reproduce.ps1 -Mode best`、`run_baseline.ps1`、`run_hotspots.ps1`、`run_celery.ps1` | 已有 |
| 全自动化（加分） | 容器化 + 一键 best 复现 + manifest/package | 部分 |
| AI 辅助（加分） | 未使用 | 未做 |
| 形式化验证（加分） | 未做 | 未做 |

## 关于“至少两个软硬件不同层次”

目前有两层**正向**优化：

1. **请求运行时**：Gunicorn 1 → 4 workers，约 12.76 → 26.78 orders/s；
2. **后台任务/CPU 预算**：Celery 8 → 2；5 次 A/B 20 并发 33.30 → 39.17 orders/s；10 次最终配置相对 B0 2.35×、p95 -56.3%。

其他层：

- **负结果**：PostgreSQL 配置调优无收益；粗粒度 CPU 绑核反而下降约 25%；拆分 web/task
  再做 cpuset 布局 A 单次 37.5（落在 unpinned 波动范围，未做 10 reps），布局 B 33.4，未证明稳定收益；
- **架构实验**：多热点把锁等待从 41.68ms 降到 0.26ms，但 CPU 成为上限，吞吐没有可靠提升；
- **仅分析**：锁等待、SQL 组成、CPU 饱和。

严格说，两个正向优化都在软件/运行时栈（请求 worker、后台 worker），不是硬件层；CPU 绑核
和 web/task 拆分是硬件/OS 层尝试，但均为负结果。如果老师要求“一个软件层 + 一个硬件层都正向”，
还需要补一个硬件层正向优化；如果只要求两个不同层次，当前可以按“请求运行时 + 后台任务/CPU 预算”写，
并如实说明硬件隔离负结果。

## 当前不足

1. 只有一台 8 vCPU 机器；多热点后 CPU 饱和，无法验证更大规模。
2. 使用零价格 item + manual payment，未接真实支付。
3. 3–5 次重复，运行时间短；未做更长稳态测试。
4. 代码层 patch 尚未做；目前以运行时/配置/多热点分析为主。
5. 报告是初稿，还需要补充参考文献格式、图表编号检查和最终排版。

## 下一步优先级

1. 报告正文：方法、基线、锁分析、配置负结果、多热点 CPU 结果。
2. 图表：worker scaling、lock wait、SQL 分解、hotspot/CPU。
3. 可选：代码层 patch 或 TLA+ 简化模型（时间允许再做）。
