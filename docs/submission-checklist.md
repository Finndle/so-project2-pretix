# 最终提交清单

## 提交物

- [x] 报告封面填写姓名、学号、日期（葛逸涛 / 51290713114）
- [x] AI使用说明已附：报告附录B、`docs/ai-use.md`
- [ ] 如课程要求，附“独立完成声明”
- [x] 邮件附件 dry run：`dist/email-20261209/`（4个附件，约5.14MB，校验匹配）
- [ ] 邮件正文/附件按 `docs/submission-email.md` 发送
- [x] 四个附件按 `dist/deliverables-20261209/`：report.pdf、report.docx、code.zip、raw-data.zip
- [x] `report/report.pdf` + `report/report.docx`（最终版）
- [x] `report/report-draft.md`（Markdown 源）
- [x] 代码：`scripts/`、`docker-compose*.yml`、`config/`
- [x] 环境说明：`README.md`、`docs/environment.md`、`docs/reproduction.md`
- [x] 原始/中间/结果数据：`results/`（含 `data-manifest.json`）
- [x] 图表：`report/figures/`
- [x] 复现脚本：`scripts/reproduce.ps1`、`run_baseline.ps1`、`run_hotspots.ps1`
- [x] 作业要求对照：`docs/requirements-matrix.md`、`docs/requirements-audit.md`

## 打包

```powershell
# 1) 从 Markdown 生成课程模板 Word
& $PY scripts/render_report_docx.py
# 2) Word/WPS/LibreOffice 导出 report/report.pdf
# 3) 打包
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/package_submission.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/package_deliverables.ps1 -Stamp 20261209
```

输出：

- `dist/so-project2-submission-20261209.zip`
- `dist/deliverables-20261209/`

打包前检查：

- [x] zip 里没有 `.env`、token、`.git`、Docker volume；
- [x] raw CSV 中只有合成邮箱，没有真实用户数据；
- [x] 报告 PDF 能打开，图表/表格未断裂；
- [x] `python scripts/check_package.py`：568 entries，required ok，forbidden none；
- [x] clean-room 下 `scripts/reproduce.ps1 -Mode best` 输出 `REPRO_PASS`（2026-11-25）；
- [x] 2026-12-01 最终 dry run：200/200，quota 19,800。

## 邮件

收件人：

- `tyliu@stu.ecnu.edu.cn`（助教 刘通宇）
- `imguo@dase.ecnu.edu.cn`（教师 郭健美）

主题：

```text
[系统优化课程项目] 葛逸涛-51290713114-Pretix 热门开票场景性能优化
```

正文与附件清单见 `docs/submission-email.md`。

## 时间

- 12/2：最终 clean-room dry run + 最终包；
- 12/6：报告候选复核；
- 12/9：提前提交；
- 12/10：确认回执并归档；
- 提交后打 tag：`v1.0-submit`。

