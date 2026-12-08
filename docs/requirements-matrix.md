# 作业要求对照



| 课程要求 | 当前落点 | 状态 |
|---|---|---|
| 真实应用负载 | pretix（Django + PostgreSQL）真实票务订单 API | 已有 |
| 明确业务性能指标 | 下单成功率、p95/p99、吞吐、零超卖、409 率 | 已有 |
| 完整测量 | 1/2/4/8 workers，20/50 并发，5 reps，200 单/次 | 已有 |
| 完整分析 | `pg_stat_statements`、`pg_locks`、SQL/order、CPU 采样 | 已有 |
| 完整优化 | Gunicorn worker数；Celery并发；保守PostgreSQL配置；多hotspot对照 | 已有 |
| 完整验证 | 零超卖、售罄400、409计数、最终配置REPRO_PASS、clean-room | 已有 |
| 至少两个软硬件层次 | Gunicorn请求运行时 + Celery后台任务/CPU预算 | 两层正向（均为运行时软件层，按两个运行时层次报告） |
| 与相关工作对比 | 报告§4.3的对照 + 参考文献[1]–[5] | 已完成 |
| 报告 + 代码 | `report/` + `scripts/` + `docs/` + `report/evidence` | 已完成 |
| 环境与配置清单 | `docs/environment.md`、`deploy/docker-compose.yml`、`config/` | 已有 |
| 原始/中间/结果数据 | `results/*.csv`、`docs/pg-stat-statements-top.csv`、`results/data-manifest.json` | 已有 |
| 一键/逐步测量脚本 | `reproduce.ps1 -Mode best`、`run_baseline.ps1`、`run_hotspots.ps1`、`run_p1_10reps.ps1` | 已有 |
| 全自动化（加分） | `reproduce.ps1 -Mode all`覆盖baseline、hotspots、Celery A/B（8→2）、10次重复、汇总、图表、manifest；图表使用冻结中位数常量；需先启动Docker Desktop | 已做（长时运行） |
| AI辅助（加分） | 报告附录A、`docs/ai-use.md`；AI未生成/修改原始数据 | 已使用并说明 |
| 形式化验证（加分） | 简化配额锁模型的有界穷举，`formal/quota_lock.py`、`formal/result.json`；无锁时是“配额守恒被破坏”的反例，不是已观测到orders>QUOTA | 已做（模型级，非源码证明） |

## 关于“至少两个软硬件不同层次”

目前有两层**正向**优化：

1. **请求运行时**：Gunicorn 1 → 4 workers，约 12.76 → 26.78 orders/s；
2. **后台任务/CPU 预算**：Celery 8 → 2；5 次 A/B 20 并发 33.30 → 39.17 orders/s；10 次最终配置相对 B0 2.35×、p95 -56.3%。

其他层：

- **负结果**：PostgreSQL 配置调优无收益；粗粒度 CPU 绑核反而下降约 25%；拆分 web/task
  再做 cpuset 布局 A 单次 37.5（落在 unpinned 波动范围，未做 10 reps），布局 B 33.4，未证明稳定收益；
- **架构实验**：多热点把锁等待从 41.68ms 降到 0.26ms，但 CPU 成为上限，吞吐没有可靠提升；
- **仅分析**：锁等待、SQL 组成、CPU 饱和。

两个正向优化都在软件/运行时栈（请求worker、后台worker），但分属请求路径和后台任务两个运行时层次，按课程项目要求作为两个层次报告。CPU绑核和web/task拆分是硬件/OS层尝试，均为负结果；如老师要求“一软一硬各一层正向”，需要再确认。

## 当前不足

1. 只有一台8 vCPU机器；多热点后CPU饱和，无法验证更大规模。
2. 使用零价格item + manual payment，未接真实支付。
3. 未做多机/长稳态测试，p95受冷/热缓存影响。
4. 未做pretix源码patch；目前以运行时、配置和多热点分析为主。
5. 形式化验证只覆盖简化的配额锁模型，不是pretix源码级证明。

## 提交前优先级

1. 12/8：最后检查报告、README、数据和脚本；本地与远程同步；
2. 12/9：发送前把仓库改为 public，并用未登录浏览器确认链接可访问；
3. 12/9：发送 GitHub 地址，不再发压缩包；
4. 12/10：确认对方能打开并确认回执。






