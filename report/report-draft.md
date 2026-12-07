# Pretix热门开票场景的性能优化

## 一次从配额锁到CPU上限的排查

> 课程项目报告 · 2026-12-04  
> 作者：葛逸涛 · 学号：51290713114  
> 课程：系统优化 · 2026秋  
> 代码与实验数据：`E:\first_year_master\system_optimize\SO-project2`

---

## 摘要

本文以开源票务系统pretix为研究对象，分析热门场次开票时的性能瓶颈。实验使用pretix真实的external checkout订单接口，在8 vCPU / 12.5 GB的Windows主机上通过Docker Compose部署pretix、PostgreSQL 16和Redis 7。实验变量包括Gunicorn worker数、Celery并发、配额热点数和PostgreSQL配置；分析手段包括 `pg_stat_statements`、`pg_locks` 和容器CPU采样。

实验结果表明，1个Gunicorn worker时系统吞吐约为12.3–12.8 orders/s，增加到4个worker后达到约26.7 orders/s，但继续增加到8个worker时吞吐不再提升，并出现4个HTTP 409。单热点配额下，advisory lock的平均等待时间为45.7 ms（4 workers）至190.9 ms（8 workers）；每单约53条SQL，锁等待约占订单API数据库执行时间的87%。将流量分散到4个event后，锁等待降至0.26 ms，但pretix与PostgreSQL合计占用6.8–7.0 / 8核，CPU成为新的上限。

在优化方面，保守的PostgreSQL参数调整未产生可测收益；粗粒度CPU绑核使20并发吞吐从32.95降至24.61 orders/s；web与taskworker拆分后绑核也未表现出稳定收益。相比之下，将Celery并发从8降至2取得了正向效果：5次A/B实验中，20并发吞吐由33.30升至39.17 orders/s，但该结果偏乐观；10次重复后，最终配置相对B0在20并发下为13.38→31.40 orders/s，p95由1,506降至658 ms；50并发下为13.00→29.66 orders/s，p95由3,867降至1,665 ms。

总体而言，该负载的瓶颈呈现“应用worker→单热点配额锁→CPU”的逐层暴露过程。每解决一层，下一层才会成为主要矛盾。本文保留了负结果和实验局限，以便后续复核。

---

## 1. 引言

### 1.1 研究背景

热门场次开票时，大量用户会在短时间内抢购少数配额，系统既需要保证不超卖，又需要控制下单延迟。直观的优化方式是增加Gunicorn worker数，但在共享库存和共享数据库的系统中，这一手段往往在某个点之后失效。实验首先沿着这一思路扩展worker，直到4个worker之后吞吐不再增长，才转向数据库锁和CPU。

本文选择pretix而非自建的CRUD示例，是因为pretix是实际投入使用的票务系统，其订单路径包含配额、订单、支付、日志和webhook等业务逻辑，external checkout API也是面向集成方的真实接口。需要说明的是，本文的数据只代表单机实验环境，不等同于生产集群的绝对性能。

从课程项目的角度看，这个案例的意义不在于提出新的锁算法，而在于把课堂上的锁竞争、尾延迟和CPU饱和放到同一个真实系统里对照观察。相比单独做一个微基准，这种做法的好处是能看到一个瓶颈解决之后，下一个瓶颈从哪里冒出来。

受课程项目周期和一台8 vCPU主机的限制，本文未开展多机、分库或生产集群实验，也未修改pretix源码。这些限制在第7节统一说明。

### 1.2 研究问题与主要工作

本文关注四个问题：

- Gunicorn worker数从1增加到8时，吞吐与p95如何变化？
- 单热点配额锁在订单请求中占多大比例？
- 将流量分散到多个热点后，瓶颈会转移到哪里？
- 保守的PostgreSQL配置调优能否改善该负载？

围绕上述问题，本文主要做了三部分工作：

1. 在控制变量的前提下，测量1/2/4/8个Gunicorn worker、20/50并发下的吞吐、p50/p95/p99和成功率；
2. 结合 `pg_stat_statements`、`pg_locks` 和 `docker stats` 分析4个worker之后吞吐不再增长的原因，并比较单热点与多热点；
3. 评估PostgreSQL参数、CPU绑核、web/task拆分和Celery并发四类优化，最终保留Gunicorn与Celery两个正向改动。

