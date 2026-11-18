# 报告大纲与证据矩阵

初稿正文：[report-draft.md](report-draft.md)  
图表：[figures/](figures/)

题目：**Pretix 热门开票场景的端到端性能优化——配额锁临界区、运行时配置与多热点扩容**

## 1. 摘要（待写）

- 真实系统：pretix（Django + PostgreSQL）
- 真实路径：external checkout order API
- 核心发现：
  1. 1 个 sync Gunicorn worker 是初始瓶颈；4 workers 是 8 vCPU 上的拐点。
  2. 单热点 quota 的 PostgreSQL advisory lock 是第二层瓶颈；8 workers 只增加锁等待。
  3. 每单约 53 条 SQL，锁查询占订单 API DB 时间的 ~87%。
  4. 保守 PostgreSQL 配置调优无显著收益。
  5. 多热点消除锁等待，但 CPU 成为新瓶颈；partitioning 不是充分条件。

## 2. 引言

- 票务开票：短时突发、热门场次、有限库存、零超卖。
- 为什么不是“加机器/加 worker”就能解决。
- 研究问题：
  - RQ1：应用层 worker 数如何影响吞吐与尾延迟？
  - RQ2：单热点配额锁在端到端延迟中占多大比例？
  - RQ3：多热点/分区后瓶颈迁移到哪里？
  - RQ4：保守数据库配置优化是否有效？

## 3. 背景与相关工作

- pretix 架构：Nginx / Gunicorn / Django / PostgreSQL / Redis / Celery。
- pretix 配额与 `lock_objects()`：PostgreSQL advisory lock，3 秒超时。
- 相关方向：
  - OLTP 锁竞争与热点行/热点配额。
  - Tail latency、队列论、Little's law。
  - 配置优化与“配置不能修复算法/临界区”的边界。
  - 水平扩容与共享状态瓶颈（USL/Amdahl）。
- 对比：Faiss/Redis 案例只作为方法论参照，不作为工作负载。

## 4. 系统与工作负载

- 版本：pretix stable（2026.x）、PostgreSQL 16、Redis 7、Docker Desktop。
- 硬件：8 vCPU、12.5 GB RAM。
- Fixture：organizer `solab`；4 个 event，每个 1 个 item + 1 个 `Hot quota`（20,000）。
- API：`POST /api/v1/organizers/{org}/events/{event}/orders/`。
- 请求：`send_mail=false`、`payment_provider=manual`、零价格 item。
- 负载：200 单/次；并发 20/50；worker 1/2/4/8；hotspot 1/2/4。
- 正确性：零超卖；售罄返回 400；订单数不超过 quota。

## 5. 方法

- 测量—分析—优化—验证循环。
- 控制变量：同一镜像、同一 DB、同一 API、同一 fixture；每次改一个因素。
- 5 次重复；中位数；记录 p50/p95/p99、吞吐、成功率、状态码。
- `pg_stat_statements` 统计 SQL calls/time。
- `pg_locks` 观察 advisory lock 等待。
- `docker stats` 观察 app/DB CPU。
- 失败/负结果也记录（409、配置无效）。

## 6. 结果

### 6.1 Worker scaling（B0）

表：1/2/4/8 workers × 20/50 并发，5 reps，200 单。

关键：
- 1→4 提升明显；4→8 无吞吐增益。
- 8 workers 出现 409（3 秒锁超时）。
- 4 workers 是当前硬件上的工作点。

### 6.2 锁等待与 SQL 组成

表：4 vs 8 workers 的 lock mean（45.72 ms vs 190.94 ms）。
- 每单 ~53 SQL；~53 ms DB time。
- lock query 占订单 API DB 时间 ~87%。
- 其他 SQL 很便宜；优化单条 SQL 不是首要矛盾。

### 6.3 配置优化（负结果）

- `shared_buffers=1GB`、`work_mem=8MB`、`random_page_cost=1.1`、WAL/checkpoint。
- 默认 27.75 vs 调优 27.7 orders/s；p95 无明显差异。
- 结论：锁约束下配置无效；不关闭 durability。

### 6.4 单热点 vs 多热点

表：1/2/4 hotspots × 20/50 并发，3 reps。
- 4 hotspots：lock mean 0.26 ms（vs 41.68 ms）。
- 吞吐 27–35 orders/s，无稳定线性提升。
- CPU：pretix ~4 核 + PostgreSQL ~3 核 ≈ 6.8–7.0/8 核。
- 结论：分区消除锁，但暴露 CPU 上限；8 workers 更差。

## 7. 讨论

- 两层瓶颈：应用 worker → 单热点锁 → CPU。
- 为什么“加 worker”会反噬：锁等待/超时与 CPU 竞争。
- 为什么“加事件/分区”不是银弹：共享 DB CPU、连接、WAL。
- 对真实票务系统的建议：
  - 单热点：缩短锁内工作、限制并发、排队/拒绝、预热。
  - 多热点：分区/多实例、容量规划、CPU 预算。
  - 配置调优只在非锁瓶颈时有效。
- 有效性威胁：合成负载、单机、零价格/manual payment、短运行、3 reps。

## 8. 复现

- Docker Compose、fixture 脚本、smoke/matrix/hotspot 脚本。
- 原始数据、聚合数据、环境配置、预期结果。
- 一键/逐步命令与前置条件。

## 9. 结论

- 真实系统上定位并验证了两层瓶颈。
- 单热点锁是主要吞吐上限；多热点后 CPU 是上限。
- 配置调优不是万能；需要端到端测量。
- 未来工作：缩短锁内临界区、连接/查询优化、多机/多 DB、正式 TLA+ 或排队模型。

## 10. 证据矩阵

| 主张 | 证据 | 文件 |
|---|---|---|
| 1 worker 是初始瓶颈 | 1 vs 2/4 workers 吞吐 | `docs/day2-baseline.md` |
| 4 workers 是拐点 | 4 vs 8 无增益 | `docs/day2-baseline.md` |
| 单热点锁是主因 | lock mean 45.7 vs 190.9 ms | `docs/day2-profiling.md` |
| 每单 ~53 SQL | `pg_stat_statements` 聚合 | `docs/day2-profiling.md` |
| 配置调优无效 | 默认 vs 调优 A/B | `docs/day2-config-e3.md` |
| 多热点消除锁但 CPU 饱和 | lock 0.26 ms + CPU 6.8–7/8 核 | `docs/day2-hotspots.md` |
| 8 workers 会触发 409 | 996/1000 成功 | `docs/day2-baseline.md` |

## 11. 图表清单

1. 系统架构与请求路径。
2. Worker scaling：吞吐 vs workers；p95 vs workers。
3. 4 vs 8 workers 的 lock mean。
4. 订单 API DB 时间分解（lock vs other）。
5. 单/多 hotspot 吞吐与 p95。
6. 多 hotspot 下 app/DB CPU。
7. 配置 A/B 对比。
8. 方法流程图（measure → analyze → optimize → validate）。
