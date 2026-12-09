# Pretix热门开票场景的性能优化

这是《系统优化》课程项目的代码与实验仓库。

项目选了一个真实的票务系统 pretix，用它的 external checkout 下单接口模拟热门场次开票：固定一批配额，让多个用户同时抢购，观察系统吞吐、尾延迟和配额正确性会怎样变化。实验不是单独写一个压测 demo，而是把 pretix、PostgreSQL 和 Redis 放进 Docker Compose 里，走真实的订单路径。

报告在 [`51290713114 葛逸涛 Pretix热门开票场景的性能优化 研究报告.pdf`](<51290713114 葛逸涛 Pretix热门开票场景的性能优化 研究报告.pdf>)。

## 这个项目做了什么

实验主要围绕三个问题展开：

1. 增加 Gunicorn worker 能不能一直提升吞吐；
2. 单热点配额锁在订单请求中占多大比重；
3. 把流量分散到多个热点之后，瓶颈会转移到哪里。

最终保留的配置是 4 个 Gunicorn worker、Celery 并发 2、unpinned，PostgreSQL 使用默认配置。相对 1 个 worker 的 B0，20 并发下吞吐从 13.38 提升到 31.40 req/s，约 2.35 倍；50 并发下从 13.00 提升到 29.66 req/s，约 2.28 倍。p95 分别从 1,506 ms 降到 658 ms、从 3,867 ms 降到 1,665 ms。

| 并发 | B0 请求吞吐 | final 请求吞吐 | B0 p95 | final p95 | 成功率 |
|---:|---:|---:|---:|---:|---:|
| 20 | 13.38 req/s | 31.40 req/s | 1,506 ms | 658 ms | 100% |
| 50 | 13.00 req/s | 29.66 req/s | 3,867 ms | 1,665 ms | 100% |

主实验的B0/final在20/50并发下各跑10轮、每轮200请求，四组各2,000/2,000成功；单次`-Mode best`验证是200/200。8-worker / 20并发组另有4个409，按请求吞吐统计并在报告里单列成功率。

两项正向优化分别作用在请求路径和后台任务上：Gunicorn从1增加到4，减少单进程串行处理请求的排队；Celery从8降到2，减少后台worker与Gunicorn、PostgreSQL争CPU。前者解决请求侧并发不足，后者解决后台任务抢占CPU。

几个负结果也写在报告里：粗粒度 CPU 绑核反而降低了吞吐，PostgreSQL 参数调优在单热点锁限制下没有测出收益，多热点采样中锁查询耗时大幅下降但 CPU 很快成为新的上限。报告没有把这些结果包装成“优化成功”。

## 目录结构

```text
report/          报告源、图表和运行截图
scripts/         压测、实验、复现脚本
config/          pretix 和 PostgreSQL 配置
deploy/docker-compose*.yml
docs/            环境、复现、实验记录和结果说明
formal/          配额锁的简化模型检查
results/         结果说明；原始数据在 release/raw-data.zip
release/         原始/中间/结果数据压缩包
```

报告中的表和图都来自 `results/` 下的实验记录；原始 CSV 和 meta JSON 打包在 [`release/raw-data.zip`](release/raw-data.zip) 中。

下载 `release/raw-data.zip` 后，直接解压到仓库根目录即可，压缩包内已经包含 `results/`。包里的 `data-manifest.json` 是生成时的仓库快照，除了数据文件也记录了代码和文档条目；核对归档数据时，以 `results/` 下的文件为准即可。

## 环境要求

- Windows + Docker Desktop，Linux containers；
- 约 4 GB 磁盘空间；
- PowerShell 5.1 或更高版本；
- Python 3.10+，只用于压测脚本和图表。

pretix 默认映射到本机 **18000** 端口，控制台地址是 <http://localhost:18000/control/>。本机 8000 端口在 Windows 的 excluded port range 里，所以没有用默认端口。

## 快速开始

确保 Docker Desktop 已经启动，然后直接运行：

```powershell
$env:PRETIX_IMAGE="pretix/standalone:2026.9.1"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best
```

这个命令会自行启动容器、创建 fixture、获取 token、重置 quota，然后跑 200 单、20 并发，最后检查：

```text
REPRO_PASS
  orders=200 success=200
  db_orders=200 quota_left=19800
```

如果只是想确认环境能不能跑通，可以用更小的 smoke：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 `
  -Mode smoke -Orders 20 -Concurrency 5
```

## 复现完整实验

