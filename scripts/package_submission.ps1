param(
    [string]$Output = ""
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

if (-not (Test-Path "report/report.pdf")) {
    throw "report/report.pdf not found; run scripts/render_report_docx.py and office_convert first."
}

Write-Host "=== manifest ==="
python scripts/make_manifest.py

$stamp = Get-Date -Format "yyyyMMdd"
if (-not $Output) {
    $Output = "dist/so-project2-submission-$stamp.zip"
}
$outPath = Join-Path $repo $Output
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outPath) | Out-Null

$stage = Join-Path $env:TEMP "so-project2-submission-$stamp"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force -Path $stage | Out-Null

$items = @(
    "README.md",
    ".env.example",
    "docker-compose.yml",
    "config",
    "docs",
    "report",
    "results",
    "scripts"
)
foreach ($item in $items) {
    $src = Join-Path $repo $item
    if (Test-Path $src) {
        Copy-Item -Recurse -Force $src (Join-Path $stage $item)
    }
}

# Do not ship local-only / secret files.
foreach ($exclude in @(".env", "results/report-preview.html", "report/report-draft.pdf", "report/report-draft.html")) {
    $p = Join-Path $stage $exclude
    if (Test-Path $p) { Remove-Item -Force $p }
}

if (Test-Path $outPath) { Remove-Item -Force $outPath }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $outPath -CompressionLevel Optimal
Remove-Item -Recurse -Force $stage

$sizeMb = [math]::Round((Get-Item $outPath).Length / 1MB, 2)
Write-Host "package: $outPath ($sizeMb MB)"
