# 结果冻结记录

日期：2026-11-30  
状态：**结果冻结完成；封面元数据已填**（不再新增实验；只允许修正文档/包校验）

## 复核结果

- 表 1–8 编号连续；
- 图 1–8 全部存在；
- 9 条参考文献；
- 报告/文档引用的 59 个 `results/`、`docs/` 路径全部存在；
- 原始 CSV 260 个（12.94 MB），meta 217 个（0.11 MB）；
- 最终包：`dist/so-project2-submission-20261128.zip`（构建后）。

## 冻结内容

| 项 | 值 |
|---|---|
| 报告 | `report/report.pdf`（Word 导出，19 页，含运行截图） |
| 报告 SHA-256 | `2B70C29E2BBF086D72EE6317F93B916A4845BA81EA8A653A2ACF972A96341EDA` |
| 主 baseline | 1/2/4/8 workers × 20/50 × 5 reps |
| 主最终配置 | 4 Gunicorn + Celery 2 × 20/50 × 10 reps |
| 100 并发 | 5 reps |
| CPU 成本 | 200 单 / 50 并发采样 |
| clean-room | git archive + 全新 Docker volume，REPRO_PASS |
| 原始 CSV | 260 个，约 12.94 MB |
| meta JSON | 217 个，约 0.11 MB |

## 冻结后的规则

- 不再新增实验配置、不再改代码、不再加硬件层尝试；
- 只允许修正报告文字/图表/引用和复现脚本的 bug；
- 如果发现数据不一致，回到已有配置重跑对应单元格，并在 `docs/experiment-log.md` 记录原因；
- 任何新数据必须更新 manifest、报告和提交包。

## 关键结论（冻结版）

1. Gunicorn 1→4 是第一个正向层；
2. Celery 8→2 是第二个正向层；
3. 10 次重复的最终配置相对 B0：20 并发 2.35×、p95 -56.3%；50 并发 2.28×、p95 -56.9%；
4. 单热点 quota 锁仍是主要上限；多热点后 CPU 成为新上限；
5. 粗粒度 cpuset、web/task 拆分均为负结果；
6. 100 并发吞吐约 33.66 orders/s、p95 2,973ms，系统在 30–34 orders/s 附近饱和。

## 交付对应

- 报告：`report/report-draft.pdf`
- 提交包：`dist/so-project2-submission-YYYYMMDD.zip`
- 数据 manifest：`results/data-manifest.json`
- 复现：`scripts/reproduce.ps1 -Mode best`
- 要求审计：`docs/requirements-audit.md`
