# 课程项目要求审计（2026-11-19）

## 总体结论

核心要求已满足，**一个解释性风险**：两个正向优化都在软件/运行时层（Gunicorn、Celery），
硬件/OS 层尝试（cpuset、web/task 拆分）都是负结果。如果老师严格按“一软一硬各一层正向”
理解，仍需补一个硬件层正向优化；如果只要求两个不同层次，当前可以成立。

## 逐项审计

| 要求 | 状态 | 证据 | 缺口/动作 |
|---|---|---|---|
| 真实应用负载 | 满足 | pretix 真实 external checkout API；`docs/pretix-setup.md` | 无 |
| 真实工作环境 | 满足 | Docker Compose + PostgreSQL + Redis；`docs/environment.md` | 无 |
| 明确定义负载 | 满足 | 200 单/次、20/50 并发、单/多热点；`docs/day2-baseline.md` | 无 |
| 完整测量 | 满足 | 1/2/4/8 workers × 20/50 × 5 reps；`results/baseline-*` | 无 |
| 完整分析 | 满足 | `pg_stat_statements`、`pg_locks`、CPU、SQL/order；`docs/day2-profiling.md` | 无 |
| 完整优化 | 满足 | Gunicorn 1→4；Celery 8→2；`docs/best-config.md` | 无 |
| 完整验证 | 满足 | `-Mode best` REPRO_PASS；售罄 10/10 400；零超卖；`docs/final-validation.md` | 无 |
| 至少两个不同层次 | **基本满足，解释风险** | 请求运行时（Gunicorn）+ 后台任务/CPU 预算（Celery）；`docs/requirements-matrix.md` | 严格“一软一硬”仍缺硬件层正向；见下 |
| 与相关工作对比 | 满足 | 报告表 1；`report/report-draft.md` | 无直接运行外部系统，已声明不同系统不可直接比 |
| 报告：意义/方法/结果 | 满足 | 报告 1.1/4/5/6 | 需最终校对 |
| 源代码 | 满足 | `scripts/`、`docker-compose*.yml`、`config/` | pretix 是外部依赖，未修改源码 |
| 环境与配置清单 | 满足 | `docs/environment.md`、`docs/pretix-setup.md` | 无 |
| 原始/中间/结果数据 | 满足 | `results/`、`docs/pg-stat-statements-top.csv`、`results/data-manifest.json` | raw CSV 不进 Git，但进提交包 |
| 一键/逐步复现 | 满足 | `reproduce.ps1 -Mode best`、`docs/reproduction.md` | 需 Docker Desktop 已启动 |
| 全自动化（加分） | 部分 | 一键 best + manifest + package | 不自动启动 Docker Desktop |
| AI 辅助（加分） | 未声明 | 无 | 如使用，按课程要求写说明；不把 AI 输出当实验数据 |
| 形式化验证（加分） | 未做 | 无 | 可选；时间不够不做 |
| 个人独立完成 | 需作者确认 | 报告封面留姓名/学号 | 填写封面；如课程要求附声明 |

## 硬件层正向优化：已尝试但失败

| 尝试 | 结果 |
|---|---|
| pretix 0–3 / PostgreSQL 4–6 / Redis 7 | 24.61 vs unpinned 32.95 orders/s（20 并发），更差 |
| web/task 拆分 + cpuset 布局 A | 单次 37.5 orders/s，落在 unpinned 波动范围内，未做 10 reps，不能证明稳定收益 |
| web/task 拆分 + cpuset 布局 B | 单次 33.4 orders/s，更差 |

结论：在 8 vCPU 单机上，Linux 调度器 + Celery=2 的 unpinned 配置最好；没有找到硬件层正向优化。
不要为了“两层”伪造硬件收益；报告已如实写负结果。

## 立即修正项

- [x] 增加 `docs/environment.md`（环境/配置清单）
- [x] 增加 `docs/final-validation.md`（最终配置、售罄、409、REPRO_PASS）
- [x] `reproduce.ps1` 增加 `-Mode best`
- [x] 报告增加 5.7 最终配置验证
- [x] 报告封面留姓名/学号占位
- [x] 提交清单增加“独立完成声明/AI 使用说明”
- [x] 报告/包/GitHub 同步

## 提交前剩余动作

1. 填写报告封面姓名、学号、日期；
2. 按课程要求决定是否附 AI 使用说明/独立完成声明；
3. 最终 PDF 校对（图表编号、引用、页数）；
4. 重新生成 `dist/so-project2-submission-YYYYMMDD.zip`；
5. 12/13 提前邮件提交，12/14 确认回执。
