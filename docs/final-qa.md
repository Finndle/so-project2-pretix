# 最终 QA 记录

日期：2026-12-03  
状态：报告、数据、复现和提交包已完成最终检查；没有新增实验。

## 报告

- 文件：`report/report.pdf`（19 页，Word 导出）
- Word 源：`report/report.docx`
- 表 1–8 编号连续；
- 图 1–11 编号连续，全部存在；
- 9 条参考文献；
- 正文 5.8 含实际运行截图：
  - 图9 终端输出节选；
  - 图10 pretix 配额页（Total 20,000 / Paid 200 / Available 19,800）；
  - 图11 pretix 订单列表（订单号、合成邮箱、Paid 状态）。

## 数据

- 原始 CSV、meta JSON、汇总结果在 `results/`；
- `results/data-manifest.json` 已生成；
- clean-room 原始数据：`results/clean-room-20261202.csv`、`results/clean-room-20261202.meta.json`；
- 文档引用的 60 个 `results/`、`docs/` 路径全部存在。

## 复现

```text
REPRO_PASS
mode=best orders=200 concurrency=20 success=200
db_orders=200 quota_left=19800
```

- 2026-12-01 最终 dry run：200/200；
- 2026-12-02 clean-room（git archive + 全新 volume）：200/200；
- 一键命令：`scripts/reproduce.ps1 -Mode best`。

## 包

- 主包：`dist/so-project2-submission-20261209.zip`
- 包检查：568 entries，required ok，forbidden none；
- 拆分交付物：`dist/deliverables-20261209/`；
- 校验文件：`dist/SHA256SUMS-20261209.txt`、`dist/deliverables-20261209/SHA256SUMS.txt`。

## 仍待作者确认

1. 是否附“独立完成声明”；
2. 是否附“AI 使用说明”；
3. 12/13 提前邮件提交，12/14 确认回执。

