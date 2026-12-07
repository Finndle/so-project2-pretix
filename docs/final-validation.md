# 最终配置验证

日期：2026-11-19（初版）/ 2026-12-01（最终 dry run）

最终配置：

```text
4 Gunicorn workers + Celery 2 + unpinned + PostgreSQL defaults
```

## 1. 一键复现

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best
```

2026-11-23 clean-state 复跑结果：

```text
REPRO_PASS
mode=best orders=200 concurrency=20 success=200
p95=1292.5 ms throughput=32.0 orders/s
db_orders=200 quota_left=19800
```

> 这是冷/未 warm-up 的 smoke，p95 高于 10 次重复的 658ms；它的目的是验证流程与正确性，
> 不是最终性能数字。

2026-12-01 最终 dry run（与最终 Word 报告同一天构建）：

```text
REPRO_PASS
mode=best orders=200 concurrency=20 success=200
p95=1155.4 ms throughput=31.8 orders/s
db_orders=200 quota_left=19800
```

## 2. 10 次重复的最终配置

| 并发 | 成功率 | p95 中位数（95% CI） | 吞吐中位数（95% CI） |
|---:|---:|---:|---:|
| 20 | 2000/2000 | **658.0 ms**（615.6–682.9） | **31.40 orders/s**（30.36–33.71） |
| 50 | 2000/2000 | **1,665.0 ms**（1,647.9–1,684.0） | **29.66 orders/s**（29.31–30.10） |

数据：`results/p1-10reps-20261120-233157.csv`、`results/p1-10reps-stats.json`

> 5 次 Celery A/B 的 39.17 orders/s 是偏乐观的一次采样；最终报告主表采用 10 次中位数
> 31.40 / 29.66。详见 `docs/p1-results.md`。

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
严格业务 SLO 若要求 p95 ≤ 500 ms，20 并发为 658 ms，仍未达标；
50 并发 p95 1,665 ms，仍有明显优化空间。




