# Clean-room 复现记录

日期：2026-11-25  
Commit：`091aef2`  
方式：`git archive` 导出到全新临时目录，Docker Compose 使用**全新的 named volumes**（没有复用原实验数据）。

## 命令

```powershell
$commit = git rev-parse --short HEAD
$zip = Join-Path $env:TEMP "so-project2-cleanroom-$commit.zip"
$dest = Join-Path $env:TEMP "so-project2-cleanroom-$commit"
git archive --format=zip --output=$zip HEAD
Expand-Archive -Path $zip -DestinationPath $dest
cd $dest
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best
```

## 结果

```text
=== 1. Docker / pretix ===
pretix ready on http://localhost:18000/control/
=== 2. fixture + reset ===
fixture: organizer=solab event=hot-event item=1 quota=1
reset: RESET_JSON:{"quota_size": 20000, ...}
=== 3. order smoke ===
success(201)=200/200 rate=100.0%
p50=516.5ms p95=1140.0ms p99=1609.0ms
throughput=31.7 orders/s
=== 4. correctness check ===
REPRO_PASS
mode=best orders=200 concurrency=20 success=200
p95=1139.961 ms throughput=31.658 orders/s
db_orders=200 quota_left=19800
```

## 说明

- 这是**全新 DB / 全新 pretix 数据卷**的冷启动 smoke；
- p95 1,140ms 高于 10 次重复的 658ms，符合冷启动/未 warm-up 的预期；
- 200/200 成功、DB 订单 200、quota 19,800，说明一键复现流程与正确性检查成立；
- 原始数据：`results/clean-room-20261125.csv`、`results/clean-room-20261125.meta.json`；
- 测试后已删除临时目录和 clean-room volumes，不影响主实验数据。

## 2026-12-02 最终 clean-room

Commit：`f698476`（含最终 Word/PDF 与运行截图）

```text
REPRO_PASS
mode=best orders=200 concurrency=20 success=200
p95=1292.7 ms throughput=30.4 orders/s
db_orders=200 quota_left=19800
```

- 仍是 `git archive` + 全新 named volumes；
- 200/200 成功，quota 19,800；
- 原始数据：`results/clean-room-20261202.csv`、`results/clean-room-20261202.meta.json`；
- 测试后删除临时目录和 clean-room volumes。




