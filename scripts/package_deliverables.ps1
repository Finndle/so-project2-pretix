param(
    [string]$Stamp = ""
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

if (-not (Test-Path "report/report.pdf")) {
    throw "report/report.pdf not found; run scripts/render_report_docx.py and office_convert first."
}
if (-not (Test-Path "report/report.docx")) {
    throw "report/report.docx not found; run scripts/render_report_docx.py first."
}
if (-not (Test-Path "results/data-manifest.json")) {
    throw "results/data-manifest.json not found; run python scripts/make_manifest.py first."
}

if (-not $Stamp) { $Stamp = Get-Date -Format "yyyyMMdd" }
$outDir = Join-Path $repo "dist/deliverables-$Stamp"
if (Test-Path $outDir) { Remove-Item -Recurse -Force $outDir }
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# 1) report.pdf + report.docx
Copy-Item "report/report.pdf" (Join-Path $outDir "report.pdf") -Force
Copy-Item "report/report.docx" (Join-Path $outDir "report.docx") -Force

# 2) code.zip (no raw results, no PDF)
$codeStage = Join-Path $env:TEMP "so-project2-code-$Stamp"
if (Test-Path $codeStage) { Remove-Item -Recurse -Force $codeStage }
New-Item -ItemType Directory -Force -Path $codeStage | Out-Null
foreach ($item in @("README.md", ".env.example", "config", "docs", "scripts")) {
    Copy-Item -Recurse -Force (Join-Path $repo $item) (Join-Path $codeStage $item)
}
Get-ChildItem -Path $repo -Filter "docker-compose*.yml" -File | ForEach-Object {
    Copy-Item $_.FullName (Join-Path $codeStage $_.Name)
}
$reportStage = Join-Path $codeStage "report"
New-Item -ItemType Directory -Force -Path $reportStage | Out-Null
Copy-Item "report/report-draft.md" (Join-Path $reportStage "report-draft.md") -Force
Copy-Item -Recurse "report/figures" (Join-Path $reportStage "figures") -Force
$codeZip = Join-Path $outDir "code.zip"
Compress-Archive -Path (Join-Path $codeStage "*") -DestinationPath $codeZip -CompressionLevel Optimal
Remove-Item -Recurse -Force $codeStage

# 3) raw-data.zip (raw + intermediate + result data + manifest)
$dataStage = Join-Path $env:TEMP "so-project2-data-$Stamp"
if (Test-Path $dataStage) { Remove-Item -Recurse -Force $dataStage }
New-Item -ItemType Directory -Force -Path $dataStage | Out-Null
Copy-Item -Recurse "results" (Join-Path $dataStage "results")
$dataZip = Join-Path $outDir "raw-data.zip"
Compress-Archive -Path (Join-Path $dataStage "*") -DestinationPath $dataZip -CompressionLevel Optimal
Remove-Item -Recurse -Force $dataStage

# 4) checksums
$files = @("report.pdf", "report.docx", "code.zip", "raw-data.zip")
$lines = foreach ($f in $files) {
    $h = (Get-FileHash (Join-Path $outDir $f) -Algorithm SHA256).Hash.ToLower()
    "$h  $f"
}
$lines | Set-Content (Join-Path $outDir "SHA256SUMS.txt") -Encoding ascii

Get-ChildItem $outDir | Select-Object Name, Length
Write-Host "deliverables: $outDir"
