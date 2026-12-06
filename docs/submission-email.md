# 提交邮件模板

## 收件人

- `tyliu@stu.ecnu.edu.cn`（助教 刘通宇）
- `imguo@dase.ecnu.edu.cn`（教师 郭健美）

## 主题

```text
[系统优化课程项目] 葛逸涛-51290713114-Pretix 热门开票场景性能优化
```

## 正文

```text
老师好：

附件是本人的《软件系统优化》课程项目材料。

题目：Pretix热门开票场景的性能优化——从配额锁到CPU上限

项目简介：
以真实开源票务系统 pretix 为对象，通过 external checkout API 构造单热点配额负载，
完成 baseline、锁/SQL profiling、配置 A/B、多热点、CPU 绑核和 Celery 并发实验。
最终配置为 4 Gunicorn workers + Celery 2 + unpinned + PostgreSQL 默认。

关键结果：
- 相对 B0（1 worker），20 并发吞吐 13.38 -> 31.40 orders/s（2.35x），p95 1,506 -> 658 ms；
- 50 并发吞吐 13.00 -> 29.66 orders/s（2.28x），p95 3,867 -> 1,665 ms；
- 每单约 53 条 SQL，单热点锁查询占订单 API DB 时间约 87%；
- 多热点把锁等待降到 0.26 ms，但 CPU 达到约 6.8-7.0/8 核；
- clean-room 复现 REPRO_PASS，200/200 成功，quota 剩余 19,800。

复现：
  docker compose -f docker-compose.yml -f docker-compose.celery2.yml up -d
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reproduce.ps1 -Mode best

附件：
- report.pdf（约 0.96 MB，Word 导出）
- report.docx（约 2.20 MB，可编辑源文件）
- code.zip（约 0.46 MB，源码/脚本/配置/文档）
- raw-data.zip（约 1.77 MB，原始/中间/结果数据 + manifest）
- AI使用说明见报告附录B，也可附 `docs/ai-use.md`
- 完整提交包：`so-project2-submission-20261209.zip`（可选）
- 如文件较大，报告和代码附件 + 数据网盘链接

谢谢！
姓名：葛逸涛
学号：51290713114
日期：2026-12-09
```

## 附件清单

- [ ] `report.pdf`（最终版）
- [ ] `report.docx`（可编辑源文件）
- [ ] `code.zip`（源码、脚本、Docker Compose、config、docs）
- [ ] `raw-data.zip` 或网盘链接（原始 CSV/meta + `results/data-manifest.json`）
- [ ] `docs/ai-use.md` 或报告附录B
- [ ] 可选：GitHub 私有仓库链接

## 发送前检查

- [ ] 报告封面姓名/学号/日期已填；
- [ ] 报告 PDF 可打开，图表/表格不断裂；
- [ ] zip 不含 `.env`、token、`.git`、Docker volume；
- [ ] `reproduce.ps1 -Mode best` 在干净环境输出 `REPRO_PASS`；
- [ ] 附件大小可发送；超限则用网盘链接；
- [ ] 12/9 提前发送，12/10 确认回执。
