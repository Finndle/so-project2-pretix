# 代码层 patch 评估（2026-11-19）

## 背景

报告主线已经证明：单热点下单的主要成本是 **quota advisory lock 等待**（每单约 45.7 ms，
占订单 API DB 时间约 87%），而不是单条 SQL 或 Python 计算。因此代码层 patch 只有在能
**缩短锁持有时间**或**减少锁内工作**时才有意义。

## 候选 patch

| 候选 | 位置 | 预期收益 | 风险 | 结论 |
|---|---|---|---|---|
| A. 去掉 API create 的 `order_placed.send` | `pretix/api/views/order.py` | 若真重复，可减少一次信号/媒体/统计 receiver | **实测 API 路径只调用一次**；`_create_order` 是另一条 control/内部路径，不是重复 | 不能做（会移除真实信号） |
| B. 把 API `create` 的 `order.log_action` 移出外层事务 | `pretix/api/views/order.py` | 让 quota lock 提前释放约一条 log 写入的时间 | 订单与审计日志不再原子；日志失败时订单已提交 | 不做 |
| C. `OrderPosition.transform_cart_positions` 批量插入 | `pretix/base/models/orders.py` | 多 position 订单可减少 INSERT 次数 | 我们的 workload 是 1 position，收益为 0；改动面大 | 不做 |
| D. 批量创建 log entry / 批量 webhook 任务 | `pretix/base/models/base.py` | 可减少 3 条 log 的调度开销 | 影响审计、webhook、通知语义；跨模块 | 不做 |
| E. 合并 `lock_objects` 的 `SET LOCAL` 与 advisory lock | `pretix/base/services/locking.py` | 省 1–2 次 round trip | 锁超时作用域可能变化；时序不确定 | 不做 |
| F. 给订单 API 响应查询加索引/预取 | `pretix/api/views/order.py` | 可能降低响应查询的 ~4.5 ms | 索引/ORM 改动需迁移；锁等待仍在 | 低收益 |

## 实测：API 路径只发一次

在 pretix shell 中 monkeypatch `order_placed.send`，用 DRF `APIClient` 通过真实 API 创建
1 个订单：

```text
STATUS 201
SEND_CALLS 1
```

调用栈显示唯一一次发送来自 `pretix/api/views/order.py:745`。`_create_order()` 中的
`order_placed.send` 属于 control/内部创建路径，API serializer 不使用它。因此“重复发送”
这个假设不成立，候选 A 不能做。

## 为什么最终不做

1. **锁等待是排队，不是计算**：缩短锁内 0.2–1 ms 的日志/SQL，相对 45.7 ms 锁等待很小。
2. **语义风险高**：pretix 是真实票务系统，订单、审计日志、webhook、插件信号有时序假设。
3. **收益不可保证**：候选中唯一可能明显的是 D，但会改变审计/通知行为，不适合课程项目。
4. **时间机会成本**：同样的时间用于复现、报告和提交包，收益更确定。

## 如果以后要做

建议单独开分支，按以下顺序：

1. 先写失败测试，固定 `order_placed` 调用次数和日志/信号时序；
2. 只改一个候选；
3. 跑 pretix 相关测试；
4. 4 workers / 20 并发 / 200 单，5 次重复；
5. 只有吞吐提升 ≥10% 或 p95 明显下降才保留；否则回退并记录负结果。

当前决定：**不做 patch，作为 future work**。报告 6.2 / 6.3 已经写了“缩短锁内工作”的方向。




