# Pretix 热门开票场景的性能优化

## 一次从配额锁到 CPU 上限的排查

> 课程项目报告（提交候选）· 2026-11-30  
> 作者：葛逸涛 · 学号：51290713114  
> 课程：软件系统优化 · 2026 秋  
> 代码与实验数据：`E:\first_year_master\system_optimize\SO-project2`

---

## 摘要

本文以开源票务系统 pretix 为研究对象，分析热门场次开票时的性能瓶颈。实验使用 pretix 真实的 external checkout 订单接口，在 8 vCPU / 12.5 GB 的 Windows 主机上通过 Docker Compose 部署 pretix、PostgreSQL 16 和 Redis 7。实验变量包括 Gunicorn worker 数、Celery 并发、配额热点数和 PostgreSQL 配置；分析手段包括 `pg_stat_statements`、`pg_locks` 和容器 CPU 采样。

实验结果表明，1 个 Gunicorn worker 时系统吞吐约为 12.3–12.8 orders/s，增加到 4 个 worker 后达到约 26.7 orders/s，但继续增加到 8 个 worker 时吞吐不再提升，并出现 4 个 HTTP 409。单热点配额下，advisory lock 的平均等待时间为 45.7 ms（4 workers）至 190.9 ms（8 workers）；每单约 53 条 SQL，锁等待约占订单 API 数据库执行时间的 87%。将流量分散到 4 个 event 后，锁等待降至 0.26 ms，但 pretix 与 PostgreSQL 合计占用 6.8–7.0 / 8 核，CPU 成为新的上限。

在优化方面，保守的 PostgreSQL 参数调整未产生可测收益；粗粒度 CPU 绑核使 20 并发吞吐从 32.95 降至 24.61 orders/s；web 与 taskworker 拆分后绑核也未表现出稳定收益。相比之下，将 Celery 并发从 8 降至 2 取得了正向效果：5 次 A/B 实验中，20 并发吞吐由 33.30 升至 39.17 orders/s，但该结果偏乐观；10 次重复后，最终配置相对 B0 在 20 并发下为 13.38 → 31.40 orders/s，p95 由 1,506 降至 658 ms；50 并发下为 13.00 → 29.66 orders/s，p95 由 3,867 降至 1,665 ms。

总体而言，该负载的瓶颈呈现“应用 worker → 单热点配额锁 → CPU”的逐层暴露过程。每解决一层，下一层才会成为主要矛盾。本文保留了负结果和实验局限，以便后续复核。

---

## 1. 引言

### 1.1 研究背景

热门场次开票时，大量用户会在短时间内抢购少数配额，系统既需要保证不超卖，又需要控制下单延迟。直观的优化方式是增加 Gunicorn worker 数，但在共享库存和共享数据库的系统中，这一手段往往在某个点之后失效。

本文选择 pretix 而非自建的 CRUD 示例，是因为 pretix 是实际投入使用的票务系统，其订单路径包含配额、订单、支付、日志和 webhook 等业务逻辑，external checkout API 也是面向集成方的真实接口。需要说明的是，本文的数据只代表单机实验环境，不等同于生产集群的绝对性能。

受课程项目周期和一台 8 vCPU 主机的限制，本文未开展多机、分库或生产集群实验，也未修改 pretix 源码。这些限制在第 7 节统一说明。

### 1.2 研究问题

本文关注四个问题：

- Gunicorn worker 数从 1 增加到 8 时，吞吐与 p95 如何变化？
- 单热点配额锁在订单请求中占多大比例？
- 将流量分散到多个热点后，瓶颈会转移到哪里？
- 保守的 PostgreSQL 配置调优能否改善该负载？

### 1.3 主要工作

本文的主要工作包括三个部分：

1. 在控制变量的前提下，测量 1/2/4/8 个 Gunicorn worker、20/50 并发下的吞吐、p50/p95/p99 和成功率；
2. 结合 `pg_stat_statements`、`pg_locks` 和 `docker stats` 分析 4 个 worker 之后吞吐不再增长的原因，并比较单热点与多热点；
3. 评估 PostgreSQL 参数、CPU 绑核、web/task 拆分和 Celery 并发四类优化，最终保留 Gunicorn 与 Celery 两个正向改动。

### 1.4 优化层次与报告组织

为避免只关注单一参数，本文将实验按层次组织：

