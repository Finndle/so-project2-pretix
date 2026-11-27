# 最终提交清单

## 提交物

- [ ] 报告封面填写姓名、学号、日期
- [ ] 如课程要求，附“独立完成声明”和“AI 使用说明”
- [ ] 邮件正文/附件按 `docs/submission-email.md` 发送
- [ ] `report/report-draft.pdf`（最终版另存为 `report.pdf`）
- [ ] `report/report-draft.md` 或 LaTeX 源文件
- [ ] 代码：`scripts/`、`docker-compose.yml`、`config/`
- [ ] 环境说明：`README.md`、`docs/pretix-setup.md`、`docs/reproduction.md`
- [ ] 原始/中间/结果数据：`results/`（含 `data-manifest.json`）
- [ ] 图表：`report/figures/`
- [ ] 复现脚本：`scripts/reproduce.ps1`、`run_baseline.ps1`、`run_hotspots.ps1`
- [ ] 作业要求对照：`docs/requirements-matrix.md`

## 打包

```powershell
python scripts/render_report.py
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/package_submission.ps1
```

输出：`dist/so-project2-submission-YYYYMMDD.zip`

打包前检查：

- [ ] zip 里没有 `.env`、token、`.git`、Docker volume；
- [ ] raw CSV 中有合成邮箱，但没有真实用户数据；
- [ ] 报告 PDF 能打开、图表/表格不断裂；
- [ ] 干净目录下 `scripts/reproduce.ps1 -Mode smoke` 输出 `REPRO_PASS`。

## 邮件

收件人：

- `tyliu@stu.ecnu.edu.cn`（助教 刘通宇）
- `imguo@dase.ecnu.edu.cn`（教师 郭健美）

主题建议：

```text
[系统优化课程项目] 姓名-学号-Pretix 热门开票场景性能优化
```

正文包含：

- 200 字摘要；
- 关键结果（4 workers、锁等待、CPU 上限）；
- 复现命令（`reproduce.ps1 -Mode smoke`）；
- 附件/网盘链接。

## 时间

- 12/13 提前提交；
- 12/14 确认回执并归档；
- 提交后不再改代码，保留 `v1.0-submit` tag。
