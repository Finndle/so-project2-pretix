# 最终配置验证

日期：2026-11-19

最终配置：

```text
4 Gunicorn workers + Celery 2 + unpinned + PostgreSQL defaults
```

## 1. 一键复现

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best
```

输出：

```text
REPRO_PASS
mode=best orders=200 concurrency=20 success=200
p95=635.567 ms throughput=33.341 orders/s
db_orders=200 quota_left=19800
```

说明：这是一次冷/未 warm-up 的 smoke，吞吐低于 5 次重复的 39.17；它的目的是验证流程与
正确性，不是最终性能数字。

## 2. 5 次重复的最终配置

| 并发 | 成功率 | p95 中位数 | 吞吐中位数 |
|---:|---:|---:|---:|
| 20 | 1000/1000 | **528.3 ms** | **39.17 orders/s** |
| 50 | 1000/1000 | **1,630.1 ms** | **30.81 orders/s** |

数据：`results/celery2-summary-20261119-130849.csv`

## 3. 售罄/超卖验证（最终配置）

- 重置后创建 230 个订单，quota 设为 230；
- 再尝试 10 个订单；
- 结果：**10/10 HTTP 400**（`There is not enough quota available`）；
- 订单数保持 **230**，quota `(0, 0)`；
- 未产生超卖。

数据：`results/20261119T053920Z-209fa0-smoke.csv`

## 4. 409 检查

- 最终 4-worker + Celery=2 的 5 次重复：**409 = 0**；
- 8-worker 单热点实验中曾出现一次 4 个 409，说明超过拐点后有锁超时风险。

## 5. 结论

最终配置通过了“流程 + 正确性 + 零超卖”的验证；性能数字以 5 次重复的中位数为准。
严格业务 SLO 若要求 p95 ≤ 500 ms，20 并发为 528 ms，仍然只是接近，没有完全达标；
50 并发 p95 1,630 ms，仍有明显优化空间。
