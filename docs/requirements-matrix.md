# 作业要求对照

时间线修订见 [`revised-timeline.md`](revised-timeline.md)。

| 课程要求 | 当前落点 | 状态 |
|---|---|---|
| 真实应用负载 | pretix（Django + PostgreSQL）真实票务订单 API | 已有 |
| 明确业务性能指标 | 下单成功率、p95/p99、吞吐、零超卖、409 率 | 已有 |
| 完整测量 | 1/2/4/8 workers，20/50 并发，5 reps，200 单/次 | 已有 |
| 完整分析 | `pg_stat_statements`、`pg_locks`、SQL/order、CPU 采样 | 已有 |
| 完整优化 | worker 数；保守 PostgreSQL 配置；多 hotspot 对照 | 已有 |
| 完整验证 | 零超卖、售罄 400、409 计数、重复性检查 | 已有 |
| 至少两个软硬件层次 | 应用运行时（Gunicorn workers） + 数据库锁/配置 + 多热点/CPU | 已有 |
| 与相关工作对比 | outline 已列方向；待写正文 | 待写 |
| 报告 + 代码 | `report/` + `scripts/` + `docs/` | 初稿完成 |
| 环境与配置清单 | `docker-compose.yml`、`config/`、README | 已有 |
| 原始/中间/结果数据 | `results/*.csv`、`docs/pg-stat-statements-top.csv` | 已有 |
| 一键/逐步测量脚本 | `run_baseline.ps1`、`run_hotspots.ps1`、`order_smoke.py` | 已有 |
| 全自动化（加分） | 容器化 + 脚本化 | 部分 |
| AI 辅助（加分） | 未使用 | 未做 |
| 形式化验证（加分） | 未做 | 未做 |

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
