# Pretix 热门开票场景的端到端性能优化
## 从配额锁到 CPU 上限

> 报告初稿 v0.7 · 2026-11-25  
> 作者：<待填写> · 学号：<待填写>  
> 课程：软件系统优化 · 2026 秋  
> 代码与实验数据：`E:\first_year_master\system_optimize\SO-project2`

---

## 摘要

本文以一个真实在用的开源票务系统 **pretix** 为对象，研究热门场次开票时的端到端性能瓶颈。实验使用 pretix 的真实 external checkout 订单 API，在单机 Docker 环境（8 vCPU / 12.5 GB）中构造单热点配额、多热点配额、不同 Gunicorn worker 数和不同并发的负载，结合 `pg_stat_statements`、`pg_locks` 与容器 CPU 采样分析瓶颈迁移。

主要结果如下：

1. 1 个同步 Gunicorn worker 时，系统吞吐约 **12.3–12.8 orders/s**；增加到 4 workers 后达到约 **26.7 orders/s**，但 8 workers 不再提升；一次 8-worker 运行出现 4 个由 3 秒锁超时导致的 HTTP 409。
2. 单热点配额下，订单事务中的 PostgreSQL advisory lock 查询平均等待 **45.7 ms**（4 workers）和 **190.9 ms**（8 workers）；每单约 **53 条 SQL**，锁查询占订单 API 数据库执行时间的约 **87%**。
3. 保守的 PostgreSQL 配置调优（`shared_buffers`、`work_mem`、WAL/checkpoint 等）没有带来可测收益，说明瓶颈不在缓冲区或 WAL。
4. 将流量分散到 4 个热点 event 后，锁等待降到 **0.26 ms**，但吞吐仍在 **27–35 orders/s** 区间，没有可靠线性提升；此时 pretix 与 PostgreSQL 合计占用约 **6.8–7.0 / 8 核**，CPU 成为新上限。
5. 粗粒度 CPU 绑核（pretix 0–3、PostgreSQL 4–6、Redis 7）反而使 20 并发吞吐从 **32.95** 降到 **24.61 orders/s**，说明简单 cpuset 不是有效优化。
6. 把 Celery 并发从 8 降到 2，5 次 A/B 中 20 并发吞吐从 **33.30** 升到 **39.17 orders/s**，p95 从 **624** 降到 **528 ms**；这是第二个正向优化层。
7. 用 10 次重复复核最终配置：相对 B0，20 并发 **13.38 → 31.40 orders/s（2.35×）**，p95 **1,506 → 658 ms**；50 并发 **13.00 → 29.66 orders/s（2.28×）**，p95 **3,867 → 1,665 ms**。

结论：该负载存在“应用 worker → 单热点配额锁 → CPU”的两阶段瓶颈。加 worker 或做分区都只能解决其中一层；端到端优化必须同时测量锁、SQL、CPU 和尾延迟。

---

## 1. 引言

票务系统的开票场景具有明显的突发性和热点性：大量用户在短时间内抢购少数热门场次，库存必须严格不超卖，用户又对下单延迟高度敏感。直观的优化手段是增加应用服务器或 worker，但在共享库存和共享数据库的系统中，这类手段经常在某个点之后失效。

