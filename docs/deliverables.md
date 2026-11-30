# 最终交付物清单

目录：`dist/deliverables-20261130/`

| 文件 | 内容 | 大小 |
|---|---|---:|
| `report.pdf` | 报告提交候选（Word 导出，16 页，含要求对照附录） | 0.79 MB |
| `report.docx` | 可编辑 Word 源文件 | 2.07 MB |
| `code.zip` | 源码/脚本/配置/文档/报告 Markdown 与图 | 0.45 MB |
| `raw-data.zip` | 原始 CSV、meta JSON、汇总结果、`data-manifest.json` | 1.74 MB |
| `SHA256SUMS.txt` | 四个文件的 SHA-256 | 0.3 KB |

## 用途

- 邮件可附四个文件；总共约 **5.1 MB**，通常可直接发送；
- 如果附件大小受限，优先附 `report.pdf` + `code.zip`，`raw-data.zip` 用网盘链接；
- `code.zip` 不含原始数据，避免和 `raw-data.zip` 重复；
- `raw-data.zip` 保留所有 raw/intermediate/result 数据，便于复核。

## 重建

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/package_deliverables.ps1 -Stamp 20261130
```

## 注意

- 不要把 `.env`、token、`.git`、Docker volume 打进包；
- 修改报告封面/正文后，需要重新生成 `report.pdf`、`code.zip`、`raw-data.zip` 和校验文件。
