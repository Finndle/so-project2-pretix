# Pretix热门开票场景的性能优化

## 一次从配额锁到CPU上限的排查

> 课程项目报告 · 2026-12-04  

> 作者：葛逸涛 · 学号：51290713114  

> 课程：系统优化 · 2026秋  

> 代码与实验数据：`E:\first_year_master\system_optimize\SO-project2`

---

## 摘要

本文以开源票务系统pretix为对象，用真实external checkout接口复现热门场次中多用户争抢同一配额的下单过程，测量请求吞吐、p95/p99、成功率和配额正确性。实验保留Gunicorn 1→4和Celery 8→2两项软件层优化：20并发下请求吞吐从13.38提升到31.40 req/s，约2.35倍，p95从1,506 ms降到658 ms；50并发下从13.00提升到29.66 req/s，约2.28倍。最终配置在20和50并发下各完成2,000次成功请求；独立的正确性验证核对了订单数与剩余配额，售罄后10次请求均返回HTTP 400。

---

## 1. 引言

### 1.1 研究背景

热门场次开票时，大量用户会在短时间内抢购少数配额，系统既需要保证不超卖，又需要控制下单延迟。直观的优化方式是增加Gunicorn worker数，但在共享库存和共享数据库的系统中，这一手段往往在某个点之后失效。实验首先沿着这一思路扩展worker，直到4个worker之后吞吐不再增长，才转向数据库锁和CPU。

本文选择pretix而非自建的CRUD示例，是因为pretix是实际投入使用的票务系统，其订单路径包含配额、订单、支付、日志和webhook等业务逻辑，external checkout API也是面向集成方的真实接口。需要说明的是，本文的数据只代表单机实验环境，不等同于生产集群的绝对性能。

从课程项目的角度看，这个案例的意义不在于提出新的锁算法，而在于把课堂上的锁竞争、尾延迟和CPU饱和放到同一个真实系统里对照观察。相比单独做一个微基准，这种做法的好处是能看到一个瓶颈解决之后，下一个瓶颈从哪里冒出来。

受课程项目周期和一台8 vCPU主机的限制，本文未开展多机、分库或生产集群实验，也未修改pretix源码。这些限制在第4.4节统一说明。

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

其中前两层取得了正向收益；后几层要么为负结果，要么只是将瓶颈从一处转移到另一处。后文按“系统与负载—结果—讨论—结论—复现”的顺序展开。

---

## 2. 系统、负载与方法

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