- 请求运行时：Gunicorn worker 数；
- 后台任务/CPU 预算：Celery 并发；
- 数据库配置：`shared_buffers`、`work_mem`、WAL/checkpoint；
- OS/CPU 绑核：cpuset、web/task 拆分；
- 架构/分区：单热点与多热点。

其中前两层取得了正向收益；后几层要么为负结果，要么只是将瓶颈从一处转移到另一处。后文按此顺序展开。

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

external checkout API 会检查配额、座位和优惠券，并以原子方式创建订单（[pretix external checkout](https://docs.pretix.eu/dev/api/guides/custom_checkout.html)）。本文使用的就是这条真实集成路径，没有走测试专用接口。

### 2.2 相关工作与差异

本文主要参考了四类工作。第一类是数据库锁竞争，Kleppmann 的书里讲到热点行、事务长度和隔离级别 [8]；本文关注的热点不是普通行锁，而是 pretix 自己封装的 quota advisory lock。第二类是尾延迟，Dean 和 Barroso 的 *The Tail at Scale* [6] 提醒不能只看平均延迟，因此实验同时记录 p50/p95/p99 和 409。第三类是可扩展性模型，USL/Amdahl [7] 说明共享串行部分会限制扩展，本文实验中也观察到“加 worker → 锁等待 → CPU 上限”的过程。第四类是数据库配置，PostgreSQL 文档中讨论了缓冲区、WAL 和连接参数 [5]，但本文在该负载上未测出明显收益。

与课程中的矩阵乘法、Redis 案例相比，本文的研究对象是真实票务系统的订单路径。它不如标准 benchmark 那样干净，但也正因如此，才能观察到应用 worker、数据库锁和 CPU 之间的相互影响。

<div style="page-break-before: always;"></div>

表 1 整理了相关方向的对照。不同系统、负载和硬件不能直接比较绝对值，该表主要用于说明本文实验与已有工作的关系。

表 1：相关工作与本实验对照。

| 方向 | 代表工作/文档 | 关注点 | 本文实验与结果 |
|---|---|---|---|
| 票务配额锁 | pretix Resource locking [1] | 用 advisory lock 保证配额/座位正确性 | 测到锁等待 45.7 ms（4 workers）→190.9 ms（8 workers） |
| OLTP 锁竞争 | Kleppmann [8] | 热点行、事务长度、隔离级别 | 热点是 quota advisory lock；4→8 workers 吞吐不升，锁等待约 4.2× |
| 尾延迟 | Dean & Barroso [6] | p95/p99 与尾延迟放大 | 同时记录 p95/p99，8-worker 下单次出现 4 个 HTTP 409 |
| 可扩展性 | USL/Amdahl [7] | 共享串行部分限制扩展 | 观察到“worker → 锁 → CPU”的两阶段瓶颈 |
| 配置优化 | PostgreSQL 文档 [5] | 缓冲区、WAL、连接等参数 | 保守调优无显著收益（27.75 vs 27.7 orders/s） |
| 本实验 | pretix + 真实订单 API | 多热点、可复现 | 1→4 workers 约 12.76→26.78 orders/s；多热点锁降至 0.26 ms 但 CPU 达 6.8–7.0/8 核 |

---

## 3. 系统与实验负载

### 3.1 环境

实验在 Windows 主机的 Docker Desktop 环境中完成，容器为 Linux 环境，具体配置如下：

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

完整的环境、镜像版本、端口和脚本前置条件记录在 `docs/environment.md` 中。这里补充两个实际遇到的问题：一是 Windows 排除了 8000 附近的端口，因此 pretix 映射到 18000；二是 pretix 的订单数据不能直接按外键删除，最终采用带保护的 `TRUNCATE`。这些问题与性能结论无关，但会影响复现，故一并记录。

### 3.2 Fixture 与负载

为保证每次实验的起点一致，实验建立了固定的 fixture：

- organizer：`solab`；
- 4 个 event：`hot-event` 到 `hot-event-4`；
- 每个 event 1 个 item、1 个 `Hot quota`（容量 20,000）；
- 每单 1 个 position，email 用唯一值；
- 正确性要求：订单数不能超过 quota，售罄返回 400，不产生超卖。

实验变量：

- Gunicorn workers：1 / 2 / 4 / 8；
- 并发：20 / 50；
- 热点数：1 / 2 / 4；
- 每次 200 单；baseline 重复 5 次，hotspot 重复 3 次；
- 每次实验前重置订单和 quota，先跑一小段 warm-up。

### 3.3 指标与正确性

本文主要考察四个指标：

- 吞吐：成功订单数除以墙钟时间，单位 orders/s；
- 延迟：p50 / p95 / p99，单位 ms；
- 成功率：HTTP 201 的订单数除以总请求数，409 单独统计；
- 正确性：运行后检查订单数 ≤ quota，quota 耗尽后请求返回 400，不产生超卖。

控制变量方面，实验尽量保持同一镜像、同一 fixture 和同一 API，每次只改变一个因素：worker 数、数据库配置或热点数。所有订单均使用 synthetic email，不发送邮件，也不连接真实支付。每次运行保存原始 CSV 和 meta JSON，便于复核。

---

## 4. 方法

实验方法遵循“测量—分析—优化—验证”的流程：

1. 先跑 baseline，记录 p50/p95/p99、吞吐、成功率和 HTTP 状态码；
2. 如果吞吐不涨或延迟变差，就去数据库里看 SQL 和锁：用 `pg_stat_statements` 统计调用次数和执行时间，用 `pg_locks` 看 advisory lock 的 granted/waiting 数量，用 `docker stats` 采样 pretix 和 PostgreSQL 的 CPU；
3. 再回到 pretix 代码里确认锁的范围，主要看 `_perform_order`、`_check_positions` 和 `lock_objects` 这几个函数；
4. 根据怀疑点做对照实验，最后用重复运行和正确性检查确认结果。

实验分三组：

- E1：Gunicorn worker 数（1/2/4/8）；
- E2：保守的 PostgreSQL 配置；
- E3：单热点 vs 多热点。

后面又补了 CPU 绑核和 Celery 并发两组，因为 E1/E3 的结果显示瓶颈在 CPU 和后台进程上。

测量工具为自建的 Python 标准库脚本 `scripts/order_smoke.py`，支持多 event 轮询；外层通过 `scripts/run_baseline.ps1` 和 `scripts/run_hotspots.ps1` 运行矩阵，原始 CSV 和 meta JSON 保存在 `results/` 下。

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

表 2 表明，1 到 2 个 worker 的提升最大，约从 12.3 增至 22 orders/s；2 到 4 仍有提升，但已开始变慢；4 到 8 基本不涨，p95 也没有明显改善。

8 workers / 20 并发的一次运行里出现了 4 个 HTTP 409，返回的是 `The server was too busy to process your request.`。这和 pretix 的 3 秒锁获取超时是对得上的。也就是说，超过拐点之后，继续加 worker 不只是“没收益”，还会把排队变成失败。

### 5.2 锁等待与 SQL 组成

#### 4 vs 8 workers

下面这组是单次 profiling 运行（每次 200 单、20 并发、单热点），不是 5 次重复的中位数；`pg_stat_statements` 在每次运行前都重置了。

表 3：4 vs 8 workers 的锁等待与吞吐。

| Workers | 吞吐 | p95 (ms) | 锁查询 mean (ms) | 锁查询总时间 (ms) |
|---:|---:|---:|---:|---:|
| 4 | 24.5 orders/s | 1,583.9 | **45.72** | 9,143.5 |
| 8 | 23.6 orders/s | 1,986.7 | **190.94** | 38,187.2 |

![图 3 4 vs 8 workers 的锁等待与吞吐](figures/fig_lock_4v8.png)

worker 翻倍之后，平均锁等待差不多是原来的 4.2 倍，吞吐反而还降了一点。这和 5.1 的 409 是同一个现象：多出来的 worker 并没有在做有用的事，主要在等同一把锁。

#### 每单 SQL 与 DB 时间

4 workers / 50 并发 / 200 单的一次 profiling 运行里：

- 订单 API 相关 SQL：53.0 条/单；
- 数据库执行时间：52.95 ms/单；
- 其中 advisory lock：46.30 ms/单，约 87%。

![图 4 每单 DB 时间分解](figures/fig_db_breakdown.png)

图 4 中订单写入、position、payment、log 等 SQL 的单条开销都不高，真正占时间的是等待锁。因此，优化单条 SQL 的收益有限，重点应放在缩短锁内工作或减少锁竞争上。

### 5.3 配置优化：负结果

测试的是一组较保守的 PostgreSQL 配置：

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

未测出收益。第一次数据库重启后的运行较慢（24.5 orders/s，p95 1,584 ms），将其作为 warm-up 排除。该结果说明，在单热点锁限制下，缓冲区和 WAL 配置不是主要矛盾；实验也没有通过关闭 durability 来换取吞吐。

<div style="page-break-before: always;"></div>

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

这里 1 热点/20 并发跑出了 31.7 orders/s，比 5.1 的 26.8 高，主要是 reset 之后数据库更“热”、表也更小。所以这张表更适合看同一批实验内部的相对关系，不适合直接和 5.1 的绝对值比。

锁等待的变化很明显。下面两次是单次 profiling 运行，用来看锁查询本身，不是重复中位数：

| 配置 | 吞吐 | 锁查询 mean |
|---|---:|---:|
| 1 热点 / 20 并发 | 29.5 orders/s | **41.68 ms** |
| 4 热点 / 50 并发 | 35.5 orders/s | **0.26 ms** |

![图 7 多热点使锁等待降低约 160 倍](figures/fig_hotspot_lock.png)

但多热点并没有带来线性的吞吐提升。一次 4 热点/50 并发重复只有 27.3 orders/s（p95 2,528 ms），3 次中位数是 31.0 orders/s，和 1 热点/20 并发的 31.7 差不多。

原因在 CPU：

- pretix：约 393–403% CPU（约 4 核）；
- PostgreSQL：约 288–298% CPU（约 3 核）；
- 合计：约 6.8–7.0 / 8 核。

![图 8 多热点后的 CPU 上限](figures/fig_cpu.png)

4 热点 + 8 workers 的一次运行反而降到 30.6 orders/s、p95 2,581 ms。锁已经不是问题了，但 CPU 和 worker 之间的竞争变成了新的上限。

### 5.5 CPU 绑核：负结果

实验初期曾尝试将进程按核分离，具体为 pretix 绑 CPU 0–3、PostgreSQL 绑 4–6、Redis 绑 7，4 workers，200 单/次，5 次重复：

表 6：CPU 绑核与不绑核的对比。

| 配置 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---|---:|---:|---:|---:|---:|
| unpinned | 20 | 1000/1000 | **616.5** | **32.95** | 32.06–33.74 |
| pinned | 20 | 1000/1000 | 891.2 | 24.61 | 23.23–24.95 |
| unpinned | 50 | 1000/1000 | **1,823.6** | **28.02** | 27.65–28.73 |
| pinned | 50 | 1000/1000 | 2,095.6 | 24.26 | 18.93–24.57 |

绑核后吞吐下降约 25%，p95 也更差。原因在于：pretix 容器中不只有 4 个 Gunicorn worker，还有 8 个 Celery 子进程，它们一起被限制在 4 个核上；PostgreSQL 又被限制在 3 个核，余量很小。未绑核时，Linux 调度器可以在 8 个核之间动态分配。因此，粗粒度 cpuset 对该负载没有帮助，最终仍采用 unpinned。

此外，还尝试过将 web 与 taskworker 拆分为两个容器再分别绑核（web 0–3、db 4–6、task 7），一次 200 单/20 并发为 37.5 orders/s、p95 541 ms；改为 web 0–4、db 5–7 后为 33.4 orders/s。这两次仅作快速验证，没有做 10 次重复；37.5 与 unpinned 的波动范围重叠，不能说明存在稳定收益，且部署更复杂，因此未保留。细节见 `docs/day2-split.md`。

<div style="page-break-before: always;"></div>

### 5.6 Celery 并发：第二个正向优化

Celery 默认使用 8 个子进程，会与 Gunicorn 和 PostgreSQL 竞争 CPU。本文将 Celery 并发从 8 降至 2，保持 4 个 Gunicorn worker、unpinned，200 单/次，5 次重复：

表 7：Celery 并发 8 vs 2。

| Celery 并发 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---:|---:|---:|---:|---:|---:|
| 8 | 20 | 1000/1000 | 624.3 | 33.30 | 27.97–33.56 |
| **2** | 20 | 1000/1000 | **528.3** | **39.17** | 33.67–39.84 |
| 8 | 50 | 1000/1000 | 1,794.3 | 28.13 | 27.87–28.35 |
| **2** | 50 | 1000/1000 | **1,630.1** | **30.81** | 29.84–34.32 |

20 并发下吞吐提升约 17.6%，p95 降了 15.4%；50 并发下提升约 9.5%，p95 降了 9.2%，两种配置都是 100% 成功。一次 Celery=2 / 50 并发跑完后，Celery 队列长度是 0，说明这个负载下后台任务没有明显积压。

不过要说明，这是 5 次 A/B 的结果，39.17 偏乐观。10 次重复后最终配置是 31.40 / 29.66 orders/s，见 5.7；报告主表用的是 10 次中位数。

这样就有了第二个正向改动：Gunicorn worker 数管请求运行时，Celery 并发管后台任务和 CPU 预算。代价是 webhook、通知、PDF 这些后台任务可能排队更久，生产上要同时看队列长度和任务延迟。

### 5.7 最终配置验证

最后保留的配置是 4 Gunicorn + Celery 2 + unpinned + PostgreSQL 默认。

- 一键复现：`reproduce.ps1 -Mode best` 输出 `REPRO_PASS`，200/200 成功，DB 订单 200，剩余 quota 19,800；
- 10 次重复：20 并发 31.40 orders/s（95% CI 30.36–33.71）、p95 658.0 ms（615.6–682.9）；50 并发 29.66 orders/s（29.31–30.10）、p95 1,665.0 ms（1,647.9–1,684.0）；
- 相对 B0：20 并发 13.38 → 31.40（2.35×），p95 1,506 → 658 ms（-56.3%）；50 并发 13.00 → 29.66（2.28×），p95 3,867 → 1,665 ms（-56.9%）；
- 售罄验证：先创建 230 单，把 quota 设为 230，再尝试 10 单，10/10 返回 HTTP 400；订单数保持 230，quota 是 `(0,0)`，没有超卖；
- 最终 4-worker + Celery=2 的 10 次重复里 409 = 0；
- 100 并发容量点：5 次重复，33.66 orders/s、p95 2,973.5 ms、1000/1000 成功、无 409；相比 50 并发，吞吐只到 33.66，p95 从 1,665 升到 2,973 ms，说明系统在 30–34 orders/s 附近已经饱和；
- CPU 成本：一次 200 单/50 并发采样是 145.3 CPU-seconds / 1k orders（应用 86.6、数据库 56.3、Redis 2.4）；
- Clean-room：从 `git archive` 的干净副本 + 全新 Docker volume 运行 `reproduce.ps1 -Mode best`，输出 `REPRO_PASS`，200/200 成功，quota 19,800；冷启动 p95 1,140 ms、31.7 orders/s，符合没有 warm-up 的预期；
- 如果业务严格要求 p95 ≤ 500 ms，20 并发的 658 ms 还是没有达标，50 并发差距更明显。

细节在 `docs/final-validation.md` 和 `docs/p1-results.md`。

---

## 6. 讨论

### 6.1 瓶颈演化

综合各组实验，瓶颈的演化过程可以概括为：

```text
1 worker: 应用服务器串行
   -> 4 workers: 应用层并行，单热点配额锁成为串行点
   -> 8 workers: 锁等待/超时增加，吞吐不升
   -> 多热点: 锁等待消失，CPU 成为新的饱和点
```

这也解释了实验初期容易出现的误判。只增加 worker，在单热点下会把更多请求堆到同一把锁上，甚至触发 409；只做分区，锁虽然消失，但 CPU 和数据库仍然共享，吞吐不会线性增长；只调数据库参数，在锁约束下几乎没有效果。

### 6.2 实践启示

基于上述结果，可归纳出以下实践启示：

- 单热点场景下，先控制并发和排队，别让请求堆到 3 秒锁超时；同时盯锁等待和 409，不能只看平均延迟；
- 按 event/quota 分区方向是对的，但要同时算 CPU 容量；worker 数不是越多越好，超过 CPU 能承载的范围就会互相抢；
- 数据库参数不是万能药，在锁或 CPU 是瓶颈时，调参的收益很有限；也不应该靠关 `fsync`/`synchronous_commit` 来换短期吞吐；
- 绑核之前应首先确认容器内有哪些进程。本次 pretix 容器中同时运行 Gunicorn 和 Celery，按“app 一半、DB 一半”进行粗粒度绑核反而更差；
- Celery 并发要和 Gunicorn、数据库一起考虑。降 Celery 并发能改善订单路径，但后台任务可能排队，生产上要看队列长度和任务延迟。

### 6.3 与已有工作的关系

本文未提出新的锁算法，主要对 pretix 的真实订单路径进行了测量：

- 用 `pg_stat_statements` 量出锁等待在数据库时间里的占比；
- 用多热点对照说明“锁消失不等于线性扩展”；
- 给出 PostgreSQL 配置调优的负结果；
- 把应用 worker、数据库锁和 CPU 放在同一组实验里看。

这算是对通用尾延迟/可扩展性研究的一个具体补充：真实系统里的瓶颈往往是几层耦合在一起的，不是单一资源。

代码层也评估了几个候选：将日志移出订单事务、批量写 position、合并锁 SQL，以及最初怀疑的“重复发送 `order_placed`”。逐项检查后，实测 API 路径只发送一次 `order_placed`，不存在重复发送；其他候选要么语义风险较高，要么对单 position 负载收益很小。因此，本文未修改 pretix 源码，而将“缩短锁内工作”留作后续工作。评估过程见 `docs/code-patch-evaluation.md`。

---

## 7. 实验局限与有效性威胁

本文实验存在以下局限：

1. 订单是脚本生成的，不是生产 trace；虽然用的是真实 pretix API、真实配额和订单路径，但请求分布和真实用户行为还是有差距。
2. 只有一台 8 vCPU 的机器，没法验证多机、分库或多实例；多热点之后 CPU 饱和，结论也受这台机器的上限影响。
3. 支付用的是零价格 + `manual`，没有接真实支付网关；订单创建、配额锁和数据库写入还是真实的。
4. 每次只跑 200 单，重复 5 次或 3 次，没有做长时间稳态；冷/热缓存会影响绝对值。
5. 版本是 pretix 2026.9.1，不同版本的锁实现可能会变。
6. `pg_stat_statements` 和 Docker 采样本身有少量开销，绝对值可能偏保守。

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

通过本项目，可以得出以下结论：

- 1 个同步 worker 是初始瓶颈，4 个 worker 是这台 8 vCPU 机器上的拐点；
- 单热点配额锁是第二层瓶颈，8 个 worker 只会增加锁等待和 409 风险；
- 每单大约 53 条 SQL，锁查询占了订单 API 数据库时间的 87% 左右；
- 保守的 PostgreSQL 配置调优没有测出收益；
- 粗粒度 CPU 绑核反而降低了吞吐；
- Celery 并发从 8 降到 2 是第二个正向改动：5 次 A/B 中 20 并发提升 17.6%、p95 降 15.4%；10 次重复的最终配置相对 B0 是 2.35×；
- 多热点可以消除锁等待，但 CPU 会立刻变成新的上限，吞吐不会线性增长。

后续工作可以从缩短锁内工作、将非关键逻辑移出订单事务，或在多热点基础上进行更细的 CPU 容量规划三个方向展开。受时间和机器限制，本文未进行代码 patch 和多机实验，相关限制已在第 7 节说明。

---

## 附录 A：课程要求对照

- 真实应用负载：pretix 真实 external checkout API，Docker Compose + PostgreSQL + Redis，不是矩阵乘法或 Redis 教学案例。
- 完整测量：1/2/4/8 workers × 20/50 并发 × 5 次重复；最终配置 20/50 并发 × 10 次重复；100 并发容量点。
- 完整分析：`pg_stat_statements`、`pg_locks`、容器 CPU、每单 SQL/DB 时间分解。
- 完整优化：请求运行时用 Gunicorn 1 → 4；后台任务/CPU 预算用 Celery 8 → 2。
- 完整验证：`REPRO_PASS`、200/200 成功、售罄 10/10 HTTP 400、零超卖、409=0；git archive + 全新 volume 的 clean-room 复现。
- 两个层次：请求运行时 + 后台任务/CPU 预算，两者都是正向；数据库配置、OS/CPU 绑核、web/task 拆分是负结果，报告里如实写了。
- 报告 + 代码 + 环境 + 数据：`report/`、`scripts/`、`docker-compose*.yml`、`config/`、`docs/environment.md`、`results/` 与 `results/data-manifest.json`。
- 复现：`scripts/reproduce.ps1 -Mode best` 一键启动并验证；非全自动步骤和前置条件见 `docs/reproduction.md`、`docs/environment.md`。
- 限制：单机 8 vCPU；未做多机/生产集群；没有找到硬件层正向优化；严格 p95 ≤ 500ms 的 SLO 没有完全达标。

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
