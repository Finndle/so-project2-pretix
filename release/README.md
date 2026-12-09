# Release data

`raw-data.zip` contains the raw/intermediate/result CSV and JSON files plus
`data-manifest.json`. Unzip it at the repository root; the archive already
contains `results/`.

The manifest is a snapshot of the older repository layout, so it also lists
code/docs entries. For archive verification, use the files under `results/`;
they are the actual benchmark data.

Report and code are tracked directly in this repository:

- `51290713114 葛逸涛 Pretix热门开票场景的性能优化 研究报告.pdf`
- `scripts/`, `config/`, `deploy/`, `formal/`

The zip is provided because GitHub does not need 500+ individual benchmark CSV
files in the source tree.