### 1.3 优化层次与报告组织

为避免只关注单一参数，本文将实验按层次组织：

- 请求运行时：Gunicorn worker数；
- 后台任务/CPU预算：Celery并发；
- 数据库配置：`shared_buffers`、`work_mem`、WAL/checkpoint；
- OS/CPU绑核：cpuset、web/task拆分；
- 架构/分区：单热点与多热点。

其中前两层取得了正向收益；后几层要么为负结果，要么只是将瓶颈从一处转移到另一处。后文按“背景—方法—结果—讨论—复现”的顺序展开。

---

## 2. 背景与相关工作

### 2.1 pretix的订单路径

pretix是Django应用，生产部署通常由Nginx、Gunicorn、Celery、PostgreSQL和Redis组成。一次external checkout订单请求的主要路径是：

```text
load generator
  -> Nginx
  -> Gunicorn workers
  -> Django / pretix order API
  -> PostgreSQL (advisory lock, order/position/payment/log writes)
  +-> Redis / Celery (asynchronous background work)
```

图1给出了简化路径。订单创建在一个 `transaction.atomic(durable=True)` 中完成；在检查配额之前，pretix调用 `lock_objects()` 对相关quota获取PostgreSQL advisory lock，锁一直持有到事务结束（[pretix Resource locking](https://docs.pretix.eu/dev/development/implementation/locking.html)）。如果3秒内无法获取锁，会抛出锁超时。

![图1 请求路径与热点配额临界区](figures/fig_architecture.png)

external checkout API会检查配额、座位和优惠券，并以原子方式创建订单（[pretix external checkout](https://docs.pretix.eu/dev/api/guides/custom_checkout.html)）。本文使用的就是这条真实集成路径，没有走测试专用接口。

### 2.2 相关工作与差异

本文主要参考了四类工作。第一类是数据库锁竞争，Kleppmann的书里讲到热点行、事务长度和隔离级别 [8]；本文关注的热点不是普通行锁，而是pretix自己封装的quota advisory lock。第二类是尾延迟，Dean和Barroso的 *The Tail at Scale* [6] 提醒不能只看平均延迟，因此实验同时记录p50/p95/p99和409。第三类是可扩展性模型，USL/Amdahl [7] 说明共享串行部分会限制扩展，本文实验中也观察到“加worker→锁等待→CPU上限”的过程。第四类是数据库配置，PostgreSQL文档中讨论了缓冲区、WAL和连接参数 [5]，但本文在该负载上未测出明显收益。

与课程中的矩阵乘法、Redis案例相比，本文的研究对象是真实票务系统的订单路径。它不如标准benchmark那样干净，但也正因如此，才能观察到应用worker、数据库锁和CPU之间的相互影响。


表1整理了相关方向的对照。不同系统、负载和硬件不能直接比较绝对值，该表主要用于说明本文实验与已有工作的关系。

表1 相关工作与本实验对照

| 方向 | 代表工作/文档 | 关注点 | 本文实验与结果 |
|---|---|---|---|
| 票务配额锁 | pretix Resource locking [1] | 用advisory lock保证配额/座位正确性 | 测到锁等待45.7 ms（4 workers）→190.9 ms（8 workers） |
| OLTP锁竞争 | Kleppmann [8] | 热点行、事务长度、隔离级别 | 热点是quota advisory lock；4→8 workers吞吐不升，锁等待约4.2× |
| 尾延迟 | Dean & Barroso [6] | p95/p99与尾延迟放大 | 同时记录p95/p99，8-worker下单次出现4个HTTP 409 |
| 可扩展性 | USL/Amdahl [7] | 共享串行部分限制扩展 | 观察到“worker→锁→CPU”的两阶段瓶颈 |
| 配置优化 | PostgreSQL文档 [5] | 缓冲区、WAL、连接等参数 | 保守调优无显著收益（27.75 vs 27.7 orders/s） |
| 本实验 | pretix + 真实订单API | 多热点、可复现 | 1→4 workers约12.76→26.78 orders/s；多热点锁降至0.26 ms但CPU达6.8–7.0/8核 |

---

## 3. 系统与实验负载

### 3.1 环境

实验在Windows主机的Docker Desktop环境中完成，容器为Linux环境，具体配置如下：

表2 实验环境配置

| 项 | 配置 |
|---|---|
| 主机 | Windows + Docker Desktop，8 vCPU，12.5 GB RAM |
| pretix | `pretix/standalone:stable`（2026.9.1） |
| 数据库 | PostgreSQL 16-alpine |
| 缓存/队列 | Redis 7-alpine，Celery |
| Web | Nginx + Gunicorn（worker数可配） |
| 订单路径 | `POST /api/v1/organizers/solab/events/{event}/orders/` |
| 支付 | `manual`，零价格item；不接真实支付 |
| 邮件 | `send_mail=false` |

完整的环境、镜像版本、端口和脚本前置条件记录在 `docs/environment.md` 中。这里补充两个实际遇到的问题：一是Windows排除了8000附近的端口，因此pretix映射到18000；二是pretix的订单数据不能直接按外键删除，最终采用带保护的 `TRUNCATE`。这些问题与性能结论无关，但会影响复现，故一并记录。

### 3.2 Fixture与负载

为保证每次实验的起点一致，实验建立了固定的fixture：

- organizer：`solab`；
- 4个event：`hot-event` 到 `hot-event-4`；
- 每个event 1个item、1个 `Hot quota`（容量20,000）；
- 每单1个position，email用唯一值；
- 正确性要求：订单数不能超过quota，售罄返回400，不产生超卖。

实验变量：

- Gunicorn workers：1 / 2 / 4 / 8；
- 并发：20 / 50；
- 热点数：1 / 2 / 4；
- 每次200单；baseline重复5次，hotspot重复3次；
- 每次实验前重置订单和quota，先跑一小段warm-up。

### 3.3 指标与正确性

本文主要考察四个指标：

- 吞吐：成功订单数除以墙钟时间，单位orders/s；
- 延迟：p50 / p95 / p99，单位ms；
- 成功率：HTTP 201的订单数除以总请求数，409单独统计；
- 正确性：运行后检查订单数 ≤ quota，quota耗尽后请求返回400，不产生超卖。

控制变量方面，实验尽量保持同一镜像、同一fixture和同一API，每次只改变一个因素：worker数、数据库配置或热点数。所有订单均使用synthetic email，不发送邮件，也不连接真实支付。每次运行保存原始CSV和meta JSON，便于复核。

---

## 4. 方法

### 4.1 实验流程

实验方法遵循“测量—分析—优化—验证”的流程：

1. 先跑baseline，记录p50/p95/p99、吞吐、成功率和HTTP状态码；
2. 如果吞吐不涨或延迟变差，就到数据库里看SQL和锁：用 `pg_stat_statements` 统计调用次数和执行时间，用 `pg_locks` 看advisory lock的granted/waiting数量，用 `docker stats` 采样pretix和PostgreSQL的CPU；
3. 再回到pretix代码里确认锁的范围，主要看 `_perform_order`、`_check_positions` 和 `lock_objects` 这几个函数；
4. 根据怀疑点做对照实验，最后用重复运行和正确性检查确认结果。

### 4.2 变量与对照

实验最初分三组：

- E1：Gunicorn worker数（1/2/4/8）；
- E2：保守的PostgreSQL配置；
- E3：单热点vs多热点。

E1/E3的结果显示瓶颈逐渐转移到CPU和后台进程，因此后续又补充了CPU绑核和Celery并发两组对照。这样安排的好处是，每一组实验都建立在前一组暴露出的问题上，而不是一开始就把所有参数混在一起。

### 4.3 数据与工具

测量工具为自建的Python标准库脚本 `scripts/order_smoke.py`，支持多event轮询；外层通过 `scripts/run_baseline.ps1` 和 `scripts/run_hotspots.ps1` 运行矩阵，原始CSV和meta JSON保存在 `results/` 下。每次运行结束后，脚本会检查订单数、quota可用量和HTTP状态码，避免只留下“跑得快”但数据错误的记录。

---

## 5. 结果

### 5.1 Gunicorn worker扩展

表3 Worker扩展（5次重复中位数，每次200单）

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

![图2 Worker扩展](figures/fig_worker_scaling.png)

表3表明，1到2个worker的提升最大，约从12.3增至22 orders/s；2到4仍有提升，但已开始变慢；4到8基本不涨，p95也没有明显改善。这一结果与实验初期的预期不同：通常容易认为worker越多吞吐越高，但实测显示，4个worker之后增加的主要是排队和锁等待。

8 workers / 20并发的一次运行里出现了4个HTTP 409，返回的是 `The server was too busy to process your request.`。这和pretix的3秒锁获取超时是对得上的。也就是说，超过拐点之后，继续加worker不只是“没收益”，还会把排队变成失败。

### 5.2 配额锁与SQL时间

#### 5.2.1 4 vs 8 workers

下面这组是单次profiling运行（每次200单、20并发、单热点），不是5次重复的中位数；`pg_stat_statements` 在每次运行前都重置了。

表4 4 vs 8 workers的锁等待与吞吐

| Workers | 吞吐 | p95 (ms) | 锁查询mean (ms) | 锁查询总时间 (ms) |
|---:|---:|---:|---:|---:|
| 4 | 24.5 orders/s | 1,583.9 | **45.72** | 9,143.5 |
| 8 | 23.6 orders/s | 1,986.7 | **190.94** | 38,187.2 |

![图3 4 vs 8 workers的锁等待与吞吐](figures/fig_lock_4v8.png)

worker翻倍之后，平均锁等待差不多是原来的4.2倍，吞吐反而还降了一点。这和5.1的409是同一个现象：多出来的worker并没有在做有用的事，主要在等同一把锁。

#### 5.2.2 每单SQL与DB时间

4 workers / 50并发 / 200单的一次profiling运行里：

- 订单API相关SQL：53.0条/单；
- 数据库执行时间：52.95 ms/单；
- 其中advisory lock：46.30 ms/单，约87%。

![图4 每单DB时间分解](figures/fig_db_breakdown.png)

图4中订单写入、position、payment、log等SQL的单条开销都不高，真正占时间的是等待锁。因此，优化单条SQL的收益有限，重点应放在缩短锁内工作或减少锁竞争上。

### 5.3 PostgreSQL配置对照

测试的是一组较保守的PostgreSQL配置：

- `shared_buffers=1GB`
- `work_mem=8MB`
- `random_page_cost=1.1`
- `wal_compression=on`
- `checkpoint_timeout=15min`
- `max_wal_size=2GB`
- 保持 `fsync=on`、`synchronous_commit=on`

结果（4 workers，200单，20并发）：

表5 默认PostgreSQL与保守调优的对比

| 配置 | 吞吐中位数 | p95范围 |
|---|---:|---:|
| PostgreSQL默认 | 27.75 orders/s | 722–744 ms |
| 调优后 | 27.7 orders/s | 704–800 ms |

![图5 配置A/B](figures/fig_config_ab.png)

未测出收益。第一次数据库重启后的运行较慢（24.5 orders/s，p95 1,584 ms），将其作为warm-up排除。该结果说明，在单热点锁限制下，缓冲区和WAL配置不是主要矛盾；实验也没有通过关闭durability来换取吞吐。这一负结果影响了后续的实验判断：不能把“调参”当成默认答案，仍需先找到真正的串行点。


### 5.4 单热点与多热点对照

表6 单热点vs多热点（3次重复中位数，每次200单，4 workers）

| 热点数 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) |
|---:|---:|---:|---:|---:|
| 1 | 20 | 600/600 | 643.9 | **31.67** |
| 1 | 50 | 600/600 | 1,855.4 | 26.92 |
| 2 | 20 | 600/600 | 728.6 | 28.99 |
| 2 | 50 | 600/600 | 2,227.7 | 25.58 |
| 4 | 20 | 600/600 | 699.6 | 30.02 |
| 4 | 50 | 600/600 | 1,633.3 | **31.00** |

![图6 热点数对吞吐与p95的影响](figures/fig_hotspots.png)

这里1热点/20并发跑出了31.7 orders/s，比5.1的26.8高，主要是reset之后数据库更“热”、表也更小。所以这张表更适合看同一批实验内部的相对关系，不适合直接和5.1的绝对值比。

锁等待的变化很明显。下面两次是单次profiling运行，用来看锁查询本身，不是重复中位数。也正是在这组对照之后，瓶颈判断开始从“锁”转向“CPU”。

表7 单次profiling的锁等待对照

| 配置 | 吞吐 | 锁查询mean |
|---|---:|---:|
| 1热点 / 20并发 | 29.5 orders/s | **41.68 ms** |
| 4热点 / 50并发 | 35.5 orders/s | **0.26 ms** |

![图7 多热点使锁等待降低约160倍](figures/fig_hotspot_lock.png)

但多热点并没有带来线性的吞吐提升。一次4热点/50并发重复只有27.3 orders/s（p95 2,528 ms），3次中位数是31.0 orders/s，和1热点/20并发的31.7差不多。

原因在CPU：

- pretix：约393–403% CPU（约4核）；
- PostgreSQL：约288–298% CPU（约3核）；
- 合计：约6.8–7.0 / 8核。

![图8 多热点后的CPU上限](figures/fig_cpu.png)

4热点 + 8 workers的一次运行反而降到30.6 orders/s、p95 2,581 ms。锁已经不是问题了，但CPU和worker之间的竞争变成了新的上限。

### 5.5 CPU绑核

实验初期曾尝试将进程按核分离，具体为pretix绑CPU 0–3、PostgreSQL绑4–6、Redis绑7，4 workers，200单/次，5次重复：

表8 CPU绑核与不绑核的对比

| 配置 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---|---:|---:|---:|---:|---:|
| unpinned | 20 | 1000/1000 | **616.5** | **32.95** | 32.06–33.74 |
| pinned | 20 | 1000/1000 | 891.2 | 24.61 | 23.23–24.95 |
| unpinned | 50 | 1000/1000 | **1,823.6** | **28.02** | 27.65–28.73 |
| pinned | 50 | 1000/1000 | 2,095.6 | 24.26 | 18.93–24.57 |

绑核后吞吐下降约25%，p95也更差。原因在于：pretix容器中不只有4个Gunicorn worker，还有8个Celery子进程，它们一起被限制在4个核上；PostgreSQL又被限制在3个核，余量很小。未绑核时，Linux调度器可以在8个核之间动态分配。因此，粗粒度cpuset对该负载没有帮助，最终仍采用unpinned。

此外，还尝试过将web与taskworker拆分为两个容器再分别绑核（web 0–3、db 4–6、task 7），一次200单/20并发为37.5 orders/s、p95 541 ms；改为web 0–4、db 5–7后为33.4 orders/s。这两次仅作快速验证，没有做10次重复；37.5与unpinned的波动范围重叠，不能说明存在稳定收益，且部署更复杂，因此未保留。细节见 `docs/day2-split.md`。


### 5.6 Celery并发

Celery默认使用8个子进程，会与Gunicorn和PostgreSQL竞争CPU。本文将Celery并发从8降至2，保持4个Gunicorn worker、unpinned，200单/次，5次重复：

表9 Celery并发8 vs 2

| Celery并发 | 并发 | 成功率 | p95 (ms) | 吞吐 (orders/s) | 范围 |
|---:|---:|---:|---:|---:|---:|
| 8 | 20 | 1000/1000 | 624.3 | 33.30 | 27.97–33.56 |
| **2** | 20 | 1000/1000 | **528.3** | **39.17** | 33.67–39.84 |
| 8 | 50 | 1000/1000 | 1,794.3 | 28.13 | 27.87–28.35 |
| **2** | 50 | 1000/1000 | **1,630.1** | **30.81** | 29.84–34.32 |

20并发下吞吐提升约17.6%，p95降了15.4%；50并发下提升约9.5%，p95降了9.2%，两种配置都是100% 成功。一次Celery=2 / 50并发跑完后，Celery队列长度是0，说明这个负载下后台任务没有明显积压。

不过要说明，这是5次A/B的结果，39.17偏乐观。10次重复后最终配置是31.40 / 29.66 orders/s，见5.7；报告主表用的是10次中位数。

这样就有了第二个正向改动：Gunicorn worker数管请求运行时，Celery并发管后台任务和CPU预算。代价是webhook、通知、PDF这些后台任务可能排队更久，生产上要同时看队列长度和任务延迟。

### 5.7 最终配置验证

最后保留的配置是4 Gunicorn + Celery 2 + unpinned + PostgreSQL默认。

- 一键复现：`reproduce.ps1 -Mode best` 输出 `REPRO_PASS`，200/200成功，DB订单200，剩余quota 19,800；
- 10次重复：20并发31.40 orders/s（95% CI 30.36–33.71）、p95 658.0 ms（615.6–682.9）；50并发29.66 orders/s（29.31–30.10）、p95 1,665.0 ms（1,647.9–1,684.0）；
- 相对B0：20并发13.38→31.40（2.35×），p95 1,506→658 ms（-56.3%）；50并发13.00→29.66（2.28×），p95 3,867→1,665 ms（-56.9%）；
- 售罄验证：先创建230单，把quota设为230，再尝试10单，10/10返回HTTP 400；订单数保持230，quota是 `(0,0)`，没有超卖；
- 最终4-worker + Celery=2的10次重复里409 = 0；
- 100并发容量点：5次重复，33.66 orders/s、p95 2,973.5 ms、1000/1000成功、无409；相比50并发，吞吐只到33.66，p95从1,665升到2,973 ms，说明系统在30–34 orders/s附近已经饱和；
- CPU成本：一次200单/50并发采样是145.3 CPU-seconds / 1k orders（应用86.6、数据库56.3、Redis 2.4）；
- Clean-room：从 `git archive` 的干净副本 + 全新Docker volume运行 `reproduce.ps1 -Mode best`，输出 `REPRO_PASS`，200/200成功，quota 19,800；冷启动p95 1,140 ms、31.7 orders/s，符合没有warm-up的预期；
- 如果业务严格要求p95 ≤ 500 ms，20并发的658 ms还是没有达标，50并发差距更明显。

细节在 `docs/final-validation.md` 和 `docs/p1-results.md`。

### 5.8 实际运行记录

图9是一次最终复现的终端输出节选。为了突出关键信息，这里只保留了订单摘要、`REPRO_PASS`、数据库订单数和quota；命令和数字未作修改。

![图9 实际运行输出（节选）：200/200成功、REPRO_PASS、quota剩余19,800](evidence/terminal-repro-key.png)

图10是pretix后台的配额页。页面上可以直接看到`Total quota 20000`、`Paid orders 200`和`Available quota 19800`，与终端输出中的`db_orders=200`、`quota_left=19800`对得上。


![图10 pretix配额页：总量20,000、已售200、剩余19,800](evidence/pretix-quota-key.png)

图11是同一活动的订单列表节选，可以看到订单号、合成邮箱、下单时间、金额和`Paid`状态。这里只截取了最后几单，完整数据在`results/`的原始CSV中。

![图11 pretix订单列表节选：订单号、合成邮箱、金额和Paid状态](evidence/pretix-orders-key.png)

---

## 6. 讨论

### 6.1 瓶颈演化

回顾整个实验过程，瓶颈并不是一开始就清楚的，而是在几组对照之后才逐渐显现。综合各组实验，瓶颈的演化过程可以概括为：

```text
1 worker: 应用服务器串行
   -> 4 workers: 应用层并行，单热点配额锁成为串行点
   -> 8 workers: 锁等待/超时增加，吞吐不升
   -> 多热点: 锁等待消失，CPU 成为新的饱和点
```

这也解释了实验初期容易出现的误判。只增加worker，在单热点下会把更多请求堆到同一把锁上，甚至触发409；只做分区，锁虽然消失，但CPU和数据库仍然共享，吞吐不会线性增长；只调数据库参数，在锁约束下几乎没有效果。

### 6.2 实践启示

基于上述结果，可归纳出以下实践启示：

- 单热点场景下，先控制并发和排队，别让请求堆到3秒锁超时；同时盯锁等待和409，不能只看平均延迟；
- 按event/quota分区方向是对的，但要同时算CPU容量；worker数不是越多越好，超过CPU能承载的范围就会互相抢；
- 数据库参数不是万能药，在锁或CPU是瓶颈时，调参的收益很有限；也不应该靠关 `fsync`/`synchronous_commit` 来换短期吞吐；
- 绑核之前应首先确认容器内有哪些进程。本次pretix容器中同时运行Gunicorn和Celery，按“app一半、DB一半”进行粗粒度绑核反而更差；
- Celery并发要和Gunicorn、数据库一起考虑。降Celery并发能改善订单路径，但后台任务可能排队，生产上要看队列长度和任务延迟。

### 6.3 与已有工作的关系

本文未提出新的锁算法，主要对pretix的真实订单路径进行了测量：

- 用 `pg_stat_statements` 量出锁等待在数据库时间里的占比；
- 用多热点对照说明“锁消失不等于线性扩展”；
- 给出PostgreSQL配置调优的负结果；
- 把应用worker、数据库锁和CPU放在同一组实验里看。

这算是对通用尾延迟/可扩展性研究的一个具体补充：真实系统里的瓶颈往往是几层耦合在一起的，不是单一资源。

代码层也评估了几个候选：将日志移出订单事务、批量写position、合并锁SQL，以及最初怀疑的“重复发送 `order_placed`”。逐项检查后，实测API路径只发送一次 `order_placed`，不存在重复发送；其他候选要么语义风险较高，要么对单position负载收益很小。因此，本文未修改pretix源码，而将“缩短锁内工作”留作后续工作。评估过程见 `docs/code-patch-evaluation.md`。

---

## 7. 有效性威胁与实验局限

本文实验存在以下局限。回头看，有些地方如果时间允许，本可以做得更扎实：

1. 订单是脚本生成的，不是生产trace；虽然用的是真实pretix API、真实配额和订单路径，但请求分布和真实用户行为还是有差距。
2. 只有一台8 vCPU的机器，没法验证多机、分库或多实例；多热点之后CPU饱和，结论也受这台机器的上限影响。
3. 支付用的是零价格 + `manual`，没有接真实支付网关；订单创建、配额锁和数据库写入还是真实的。
4. 每次只跑200单，重复5次或3次，没有做长时间稳态；冷/热缓存会影响绝对值。
5. 版本是pretix 2026.9.1，不同版本的锁实现可能会变。
6. `pg_stat_statements` 和Docker采样本身有少量开销，绝对值可能偏保守。

---

## 8. 复现

### 8.1 启动

```powershell
docker compose up -d
docker compose ps
```

### 8.2 建立fixture

```powershell
docker compose exec -T pretix pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
```

如需4个热点：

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

表10 报告表/图与数据源对照

| 表/图 | 数据源 |
|---|---|
| 表1 | `docs/pretix-setup.md`、pretix文档；相关工作对照 |
| 表2 | `docs/environment.md` |
| 表3、图2 | `results/baseline-summary-20261117-151112.csv`；逐次运行 `baseline-matrix-20261117-151112.csv` |
| 表4、图3 | `docs/day2-profiling.md`；`results/` 下2026-11-17的profiling运行 |
| 图4 | `docs/pg-stat-statements-top.csv`；`pg_stat_statements` 聚合 |
| 表6、图6 | `results/hotspots-summary-20261118-163810.csv` |
| 表7 | `docs/day2-hotspots.md`；单次profiling运行 |
| 图7 | `docs/day2-hotspots.md`；1/4热点profiling运行 |
| 图8 | `docker stats` 采样，见 `docs/day2-hotspots.md` |
| 图5、表5 | `docs/day2-config-e3.md`；默认/调优各3–4次运行 |
| 表8 | `results/affinity-summary-20261119-125910.csv`；`docs/day2-affinity.md` |
| 表9 | `results/celery8-summary-20261119-131059.csv`、`results/celery2-summary-20261119-130849.csv`；`docs/day2-celery.md` |
| 5.7–5.8验证 | `docs/final-validation.md`、`docs/p1-results.md`、`docs/cost.md`、`docs/clean-room.md`、`results/p1-10reps-stats.json`、`results/p1-100-summary-20261120-234237.csv`、`results/p1-cpu-cost.csv`；售罄 `results/20261119T053920Z-209fa0-smoke.csv`；截图 `report/evidence/terminal-repro-key.png`、`report/evidence/pretix-quota-key.png`、`report/evidence/pretix-orders-key.png` |

报告中的数字均由上述CSV/Markdown记录汇总得到；图表由 `scripts/make_figures.py` 生成。

---

## 9. 结论

通过这次课程项目，可以得出以下结论：

- 1个同步worker是初始瓶颈，4个worker是这台8 vCPU机器上的拐点；
- 单热点配额锁是第二层瓶颈，8个worker只会增加锁等待和409风险；
- 每单大约53条SQL，锁查询占了订单API数据库时间的87%左右；
- 保守的PostgreSQL配置调优没有测出收益；
- 粗粒度CPU绑核反而降低了吞吐；
- Celery并发从8降到2是第二个正向改动：5次A/B中20并发提升17.6%、p95降15.4%；10次重复的最终配置相对B0是2.35×；
- 多热点可以消除锁等待，但CPU会立刻变成新的上限，吞吐不会线性增长。

这次项目最大的收获，不是记住了某个参数，而是形成了“先测量、再判断、最后验证”的习惯。后续工作可以从缩短锁内工作、将非关键逻辑移出订单事务，或在多热点基础上进行更细的CPU容量规划三个方向展开。受时间和机器限制，本文未进行代码patch和多机实验，相关限制已在第7节说明。

---

## 附录A：课程要求对照

- 真实应用负载：pretix真实external checkout API，Docker Compose + PostgreSQL + Redis，不是矩阵乘法或Redis教学案例。
- 完整测量：1/2/4/8 workers × 20/50并发 × 5次重复；最终配置20/50并发 × 10次重复；100并发容量点。
- 完整分析：`pg_stat_statements`、`pg_locks`、容器CPU、每单SQL/DB时间分解。
- 完整优化：请求运行时用Gunicorn 1→4；后台任务/CPU预算用Celery 8→2。
- 完整验证：`REPRO_PASS`、200/200成功、售罄10/10 HTTP 400、零超卖、409=0；git archive + 全新volume的clean-room复现。
- 两个层次：请求运行时（Gunicorn）和后台任务/CPU预算（Celery）。两者都属于软件/运行时栈，但分属请求路径和后台任务两个运行时层次；数据库配置、OS/CPU绑核、web/task拆分作为负结果如实报告。
- 报告 + 代码 + 环境 + 数据：`report/`、`scripts/`、`deploy/docker-compose*.yml`、`config/`、`docs/environment.md`、`results/` 与 `results/data-manifest.json`。
- 复现：`scripts/reproduce.ps1 -Mode best` 一键启动并验证；`-Mode all` 可再跑完整矩阵、图表和manifest；非全自动步骤和前置条件见 `docs/reproduction.md`、`docs/environment.md`。
- 形式化验证：对简化的配额锁模型做有界状态空间穷举，检查“配额不为负、订单数不超过配额、remaining+orders守恒”；有锁时通过，无锁时出现配额守恒被破坏的反例（remaining=2、orders=2、Q=3，orders尚未超过Q，但继续提交会超卖）。见 `formal/README.md`、`formal/result.json`。这是模型级验证，不是对pretix全部源码的证明；10次重复原始数据见 `results/p1-10reps-20261120-233157.csv` 和 `results/p1-10reps-summary-20261120-233157.csv`。
- 限制：单机8 vCPU；未做多机/生产集群；没有找到硬件层正向优化；严格p95 ≤ 500ms的SLO没有完全达标。

---

## 附录B：AI使用说明

本文在实验方案讨论、脚本草稿、图表与排版、文字整理过程中使用了AI辅助工具（DeepSeek Harness，deepseek-flash模型）。具体用途包括：整理实验思路、生成部分脚本和图表代码的初稿、检查报告结构和文字表达。

实验执行、数据采集和结果核对由作者完成；报告中的数字均可追溯到`results/`下的原始CSV、meta JSON以及pretix数据库中的订单和配额记录。AI工具没有直接生成或修改原始实验数据，也没有修改pretix源码。AI生成的内容均经作者检查后使用，作者对报告和代码负责。

AI工具运行在本地的DeepSeek Harness Web GUI中，不需要额外的外部API服务；项目的复现过程不依赖AI环境。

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
9. 华东师范大学系统优化实验室. 《系统优化》课程网站. <https://solelab.tech/sso>