图1给出了简化路径。订单创建在一个 `transaction.atomic(durable=True)` 中完成；在检查配额之前，pretix调用 `lock_objects()` 对相关quota获取PostgreSQL advisory lock，锁一直持有到事务结束（[pretix Resource locking](https://docs.pretix.eu/dev/development/implementation/locking.html)）[1]。如果3秒内无法获取锁，会抛出锁超时。

![图1 请求路径与热点配额临界区](figures/fig_architecture.png)

external checkout API会检查配额、座位和优惠券，并以原子方式创建订单（[pretix external checkout](https://docs.pretix.eu/dev/api/guides/custom_checkout.html)）[2]。本文使用的就是这条真实集成路径，没有走测试专用接口。

### 2.2 环境

实验在Windows主机的Docker Desktop环境中完成，容器为Linux环境，具体配置如下：

表1 实验环境配置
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

### 2.3 Fixture与负载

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
- 每次200单；baseline重复5次，hotspot重复3次。

不同实验组的起点并不完全相同：

- E1 worker基线：矩阵开始前重置一次quota；每个worker配置重启pretix并预热一次，随后连续跑该配置的各轮，轮与轮之间不重置；
- E3多热点：服务在矩阵开始前启动一次；循环内只切换`PRETIX_TARGETS`并逐个热点预热，不重启pretix；
- P1十次重复：B0和final两个配置切换时各重置一次quota并预热，然后每个并发连续跑10轮，轮与轮之间不重置；
- `reproduce.ps1 -Mode best`：每次单独运行都重新bootstrap/reset，只做一次200请求的正确性验证。

### 2.4 指标与正确性

本文主要考察以下指标：

- 请求吞吐：完成请求数（含成功和失败）除以墙钟时间，单位req/s；
- 成功订单吞吐：HTTP 201的订单数除以墙钟时间，单位orders/s；
- 延迟：p50 / p95 / p99，单位ms，分位数基于全部请求；
- 成功率：HTTP 201的订单数除以总请求数，409单独统计；
- 正确性：运行后检查订单数 ≤ quota，quota耗尽后请求返回400，不产生超卖。

报告表格和图使用请求吞吐，单位req/s。主实验的B0/final在20/50并发下各跑10轮、每轮200请求，四组各2,000/2,000成功；单次`-Mode best`验证是200/200。只有8-worker / 20并发组出现4个409，表中吞吐为请求吞吐，成功率单列。因此第3节的2.35×/2.28×不受口径影响。

控制变量方面，实验尽量保持同一镜像、同一fixture和同一API，每次只改变一个因素：worker数、数据库配置或热点数。所有订单均使用synthetic email，不发送邮件，也不连接真实支付。每次运行保存原始CSV和meta JSON，便于复核。

---

### 2.5 实验流程

实验方法遵循“测量—分析—优化—验证”的流程：

1. 先跑baseline，记录p50/p95/p99、吞吐、成功率和HTTP状态码；
2. 如果吞吐不涨或延迟变差，就到数据库里看SQL和锁：用 `pg_stat_statements` 统计调用次数和执行时间，用 `pg_locks` 看advisory lock的granted/waiting数量，用 `docker stats` 采样pretix和PostgreSQL的CPU；
3. 再回到pretix代码里确认锁的范围，主要看 `_perform_order`、`_check_positions` 和 `lock_objects` 这几个函数；
4. 根据怀疑点做对照实验，最后用重复运行和正确性检查确认结果。

### 2.6 变量与对照

实验最初分三组：

- E1：Gunicorn worker数（1/2/4/8）；
- E2：保守的PostgreSQL配置；
- E3：单热点vs多热点。

E1/E3的结果显示瓶颈逐渐转移到CPU和后台进程，因此后续又补充了CPU绑核和Celery并发两组对照。这样安排的好处是，每一组实验都建立在前一组暴露出的问题上，而不是一开始就把所有参数混在一起。

### 2.7 数据与工具

测量工具为自建的Python标准库脚本 `scripts/order_smoke.py`，支持多event轮询；外层通过 `scripts/run_baseline.ps1` 和 `scripts/run_hotspots.ps1` 运行矩阵，原始CSV和meta JSON保存在 `results/` 下。压测脚本记录每个请求的HTTP状态和延迟；数据库订单数和剩余quota由 `scripts/reproduce.ps1 -Mode best` 等正确性检查另行核对，避免把“跑得快”但账目不对的记录当成有效结果。

---

## 3. 结果

### 3.1 Gunicorn worker扩展

表2 Worker扩展（5次重复中位数，每次200单）
| Workers | 并发 | 成功率 | p95 (ms) | 请求吞吐 (req/s) | 请求吞吐范围 |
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

表2表明，1到2个worker的提升最大，约从12.3增至22 req/s；2到4仍有提升，但已开始变慢；4到8基本不涨，p95也没有明显改善。这一结果与实验初期的预期不同：通常容易认为worker越多吞吐越高，但实测显示，4个worker之后增加的主要是排队和锁等待。

8 workers / 20并发的一次运行里出现了4个HTTP 409，返回的是 `The server was too busy to process your request.`。这和pretix的3秒锁获取超时是对得上的。也就是说，超过拐点之后，继续加worker不只是“没收益”，还会把排队变成失败。

### 3.2 配额锁与SQL时间

#### 3.2.1 4 vs 8 workers

下面这组是单次profiling运行（每次200单、20并发、单热点），不是5次重复的中位数；`pg_stat_statements` 在每次运行前都重置了。

表3 4 vs 8 workers的锁等待与吞吐
| Workers | 请求吞吐 | p95 (ms) | 锁查询mean (ms) | 锁查询总时间 (ms) |
|---:|---:|---:|---:|---:|
| 4 | 24.5 req/s | 1,583.9 | **45.72** | 9,143.5 |
| 8 | 23.6 req/s | 1,986.7 | **190.94** | 38,187.2 |

![图3 4 vs 8 workers的锁等待与吞吐](figures/fig_lock_4v8.png)

worker翻倍之后，平均锁等待差不多是原来的4.2倍，吞吐反而还降了一点。这和3.1的409是同一个现象：多出来的worker并没有在做有用的事，主要在等同一把锁。

#### 3.2.2 每单SQL与DB时间

4 workers / 50并发 / 200单的一次profiling运行里：

- 订单API相关SQL：53.0条/单；
- 数据库执行时间：52.95 ms/单；
- 其中advisory lock：46.30 ms/单，约87%。

![图4 每单DB时间分解](figures/fig_db_breakdown.png)

图4中订单写入、position、payment、log等SQL的单条开销都不高，真正占时间的是等待锁。因此，优化单条SQL的收益有限，重点应放在缩短锁内工作或减少锁竞争上。

### 3.3 PostgreSQL配置对照

测试的是一组较保守的PostgreSQL配置：

- `shared_buffers=1GB`
- `work_mem=8MB`
- `random_page_cost=1.1`
- `wal_compression=on`
- `checkpoint_timeout=15min`
- `max_wal_size=2GB`
- 保持 `fsync=on`、`synchronous_commit=on`

结果（4 workers，200单，20并发）：

表4 默认PostgreSQL与保守调优的对比
| 配置 | 请求吞吐中位数 | p95范围 |
|---|---:|---:|
| PostgreSQL默认 | 27.75 req/s | 722–744 ms |
| 调优后 | 27.7 req/s | 704–800 ms |

![图5 配置A/B](figures/fig_config_ab.png)

未测出收益。第一次数据库重启后的运行较慢（24.5 req/s，p95 1,584 ms），将其作为warm-up排除。该结果说明，在单热点锁限制下，缓冲区和WAL配置不是主要矛盾；实验也没有通过关闭durability来换取吞吐。这一负结果影响了后续的实验判断：不能把“调参”当成默认答案，仍需先找到真正的串行点。

### 3.4 单热点与多热点对照

表5 单热点vs多热点（3次重复中位数，每次200单，4 workers）
| 热点数 | 并发 | 成功率 | p95 (ms) | 请求吞吐 (req/s) |
|---:|---:|---:|---:|---:|
| 1 | 20 | 600/600 | 643.9 | **31.67** |
| 1 | 50 | 600/600 | 1,855.4 | 26.92 |
| 2 | 20 | 600/600 | 728.6 | 28.99 |
| 2 | 50 | 600/600 | 2,227.7 | 25.58 |
| 4 | 20 | 600/600 | 699.6 | 30.02 |
| 4 | 50 | 600/600 | 1,633.3 | **31.00** |

![图6 热点数对吞吐与p95的影响](figures/fig_hotspots.png)

这里1热点/20并发跑出了31.7 req/s，比3.1的26.8高，主要是reset之后数据库更“热”、表也更小。所以这张表更适合看同一批实验内部的相对关系，不适合直接和3.1的绝对值比。

锁查询耗时的变化很明显。下面两次是单次profiling运行，用来看锁查询本身，不是重复中位数；两次并发分别是20和50，只用于看量级，不做同并发的严格对比。也正是在这组对照之后，瓶颈判断开始从“锁”转向“CPU”。

表6 单次profiling的锁查询耗时对照
| 配置 | 请求吞吐 | 锁查询平均耗时 (ms) |
|---|---:|---:|
| 1热点 / 20并发 | 29.5 req/s | **41.68 ms** |
| 4热点 / 50并发 | 35.5 req/s | **0.26 ms** |

![图7 多热点采样中的锁查询耗时对比](figures/fig_hotspot_lock.png)

但多热点并没有带来线性的吞吐提升。一次4热点/50并发重复只有27.3 req/s（p95 2,528 ms），3次中位数是31.0 req/s，和1热点/20并发的31.7差不多。

原因在CPU：

- pretix：约393–403% CPU（约4核）；
- PostgreSQL：约288–298% CPU（约3核）；
- 合计：约6.8–7.0 / 8核。

![图8 多热点后的CPU上限](figures/fig_cpu.png)

4热点 + 8 workers的一次运行反而降到30.6 req/s、p95 2,581 ms。锁查询耗时已经很低，但CPU和worker之间的竞争变成了新的上限。

### 3.5 CPU绑核

实验初期曾尝试将进程按核分离，具体为pretix绑CPU 0–3、PostgreSQL绑4–6、Redis绑7，4 workers，200单/次，5次重复：

表7 CPU绑核与不绑核的对比
| 配置 | 并发 | 成功率 | p95 (ms) | 请求吞吐 (req/s) | 范围 |
|---|---:|---:|---:|---:|---:|
| unpinned | 20 | 1000/1000 | **616.5** | **32.95** | 32.06–33.74 |
| pinned | 20 | 1000/1000 | 891.2 | 24.61 | 23.23–24.95 |
| unpinned | 50 | 1000/1000 | **1,823.6** | **28.02** | 27.65–28.73 |
| pinned | 50 | 1000/1000 | 2,095.6 | 24.26 | 18.93–24.57 |

绑核后吞吐下降约25%，p95也更差。原因在于：pretix容器中不只有4个Gunicorn worker，还有8个Celery子进程，它们一起被限制在4个核上；PostgreSQL又被限制在3个核，余量很小。未绑核时，Linux调度器可以在8个核之间动态分配。因此，粗粒度cpuset对该负载没有帮助，最终仍采用unpinned。

此外，还尝试过将web与taskworker拆分为两个容器再分别绑核（web 0–3、db 4–6、task 7），一次200单/20并发为37.5 req/s、p95 541 ms；改为web 0–4、db 5–7后为33.4 req/s。这两次仅作快速验证，没有做10次重复；37.5与unpinned的波动范围重叠，不能说明存在稳定收益，且部署更复杂，因此未保留。细节见 `docs/day2-split.md`。

### 3.6 Celery并发

Celery默认使用8个子进程，会与Gunicorn和PostgreSQL竞争CPU。本文将Celery并发从8降至2，保持4个Gunicorn worker、unpinned，200单/次，5次重复：

表8 Celery并发8 vs 2
| Celery并发 | 并发 | 成功率 | p95 (ms) | 请求吞吐 (req/s) | 范围 |
|---:|---:|---:|---:|---:|---:|
| 8 | 20 | 1000/1000 | 624.3 | 33.30 | 27.97–33.56 |
| **2** | 20 | 1000/1000 | **528.3** | **39.17** | 33.67–39.84 |
| 8 | 50 | 1000/1000 | 1,794.3 | 28.13 | 27.87–28.35 |
| **2** | 50 | 1000/1000 | **1,630.1** | **30.81** | 29.84–34.32 |

20并发下吞吐提升约17.6%，p95降了15.4%；50并发下提升约9.5%，p95降了9.2%，两种配置都是100% 成功。一次Celery=2 / 50并发跑完后，Celery队列长度是0，说明这个负载下后台任务没有明显积压。

不过要说明，这是5次A/B的结果，39.17偏乐观。10次重复后最终配置是31.40 / 29.66 req/s，见3.7；报告主表用的是10次中位数。

这样就有了第二个正向改动：Gunicorn worker数管请求运行时，Celery并发管后台任务和CPU预算。代价是webhook、通知、PDF这些后台任务可能排队更久，生产上要同时看队列长度和任务延迟。

### 3.7 最终配置验证

最后保留的配置是4 Gunicorn + Celery 2 + unpinned + PostgreSQL默认。

表9 基线与最终配置的10次重复对照
| 并发 | 配置 | 成功 | 吞吐 (req/s) | 吞吐CI | p95 (ms) | p95CI | p99 (ms) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 20 | B0 | 100% | 13.38 | 13.27–13.50 | 1,506 | 1,490–1,671 | 1,511 |
| 20 | final | 100% | 31.40 | 30.36–33.71 | 658 | 616–683 | 672 |
| 50 | B0 | 100% | 13.00 | 12.17–13.15 | 3,867 | 3,804–5,133 | 3,946 |
| 50 | final | 100% | 29.66 | 29.31–30.10 | 1,665 | 1,648–1,684 | 1,669 |

表中B0为1个worker，final为4个worker + Celery 2；每个配置每轮200请求，10轮共2,000/2,000成功。CI为由10轮结果做bootstrap得到的95%置信区间，p99为10轮中位数。

- 一键复现：`reproduce.ps1 -Mode best` 输出 `REPRO_PASS`，200/200成功，DB订单200，剩余quota 19,800；
- 相对B0：20并发13.38→31.40（2.35×），p95 1,506→658 ms（-56.3%）；50并发13.00→29.66（2.28×），p95 3,867→1,665 ms（-56.9%）；
- 售罄验证：先创建230单，把quota设为230，再尝试10单，10/10返回HTTP 400；订单数保持230，quota是 `(0,0)`，没有超卖；
- 最终4-worker + Celery=2的10次重复里409 = 0；
- 100并发容量点：5次重复，33.66 req/s、p95 2,973.5 ms、1000/1000成功、无409；相比50并发，吞吐只到33.66，p95从1,665升到2,973 ms，说明系统在30–34 req/s附近已经饱和；
- CPU成本：一次200单/50并发采样是145.3 CPU-seconds / 1k orders（应用86.6、数据库56.3、Redis 2.4）；
- Clean-room：从 `git archive` 的干净副本 + 全新Docker volume运行 `reproduce.ps1 -Mode best`，输出 `REPRO_PASS`，200/200成功，quota 19,800；冷启动p95 1,140 ms、31.7 req/s，符合没有warm-up的预期；
- 如果以一个示例业务目标p95 ≤ 500 ms衡量，20并发的658 ms没有达到，50并发差距更明显；这个500 ms只是示例目标，不是课程硬性要求。

细节在 `docs/final-validation.md` 和 `docs/p1-results.md`。

### 3.8 实际运行记录

图9是一次最终复现的终端输出节选。为了突出关键信息，这里只保留了订单摘要、`REPRO_PASS`、数据库订单数和quota；命令和数字未作修改。

![图9 实际运行输出（节选）：200/200成功、REPRO_PASS、quota剩余19,800](evidence/terminal-repro-key.png)

图10是pretix后台的配额页。页面上可以直接看到`Total quota 20000`、`Paid orders 200`和`Available quota 19800`，与终端输出中的`db_orders=200`、`quota_left=19800`对得上。

![图10 pretix配额页：总量20,000、已售200、剩余19,800](evidence/pretix-quota-key.png)

图11是同一活动的订单列表节选，可以看到订单号、合成邮箱、下单时间、金额和`Paid`状态。这里只截取了最后几单，完整数据在`results/`的原始CSV中。

![图11 pretix订单列表节选：订单号、合成邮箱、金额和Paid状态](evidence/pretix-orders-key.png)

---

## 4. 讨论与局限

### 4.1 瓶颈演化

回顾整个实验过程，瓶颈并不是一开始就清楚的，而是在几组对照之后才逐渐显现。综合各组实验，瓶颈的演化过程可以概括为：

```text
1 worker: 应用服务器串行
   -> 4 workers: 应用层并行，单热点配额锁成为串行点
   -> 8 workers: 锁等待/超时增加，吞吐不升
   -> 多热点: 锁查询耗时大幅下降，CPU 成为新的饱和点
```

这也解释了实验初期容易出现的误判。只增加worker，在单热点下会把更多请求堆到同一把锁上，甚至触发409；只做分区，锁查询耗时虽然下降，但CPU和数据库仍然共享，吞吐不会随热点数线性增长；只调数据库参数，在锁约束下几乎没有效果。

### 4.2 实践启示

基于上述结果，可归纳出以下实践启示：

- 单热点场景下，先控制并发和排队，别让请求堆到3秒锁超时；同时盯锁等待和409，不能只看平均延迟；
- 按event/quota分区方向是对的，但要同时算CPU容量；worker数不是越多越好，超过CPU能承载的范围就会互相抢；
- 数据库参数不是万能药，在锁或CPU是瓶颈时，调参的收益很有限；也不应该靠关 `fsync`/`synchronous_commit` 来换短期吞吐；
- 绑核之前应首先确认容器内有哪些进程。本次pretix容器中同时运行Gunicorn和Celery，按“app一半、DB一半”进行粗粒度绑核反而更差；
- Celery并发要和Gunicorn、数据库一起考虑。降Celery并发能改善订单路径，但后台任务可能排队，生产上要看队列长度和任务延迟。

### 4.3 与已有工作的关系

本文的结果可以和三类已有工作对照。第一类是pretix自己的锁文档：pretix说明订单在检查配额前要对相关quota获取advisory lock [1]，本文测到的每单53条SQL、锁查询占订单API数据库时间87%与这一机制一致；4→8个worker时锁查询平均耗时从45.72 ms升到190.94 ms，说明worker增加后主要是在等锁，而不是在做有效工作。

第二类是尾延迟研究。Dean和Barroso指出，共享资源上的排队会把尾部延迟放大，只看平均延迟会低估问题 [3]。本文同时记录p95/p99，8-worker / 20并发出现4个409，最终配置的p95仍在658–1,665 ms之间，这与“先控制排队、再看吞吐”的判断一致。

第三类是OLTP锁竞争和容量规划。Kleppmann讨论过热行、事务长度和隔离级别对并发的影响 [4]；PostgreSQL文档也说明advisory lock是应用显式管理的锁 [5]。本文的贡献不是提出新锁算法，而是把应用worker、数据库锁和CPU放在同一组实验里，测出“worker→锁→CPU”的逐层瓶颈；多热点后锁查询耗时显著降低，但CPU占用接近饱和，锁查询耗时下降后，吞吐仍未随热点数线性增长。

代码层也评估了几个候选：将日志移出订单事务、批量写position、合并锁SQL，以及最初怀疑的“重复发送 `order_placed`”。逐项检查后，实测API路径只发送一次 `order_placed`，不存在重复发送；其他候选要么语义风险较高，要么对单position负载收益很小。因此，本文未修改pretix源码，而将“缩短锁内工作”留作后续工作。评估过程见 `docs/code-patch-evaluation.md`。

---

### 4.4 有效性威胁与实验局限

本文实验存在以下局限。回头看，有些地方如果时间允许，本可以做得更扎实：

1. 订单是脚本生成的，不是生产trace；虽然用的是真实pretix API、真实配额和订单路径，但请求分布和真实用户行为还是有差距。
2. 只有一台8 vCPU的机器，没法验证多机、分库或多实例；多热点之后CPU饱和，结论也受这台机器的上限影响。
3. 支付用的是零价格 + `manual`，没有接真实支付网关；订单创建、配额锁和数据库写入还是真实的。
4. 每次只跑200单，重复5次或3次，没有做长时间稳态；冷/热缓存会影响绝对值。
5. 版本是pretix 2026.9.1，不同版本的锁实现可能会变。
6. `pg_stat_statements` 和Docker采样本身有少量开销，绝对值可能偏保守。

---

## 5. 结论

通过这次课程项目，可以得出以下结论：

- 1个同步worker是初始瓶颈，4个worker是这台8 vCPU机器上的拐点；
- 单热点配额锁是第二层瓶颈，8个worker只会增加锁等待和409风险；
- 每单大约53条SQL，锁查询占了订单API数据库时间的87%左右；
- 保守的PostgreSQL配置调优没有测出收益；
- 粗粒度CPU绑核反而降低了吞吐；
- Celery并发从8降到2是第二个正向改动：5次A/B中20并发提升17.6%、p95降15.4%；10次重复的最终配置相对B0是2.35×；
- 多热点采样中锁查询耗时显著降低，同时观察到较高的CPU占用；锁查询耗时下降后，吞吐仍未随热点数线性增长。

这次项目最大的收获，不是记住了某个参数，而是形成了“先测量、再判断、最后验证”的习惯。后续工作可以从缩短锁内工作、将非关键逻辑移出订单事务，或在多热点基础上进行更细的CPU容量规划三个方向展开。受时间和机器限制，本文未进行代码patch和多机实验，相关限制已在第4.4节说明。

## 6. 复现

Compose 文件放在 `deploy/`，完整命令（包含 `--project-directory . -f deploy/docker-compose.yml`）见 `docs/reproduction.md`。

### 6.1 一键验证

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best
```

该命令会自行启动容器、创建 fixture、重置 quota，然后跑 200 单 / 20 并发，并检查 `REPRO_PASS`、DB 订单数 200、剩余 quota 19,800。

### 6.2 完整实验

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode all
```

`-Mode all` 覆盖 baseline、多热点、Celery A/B、B0/final 十次重复、汇总、图表和 manifest；单项脚本、环境变量和前置条件见 `docs/reproduction.md`。

### 6.3 数据与图表来源

表10 报告表/图与数据源对照
| 表/图 | 数据源 |
|---|---|
| 表1 | `docs/environment.md` |
| 表2、图2 | `results/baseline-summary-20261117-151112.csv`；逐次运行 `baseline-matrix-20261117-151112.csv` |
| 表3、图3 | `docs/day2-profiling.md`；`results/` 下2026-11-17的profiling运行 |
| 图4 | `docs/pg-stat-statements-top.csv`；`pg_stat_statements` 聚合 |
| 表5、图6 | `results/hotspots-summary-20261118-163810.csv` |
| 表6 | `docs/day2-hotspots.md`；单次profiling运行 |
| 图7 | `docs/day2-hotspots.md`；1/4热点profiling运行 |
| 图8 | `docker stats` 采样，见 `docs/day2-hotspots.md` |
| 图5、表4 | `docs/day2-config-e3.md`；默认/调优各3–4次运行 |
| 表7 | `results/affinity-summary-20261119-125910.csv`；`docs/day2-affinity.md` |
| 表8 | `results/celery8-summary-20261119-131059.csv`、`results/celery2-summary-20261119-130849.csv`；`docs/day2-celery.md` |
| 表9 | `results/p1-10reps-20261120-233157.csv`、`results/p1-10reps-stats.json` |
| 3.7–3.8验证 | `docs/final-validation.md`、`docs/p1-results.md`、`docs/cost.md`、`docs/clean-room.md`、`results/p1-10reps-stats.json`、`results/p1-100-summary-20261120-234237.csv`、`results/p1-cpu-cost.csv`；售罄 `results/20261119T053920Z-209fa0-smoke.csv`；截图 `report/evidence/terminal-repro-key.png`、`report/evidence/pretix-quota-key.png`、`report/evidence/pretix-orders-key.png` |

报告中的数字均由上述CSV/Markdown记录汇总得到；图表由 `scripts/make_figures.py` 生成。

---

## 参考文献

[1] pretix. Resource locking[EB/OL]. [2026-12-08]. https://docs.pretix.eu/dev/development/implementation/locking.html.
[2] pretix. Creating an external checkout process[EB/OL]. [2026-12-08]. https://docs.pretix.eu/dev/api/guides/custom_checkout.html.
[3] DEAN J, BARROSO L A. The tail at scale[J]. Communications of the ACM, 2013, 56(2): 74-80.
[4] KLEPPMANN M. Designing data-intensive applications[M]. Sebastopol: O'Reilly Media, 2017.
[5] PostgreSQL Global Development Group. Explicit locking: advisory locks[EB/OL]. [2026-12-08]. https://www.postgresql.org/docs/current/explicit-locking.html.

---

## 附录A：AI使用说明

本文在实验方案讨论、脚本草稿、图表与排版、文字整理过程中使用了AI辅助工具（DeepSeek Harness，deepseek-flash模型）。具体用途包括：整理实验思路、生成部分脚本和图表代码的初稿、检查报告结构和文字表达。

实验执行、数据采集和结果核对由作者完成；报告中的数字均可追溯到`results/`下的原始CSV、meta JSON以及pretix数据库中的订单和配额记录。AI工具没有直接生成或修改原始实验数据，也没有修改pretix源码。AI生成的内容均经作者检查后使用，作者对报告和代码负责。

---