完整实验建议先看 [`docs/reproduction.md`](docs/reproduction.md)。里面写了每一步的前置条件、环境变量和输出文件。

如果机器上 Docker 已经启动，可以用一个命令串起主要流程：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode all
```

`-Mode all` 会依次跑：

- baseline：1/2/4/8 workers，20/50 并发，5 次重复；
- 多热点：1/2/4 个热点，20/50 并发，3 次重复；
- Celery 单因素对照：并发 8 和 2，各 5 次；
- B0 与最终配置的 10 次重复；
- 汇总、图表和 manifest。

完整跑一遍大约需要 50–70 分钟，具体看机器；绘图需要安装 `matplotlib`。结束后会输出 `AUTOMATION_PASS` 和 `REPRO_PASS`。

需要说明的是，`make_figures.py` 里的绘图数值是冻结结果的中位数，用 `-Mode all` 重跑会重新生成同样的图，不会改变报告里的图；原始数据仍以 `results/` 下的 CSV 为准。

如果不想跑整条流水线，也可以直接执行单个脚本。这些单项脚本不会自动 bootstrap，需要先按下面的“手动压测”建好 fixture 并设置 `PRETIX_TOKEN` 等变量：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_baseline.ps1 `
  -Workers "1,2,4,8" -ConcurrencyLevels "20,50" -Orders 200 -Reps 5

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_hotspots.ps1 `
  -Hotspots "1,2,4" -ConcurrencyLevels "20,50" -Orders 200 -Reps 3
```

## 手动压测

如果想直接调用订单接口，可以先建 fixture：

```powershell
docker compose --project-directory . -f deploy/docker-compose.yml exec -T pretix pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"
```

命令会输出一行 `BOOTSTRAP_JSON:`，里面有 token、event、item 和 quota 的 ID。把它们写进环境变量：

```powershell
$env:PRETIX_TOKEN = "<token>"
$env:PRETIX_BASE_URL = "http://localhost:18000"
$env:PRETIX_ORGANIZER = "solab"
$env:PRETIX_EVENT = "hot-event"
$env:PRETIX_ITEM_ID = "<item_id>"
$env:PRETIX_QUOTA_ID = "<quota_id>"
$env:ORDERS = "200"
$env:CONCURRENCY = "20"

python scripts/order_smoke.py
```

每次运行结束，原始 CSV 和 meta JSON 会写到 `results/`。重置实验数据时使用：

```powershell
docker compose --project-directory . -f deploy/docker-compose.yml exec -T `
  -e ALLOW_DESTRUCTIVE_RESET=1 -e QUOTA_SIZE=20000 pretix `
  pretix shell -c "exec(open('/scripts/reset_pretix.py').read())"
```

这个 reset 只用于本地隔离的实验环境，不要对真实 pretix 实例执行。

## 结果与数据

- 报告：[`51290713114 葛逸涛 Pretix热门开票场景的性能优化 研究报告.pdf`](<51290713114 葛逸涛 Pretix热门开票场景的性能优化 研究报告.pdf>)
- 图表：[`report/figures/`](report/figures/)
- 运行截图：[`report/evidence/`](report/evidence/)
- 原始/中间/结果数据：[`release/raw-data.zip`](release/raw-data.zip)
- 数据清单：`results/data-manifest.json`
- 环境说明：[`docs/environment.md`](docs/environment.md)
- 复现指南：[`docs/reproduction.md`](docs/reproduction.md)
- 最终验证：[`docs/final-validation.md`](docs/final-validation.md)
- AI 使用说明：[`docs/ai-use.md`](docs/ai-use.md)
- 形式化检查：[`formal/README.md`](formal/README.md)
- 提交时间线：[`docs/timeline.md`](docs/timeline.md)

报告里的主要数字都可以从 `release/raw-data.zip` 中的原始 CSV 和 manifest 重新汇总。`formal/quota_lock.py` 用一个很小的配额锁模型检查了“有锁”和“无锁”两种情况的交错；结论只针对这个简化模型，不是对 pretix 源码的完整证明。

## 说明

实验只在一台 8 vCPU 的单机环境上完成，没有做多机、分库或生产集群。支付使用零价格 item 和 manual payment，没有接真实支付渠道；邮件使用 pretix 的 `send_mail=false`，不会真的发信。报告§4.4对这些限制有更完整的说明。

项目中的 AI 辅助范围、实验执行方式和数据责任写在 [`docs/ai-use.md`](docs/ai-use.md) 与报告附录 A 中。