本文选择一个真实的开源票务系统 pretix，而不是自建的玩具服务。pretix 已被用于数千场活动、累计售出数百万张票（[pretix on PyPI](https://pypi.org/project/pretix/)），其订单路径包含真实的配额、订单、支付、日志、webhook 等业务逻辑。我们通过 pretix 的 external checkout API 创建订单，观察它在热门配额下的真实行为。

本文关注四个问题：

- **RQ1**：应用层 Gunicorn worker 数如何影响吞吐和尾延迟？
- **RQ2**：单热点配额锁在端到端延迟和数据库时间中占多大比例？
- **RQ3**：把流量分散到多个热点后，瓶颈会迁移到哪里？
- **RQ4**：保守的数据库配置优化能否改善该负载？

### 1.1 研究意义与贡献

本文的贡献不是提出新的锁算法，而是给出一套可复现的真实系统实证方法：

1. **真实应用**：在 pretix 的真实订单 API 上测量，而不是 synthetic CRUD 或教学 kernel。
2. **两阶段瓶颈**：把“应用 worker 扩展”和“数据库热点锁”放在同一组实验中，量化 4→8 workers 的收益反转。
3. **瓶颈占比**：用 `pg_stat_statements` 证明锁等待占订单 API DB 时间的约 87%，而不是凭直觉优化 SQL。
4. **负结果**：保守 PostgreSQL 配置调优没有可测收益，说明“调参”不能替代锁分析。
5. **瓶颈迁移**：多热点消除锁等待后，CPU 成为新上限；分区不是充分条件。
6. **可复现**：Docker Compose、fixture、压测脚本、原始数据与图表生成脚本全部保留。

### 1.2 优化层次概览

为了避免“只加 worker”或“只调参数”的单一视角，本文按层次组织实验：

- **请求运行时**：Gunicorn 1 → 4 workers，正向；
- **后台任务/CPU 预算**：Celery 8 → 2，正向；
- **数据库配置**：`shared_buffers`、`work_mem`、WAL/checkpoint，负结果；
- **OS/CPU 绑核**：cpuset 与 web/task 拆分，负结果；
- **架构/分区**：单热点 → 多热点，锁等待下降但 CPU 成为上限，未带来可靠吞吐提升。

其中，**两个正向层**是请求运行时与后台任务/CPU 预算；数据库、CPU 绑核和分区作为
负结果/瓶颈迁移如实报告。每个结论都有对应的 baseline、重复次数和 raw data，不把
负结果包装成正向优化。

---

## 2. 背景与相关工作

### 2.1 pretix 的订单路径

pretix 是 Django 应用，生产部署通常由 Nginx、Gunicorn、Celery、PostgreSQL 和 Redis 组成。一次 external checkout 订单请求的主要路径是：

```text
load generator
  -> Nginx
  -> Gunicorn workers
  -> Django / pretix order API
  -> PostgreSQL (advisory lock, order/position/payment/log writes)
  +-> Redis / Celery (asynchronous background work)
```

图 1 给出了简化路径。订单创建在一个 `transaction.atomic(durable=True)` 中完成；在检查配额之前，pretix 调用 `lock_objects()` 对相关 quota 获取 PostgreSQL advisory lock，锁一直持有到事务结束（[pretix Resource locking](https://docs.pretix.eu/dev/development/implementation/locking.html)）。如果 3 秒内无法获取锁，会抛出锁超时。

![图 1 请求路径与热点配额临界区](figures/fig_architecture.png)

external checkout API 会检查配额、座位和优惠券，并以原子方式创建订单（[pretix external checkout](https://docs.pretix.eu/dev/api/guides/custom_checkout.html)）。本文使用的正是这条真实集成路径，而不是测试专用接口。

### 2.2 相关工作与差异

- **OLTP 锁竞争**：传统数据库性能工作强调热点行、锁粒度和事务长度 [8]。本文的“热点”是 pretix 的 quota advisory lock，而不是普通行锁。
- **尾延迟**：Dean 与 Barroso 的 “The Tail at Scale” [6] 指出尾延迟对大规模服务的影响；本文同时报告 p50/p95/p99，并在 8-worker 场景观察到 409。
- **可扩展性**：USL/Amdahl 类模型 [7] 说明共享串行部分会限制扩展；本文用实验展示“加 worker → 锁等待 → CPU 上限”的两阶段迁移。
- **配置优化**：数据库参数常被当作默认优化手段；本文给出一个负结果：在锁约束下，保守配置调优没有可测收益。
- **与课程案例的区别**：本文不使用矩阵乘法，也不复刻 Redis 案例；pretix 是真实票务应用，优化对象是订单路径、配额锁和运行时/扩容行为。

<div style="page-break-before: always;"></div>

表 1 给出本文与相关方向的对照。不同系统、负载和硬件不可直接比较绝对值；这里列出的是本文可复核的量化结果及其与已有工作的关系。

表 1：相关工作与本文结果对照。

| 方向 | 代表工作/文档 | 关注点 | 本文的差异与结果 |
|---|---|---|---|
| 票务配额锁 | pretix Resource locking [1] | 用 advisory lock 保证配额/座位正确性 | 本文测量其在热门配额下的代价：锁等待 45.7 ms（4 workers）→190.9 ms（8 workers） |
| OLTP 锁竞争 | Kleppmann [8] | 热点行、事务长度、隔离级别 | 本文的热点是 quota advisory lock；4→8 workers 吞吐不升，锁等待约 4.2× |
| 尾延迟 | Dean & Barroso [6] | p95/p99 与尾延迟放大 | 本文报告 p95/p99，并观察到 8-worker 下单次 4 个 HTTP 409 |
| 可扩展性 | USL/Amdahl [7] | 共享串行部分限制扩展 | 本文观察到“worker → 锁 → CPU”的两阶段瓶颈迁移 |
| 配置优化 | PostgreSQL 文档 [5] | 缓冲区、WAL、连接等参数 | 保守调优无显著收益（27.75 vs 27.7 orders/s），说明锁约束下配置不是主要矛盾 |
| 本文 | pretix + 真实订单 API | 端到端、多热点、可复现 | 1→4 workers 约 12.76→26.78 orders/s；多热点锁降至 0.26 ms 但 CPU 达 6.8–7.0/8 核 |

---

## 3. 系统与实验负载

### 3.1 环境

| 项 | 配置 |
|---|---|
| 主机 | Windows + Docker Desktop，8 vCPU，12.5 GB RAM |
| pretix | `pretix/standalone:stable`（2026.9.1） |
| 数据库 | PostgreSQL 16-alpine |
| 缓存/队列 | Redis 7-alpine，Celery |
| Web | Nginx + Gunicorn（worker 数可配） |
| 订单路径 | `POST /api/v1/organizers/solab/events/{event}/orders/` |
| 支付 | `manual`，零价格 item；不接真实支付 |
| 邮件 | `send_mail=false` |

完整环境、镜像版本、端口和脚本前置条件见 `docs/environment.md`。

### 3.2 Fixture 与负载

- organizer：`solab`
- 4 个 event：`hot-event` … `hot-event-4`
- 每个 event 1 个 item、1 个 `Hot quota`（容量 20,000）
- 每单 1 个 position，唯一 email
- 正确性：订单数不能超过 quota；售罄返回 400；不产生超卖

实验变量：

- Gunicorn workers：1 / 2 / 4 / 8
- 并发：20 / 50
- 热点数：1 / 2 / 4
- 每次 200 单；baseline 5 次重复，hotspot 3 次重复
- 每次实验前重置订单和 quota

### 3.3 指标与正确性

- **吞吐**：成功订单数 / 墙钟时间（orders/s）。
- **延迟**：p50 / p95 / p99，单位 ms。
- **成功率**：HTTP 201 订单数 / 总请求数；409 单独统计。
- **正确性**：运行后检查订单数 ≤ quota；quota 耗尽后请求返回 400；不产生超卖。
- **控制变量**：同一镜像、同一 fixture、同一 API；每次只改变 worker 数、数据库配置或热点数。

所有实验使用独立的 synthetic email，不发送邮件，不接真实支付。每次运行保存原始 CSV 和 meta JSON，便于复核。

---

## 4. 方法

采用“测量—分析—优化—验证”的循环，并尽量控制变量：

1. **测量**：记录 p50/p95/p99、吞吐、成功率、HTTP 状态码。
2. **分析**：
    - `pg_stat_statements` 统计 SQL 调用次数与执行时间；
    - `pg_locks` 观察 advisory lock 的 granted/waiting 数量；
    - `docker stats` 采样 pretix 与 PostgreSQL 的 CPU；
    - 阅读 `_perform_order` / `_check_positions` / `lock_objects` 代码，确认锁的作用范围。
3. **优化**：
    - E1：Gunicorn worker 数；
    - E2：保守 PostgreSQL 配置；
    - E3：单热点 vs 多热点（分区对照）。
4. **验证**：每次运行后检查订单数 ≤ quota、售罄行为、409 数量；关键实验重复多次取中位数。

测量工具：

- 自建 Python 标准库压测脚本 `scripts/order_smoke.py`，支持多 event 轮询；
- `scripts/run_baseline.ps1`：worker × 并发矩阵；
- `scripts/run_hotspots.ps1`：热点数 × 并发矩阵；
- 原始 CSV 与 meta JSON 保存在 `results/`。

---

## 5. 结果

### 5.1 Worker 扩展：4 是拐点

表 2：Worker 扩展（5 次重复中位数，每次 200 单）。

| Workers | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 吞吐范围 |
|---:|---:|---:|---:|---:|---:|
| 1 | 20 | 1000/1000 | 1,598.1 | 12.76 | 12.52–12.91 |
| 1 | 50 | 1000/1000 | 4,231.5 | 12.30 | 10.61–12.33 |
| 2 | 20 | 1000/1000 | 925.0 | 22.68 | 20.74–23.65 |
| 2 | 50 | 1000/1000 | 2,291.3 | 21.74 | 21.33–21.93 |
| 4 | 20 | 1000/1000 | 804.7 | **26.78** | 26.62–27.50 |
| 4 | 50 | 1000/1000 | 1,908.6 | **26.74** | 26.23–27.26 |
| 8 | 20 | 996/1000 | 789.6 | 26.32 | 24.64–26.57 |
| 8 | 50 | 1000/1000 | 1,916.0 | 26.07 | 25.93–26.35 |

![图 2 Worker 扩展](figures/fig_worker_scaling.png)

三个观察：

1. 1 → 2 workers 提升最大，约 12.3 → 22 orders/s；
2. 2 → 4 仍有提升，但开始次线性；
3. 4 → 8 没有吞吐收益，p95 基本不变。

8 workers / 20 并发的一次运行出现 **4 个 HTTP 409**：`The server was too busy to process your request.` 这与 pretix 的 3 秒锁获取超时一致。也就是说，超过拐点后，增加 worker 不只是“没有收益”，还会把排队变成失败。

### 5.2 锁等待与 SQL 组成

#### 4 vs 8 workers

以下为**单次 profiling 运行**（每次 200 单、20 并发、单热点），不是 5 次重复的中位数；`pg_stat_statements` 在每次运行前重置。

表 3：4 vs 8 workers 的锁等待与吞吐。

| Workers | 吞吐 | p95 (ms) | 锁查询 mean (ms) | 锁查询总时间 (ms) |
|---:|---:|---:|---:|---:|
| 4 | 24.5 orders/s | 1,583.9 | **45.72** | 9,143.5 |
| 8 | 23.6 orders/s | 1,986.7 | **190.94** | 38,187.2 |

![图 3 4 vs 8 workers 的锁等待与吞吐](figures/fig_lock_4v8.png)

worker 翻倍后，平均锁等待约 **4.2 倍**，吞吐反而略降。这与 5.1 的 409 现象一致：多出来的 worker 主要在等同一把锁。

#### 每单 SQL 与 DB 时间

4 workers / 50 并发 / 200 单的一次 profiling 运行：

- 订单 API 相关 SQL：**53.0 条/单**
- 数据库执行时间：**52.95 ms/单**
- 其中 advisory lock：**46.30 ms/单**，约 **87%**

![图 4 每单 DB 时间分解](figures/fig_db_breakdown.png)

图 4 说明：订单写入、position、payment、log 等 SQL 单条都很便宜；真正昂贵的是等待锁。优化单条 SQL 的收益有限，缩短锁内工作或减少锁竞争才是主要矛盾。

### 5.3 配置优化：负结果

测试的保守配置：

- `shared_buffers=1GB`
- `work_mem=8MB`
- `random_page_cost=1.1`
- `wal_compression=on`
- `checkpoint_timeout=15min`
- `max_wal_size=2GB`
- 保持 `fsync=on`、`synchronous_commit=on`

结果（4 workers，200 单，20 并发）：

表 4：默认 PostgreSQL 与保守调优的对比。

| 配置 | 吞吐中位数 | p95 范围 |
|---|---:|---:|
| PostgreSQL 默认 | 27.75 orders/s | 722–744 ms |
| 调优后 | 27.7 orders/s | 704–800 ms |

![图 5 配置 A/B](figures/fig_config_ab.png)

没有可测收益。第一次 DB 重启后的运行较慢（24.5 orders/s，p95 1,584 ms），作为 warm-up 排除。结论是：在单热点锁约束下，缓冲区和 WAL 配置不是瓶颈；不应通过关闭 durability 来“刷分”。

### 5.4 单热点 vs 多热点：锁消失，CPU 到顶

表 5：单热点 vs 多热点（3 次重复中位数，每次 200 单，4 workers）。

| 热点数 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) |
|---:|---:|---:|---:|---:|
| 1 | 20 | 600/600 | 643.9 | **31.67** |
| 1 | 50 | 600/600 | 1,855.4 | 26.92 |
| 2 | 20 | 600/600 | 728.6 | 28.99 |
| 2 | 50 | 600/600 | 2,227.7 | 25.58 |
| 4 | 20 | 600/600 | 699.6 | 30.02 |
| 4 | 50 | 600/600 | 1,633.3 | **31.00** |

![图 6 热点数对吞吐与 p95 的影响](figures/fig_hotspots.png)

注意：1 热点/20 并发这次为 31.7 orders/s，高于 5.1 的 26.8，主要是 reset 后数据库更“热”、表更小；表内相对比较更有意义。

锁等待的变化非常明显。下表是两次**单次 profiling 运行**，用于观察锁查询本身，不是重复中位数：

| 配置 | 吞吐 | 锁查询 mean |
|---|---:|---:|
| 1 热点 / 20 并发 | 29.5 orders/s | **41.68 ms** |
| 4 热点 / 50 并发 | 35.5 orders/s | **0.26 ms** |

![图 7 多热点使锁等待降低约 160 倍](figures/fig_hotspot_lock.png)

但是，多热点没有带来可靠线性提升。一次 4 热点/50 并发重复只有 27.3 orders/s（p95 2,528 ms）；3 次中位数为 31.0 orders/s，与 1 热点/20 并发的 31.7 基本相同。

原因是 CPU：

- pretix：约 **393–403% CPU**（约 4 核）
- PostgreSQL：约 **288–298% CPU**（约 3 核）
- 合计：约 **6.8–7.0 / 8 核**

![图 8 多热点后的 CPU 上限](figures/fig_cpu.png)

4 热点 + 8 workers 的一次运行反而降到 **30.6 orders/s，p95 2,581 ms**。锁已经不是问题，但 CPU 和 worker 竞争成为新上限。

### 5.5 CPU 绑核：负结果

尝试把 pretix 绑到 CPU 0–3、PostgreSQL 绑到 4–6、Redis 绑到 7，4 workers，200 单/次，
5 次重复：

表 6：CPU 绑核与不绑核的对比。

| 配置 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---|---:|---:|---:|---:|---:|
| unpinned | 20 | 1000/1000 | **616.5** | **32.95** | 32.06–33.74 |
| pinned | 20 | 1000/1000 | 891.2 | 24.61 | 23.23–24.95 |
| unpinned | 50 | 1000/1000 | **1,823.6** | **28.02** | 27.65–28.73 |
| pinned | 50 | 1000/1000 | 2,095.6 | 24.26 | 18.93–24.57 |

绑核后吞吐下降约 25%，p95 变差。原因是 pretix 容器里还有 8 个 Celery 子进程，和 4 个
Gunicorn worker 一起被限制在 4 个核；PostgreSQL 又被限制在 3 个核，余量很小。未绑核时
Linux 调度器反而能在 8 个核之间动态分配。因此粗粒度 cpuset 绑核不是这个负载的有效优化，
最终仍使用 unpinned。

进一步把 web/taskworker 拆成两个容器并分别绑核（web 0–3、db 4–6、task 7），一次
200 单/20 并发为 37.5 orders/s、p95 541 ms；改成 web 0–4、db 5–7 后为 33.4 orders/s。
这两次只是单次快速验证，没有做 10 次重复；37.5 与 unpinned 配置的 run-to-run 波动重叠，
不足以证明稳定收益，而且部署更复杂，因此未保留。细节见 `docs/day2-split.md`。

### 5.6 Celery 并发：第二个正向优化

Celery 默认 8 个子进程，会和 Gunicorn/PostgreSQL 抢 CPU。把 Celery 并发从 8 降到 2，
保持 4 Gunicorn workers、unpinned，200 单/次，5 次重复：

表 7：Celery 并发 8 vs 2。

| Celery 并发 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---:|---:|---:|---:|---:|---:|
| 8 | 20 | 1000/1000 | 624.3 | 33.30 | 27.97–33.56 |
| **2** | 20 | 1000/1000 | **528.3** | **39.17** | 33.67–39.84 |
| 8 | 50 | 1000/1000 | 1,794.3 | 28.13 | 27.87–28.35 |
| **2** | 50 | 1000/1000 | **1,630.1** | **30.81** | 29.84–34.32 |

提升：20 并发 **+17.6%** 吞吐、p95 **-15.4%**；50 并发 **+9.5%** 吞吐、p95 **-9.2%**。
两种配置都 100% 成功。一次 Celery=2 / 50 并发运行结束后，Celery 队列长度为 0，说明
在该负载下后台任务没有明显积压。

注：这是 5 次 A/B 的方向性结果；其中 39.17 偏乐观。10 次重复的最终配置为 31.40 /
29.66 orders/s，见 5.7。最终报告主表采用 10 次中位数。

这构成第二个正向优化层：

1. Gunicorn worker 数（请求运行时）；
2. Celery 并发（后台任务/CPU 预算）。

代价是 webhook、通知、PDF 等后台任务可能排队更久；生产环境需要同时监控 Celery 队列
长度和任务延迟。

### 5.7 最终配置验证

最终配置为 **4 Gunicorn + Celery 2 + unpinned + PostgreSQL 默认**。

- 一键复现：`reproduce.ps1 -Mode best` 输出 `REPRO_PASS`，200/200 成功，DB 订单 200，
  剩余 quota 19,800；
- **10 次重复**：20 并发 **31.40 orders/s**（95% CI 30.36–33.71）、p95 **658.0ms**
  （615.6–682.9）；50 并发 **29.66 orders/s**（29.31–30.10）、p95 **1,665.0ms**
  （1,647.9–1,684.0）；
- 相对 B0：20 并发 13.38 → 31.40（**2.35×**），p95 1,506 → 658ms（**-56.3%**）；
  50 并发 13.00 → 29.66（**2.28×**），p95 3,867 → 1,665ms（**-56.9%**）；
- 售罄验证：创建 230 单后把 quota 设为 230，再尝试 10 单，10/10 返回 HTTP 400；
  订单数保持 230，quota `(0,0)`，无超卖；
- 最终 4-worker + Celery=2 的 10 次重复中 **409 = 0**；
- **100 并发容量点**：5 次重复，33.66 orders/s、p95 2,973.5ms、1000/1000 成功、无 409；
  相比 50 并发吞吐只到 33.66，p95 从 1,665 升到 2,973ms，说明系统在 30–34 orders/s
  附近饱和；
- **CPU 成本**：一次 200 单/50 并发采样为 **145.3 CPU-seconds / 1k orders**
  （应用 86.6、数据库 56.3、Redis 2.4）；
- **Clean-room**：从 `git archive` 的干净副本 + 全新 Docker volume 运行
  `reproduce.ps1 -Mode best`，输出 `REPRO_PASS`，200/200 成功，quota 19,800；
  冷启动 p95 1,140ms、31.7 orders/s，符合未 warm-up 的预期；
- 若业务 SLO 严格要求 p95 ≤ 500ms，20 并发的 658ms 仍未达标；50 并发仍有明显差距。

细节见 `docs/final-validation.md` 和 `docs/p1-results.md`。

---

## 6. 讨论

### 6.1 两阶段瓶颈

实验结果可以概括为：

```text
1 worker: 应用服务器串行
   -> 4 workers: 应用层并行，单热点配额锁成为串行点
   -> 8 workers: 锁等待/超时增加，吞吐不升
   -> 多热点: 锁等待消失，CPU 成为新串行/饱和点
```

这也是为什么单一手段容易失效：

- 只加 worker：在单热点下增加锁等待，甚至触发 409；
- 只做分区：锁消失，但 CPU/DB 仍共享，吞吐不会线性增长；
- 只调数据库参数：锁约束下几乎无效。

### 6.2 对真实票务系统的建议

1. **单热点场景**：
    - 控制并发/排队，避免 3 秒锁超时；
    - 缩短锁内事务，把非关键工作移出临界区；
    - 监控锁等待和 409，而不只看平均延迟。
2. **多热点场景**：
    - 按 event/quota 分区是正确方向，但必须同时做 CPU 容量规划；
    - worker 数不要超过 CPU 能承载的范围；
    - 共享 PostgreSQL 仍是单点，必要时考虑多实例/分库。
3. **配置优化**：
    - 在锁或 CPU 瓶颈下，配置调优的收益有限；
    - 不要用关闭 `fsync`/`synchronous_commit` 换取短期吞吐。
4. **CPU 绑核**：
    - 不要在没有测量 Celery/后台进程的情况下直接按“app/DB 各一半”绑核；
    - 本次粗粒度 cpuset 反而降低吞吐，说明共享容器内的进程结构比核数更重要。
5. **后台任务并发**：
    - Celery 并发要和 Gunicorn/DB 的 CPU 预算一起配置；
    - 降低 Celery 并发可提升订单路径，但必须监控队列长度和任务延迟。

### 6.3 与相关工作的关系

本文不提出新的锁算法，而是对 pretix 的真实订单路径做端到端实证：

- 用 `pg_stat_statements` 量化锁等待在 DB 时间中的占比；
- 用多热点对照证明“锁消失 ≠ 线性扩展”；
- 给出配置优化的负结果；
- 把应用 worker、数据库锁、CPU 容量放在同一个实验框架中。

这补充了通用的尾延迟/可扩展性研究：真实系统的瓶颈往往是多层耦合的，而不是单一资源。

代码层候选（日志移出订单事务、批量 position、合并锁 SQL、以及“重复 order_placed”假设）
在 `docs/code-patch-evaluation.md` 中做了逐项评估：实测 API 路径只发送一次
`order_placed`，不存在“重复发送”；其余候选不是语义风险高，就是对单 position 负载收益
接近零。因此本文不把代码 patch 作为主线，而是把“缩短锁内工作”留作 future work。

---

## 7. 有效性威胁

1. **合成负载**：订单由脚本生成，不是生产 trace；但使用了真实 pretix API、真实配额和订单路径。
2. **单机环境**：8 vCPU 单机，无法验证多机/多 DB；多热点后 CPU 饱和，结论受硬件上限影响。
3. **支付简化**：零价格 + `manual`，未接真实支付网关；订单创建、配额锁、DB 写入仍然真实。
4. **短运行**：每次 200 单、5 次/3 次重复，未做长时间稳态；冷/热缓存会影响绝对值。
5. **版本**：pretix **2026.9.1**；不同版本锁实现可能变化。
6. **测量开销**：`pg_stat_statements` 和 Docker 采样有少量开销；绝对值偏保守。

---

## 8. 复现

### 8.1 启动

```powershell
docker compose up -d
docker compose ps
```

### 8.2 建 fixture

```powershell
docker compose exec -T pretix pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
```

如需 4 个热点：

```powershell
foreach ($e in @('hot-event-2','hot-event-3','hot-event-4')) {
  docker compose exec -T -e PRETIX_EVENT=$e -e QUOTA_SIZE=20000 pretix `
    pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
}
```

### 8.3 运行实验

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_baseline.ps1 `
  -Workers "1,2,4,8" -ConcurrencyLevels "20,50" -Orders 200 -Reps 5

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_hotspots.ps1 `
  -Hotspots "1,2,4" -ConcurrencyLevels "20,50" -Orders 200 -Reps 3
```

### 8.4 生成图表

```powershell
python scripts/make_figures.py
```

原始数据在 `results/`，聚合结果在 `docs/`，图表在 `report/figures/`。

### 8.5 数据与图表来源

表 8：报告表/图与数据源对照。

| 表/图 | 数据源 |
|---|---|
| 表 2、图 2 | `results/baseline-summary-20261117-151112.csv`；逐次运行 `baseline-matrix-20261117-151112.csv` |
| 表 3、图 3 | `docs/day2-profiling.md`；`results/` 下 2026-11-17 的 profiling 运行 |
| 图 4 | `docs/pg-stat-statements-top.csv`；`pg_stat_statements` 聚合 |
| 表 5、图 6 | `results/hotspots-summary-20261118-163810.csv` |
| 图 7 | `docs/day2-hotspots.md`；1/4 热点 profiling 运行 |
| 图 8 | `docker stats` 采样，见 `docs/day2-hotspots.md` |
| 图 5、表 4 | `docs/day2-config-e3.md`；默认/调优各 3–4 次运行 |
| 表 6 | `results/affinity-summary-20261119-125910.csv`；`docs/day2-affinity.md` |
| 表 7 | `results/celery8-summary-20261119-131059.csv`、`results/celery2-summary-20261119-130849.csv`；`docs/day2-celery.md` |
| 5.7 验证 | `docs/final-validation.md`、`docs/p1-results.md`、`docs/cost.md`、`docs/clean-room.md`、`results/p1-10reps-stats.json`、`results/p1-100-summary-20261120-234237.csv`、`results/p1-cpu-cost.csv`；售罄 `results/20261119T053920Z-209fa0-smoke.csv` |

报告中的数字均由上述 CSV/Markdown 记录汇总得到；图表由 `scripts/make_figures.py` 生成。

---

## 9. 结论

本文在真实开源票务系统 pretix 上复现并分析了热门开票的端到端性能问题。实验表明：

- 1 个同步 worker 是初始瓶颈，4 workers 是 8 vCPU 上的拐点；
- 单热点配额锁是第二层瓶颈，8 workers 只会增加锁等待和 409 风险；
- 每单约 53 条 SQL，锁查询占订单 API DB 时间的约 87%；
- 保守 PostgreSQL 配置调优没有可测收益；
- 粗粒度 CPU 绑核反而降低吞吐；
- Celery 并发从 8 降到 2 带来第二个正向提升（5 次 A/B 20 并发 +17.6%，p95 -15.4%；10 次最终配置相对 B0 为 2.35×）；
- 多热点可以消除锁等待，但 CPU 随即成为上限，吞吐不会线性增长。

因此，真实系统的优化不能停留在“加 worker”或“调参数”，而需要沿着请求路径逐层测量，识别当前阶段的串行/饱和资源，再决定是缩短临界区、分区、扩容还是限流。

---

## 参考文献

1. pretix documentation. *Resource locking.* <https://docs.pretix.eu/dev/development/implementation/locking.html>
2. pretix documentation. *Creating an external checkout process.* <https://docs.pretix.eu/dev/api/guides/custom_checkout.html>
3. pretix documentation. *Scaling guide.* <https://docs.pretix.eu/self-hosting/scaling/>
4. pretix on PyPI. <https://pypi.org/project/pretix/>
5. PostgreSQL documentation. *Explicit Locking / Advisory Locks.* <https://www.postgresql.org/docs/current/explicit-locking.html>
6. Dean, J., Barroso, L. A. *The Tail at Scale.* Communications of the ACM, 2013.
7. Gunther, N. J. *Guerrilla Capacity Planning.* Springer, 2007.（USL）
8. Kleppmann, M. *Designing Data-Intensive Applications.* O'Reilly, 2017.
9. 华东师范大学系统优化实验室. 《软件系统优化》课程网站. <https://solelab.tech/sso>
