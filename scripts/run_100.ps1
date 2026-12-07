param(
    [int]$Reps = 5,
    [int]$Orders = 200,
    [int]$Concurrency = 100,
    [int]$WarmupOrders = 30
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
if (-not $env:PRETIX_TOKEN) { throw "Set PRETIX_TOKEN first." }

$compose = @("--project-directory", ".", "-f", "deploy/docker-compose.yml", "-f", "deploy/docker-compose.celery2.yml")
$env:PRETIX_PORT = "18000"
$env:PRETIX_WORKERS = "4"

function Wait-Pretix {
    param([int]$TimeoutSec = 90)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri "http://localhost:18000/control/login" -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { return }
        } catch { }
        Start-Sleep -Seconds 2
    }
    throw "pretix did not become ready within $TimeoutSec seconds"
}

function Invoke-Smoke {
    param([int]$C, [int]$N)
    $env:ORDERS = "$N"
    $env:CONCURRENCY = "$C"
    $output = & python scripts/order_smoke.py 2>&1
    $exit = $LASTEXITCODE
    $metaLine = $output | Where-Object { $_ -match '^meta=' } | Select-Object -Last 1
    if (-not $metaLine) { $output | Select-Object -Last 20 | Write-Host; throw "No meta= (exit $exit)" }
    $metaPath = ($metaLine -replace '^meta=', '').Trim()
    $meta = Get-Content $metaPath -Raw | ConvertFrom-Json
    return [pscustomobject]@{
        concurrency = $C
        orders      = $N
        success     = [int]$meta.success_201
        p50_ms      = [double]$meta.latency_ms.p50
        p95_ms      = [double]$meta.latency_ms.p95
        p99_ms      = [double]$meta.latency_ms.p99
        throughput  = [double]$meta.throughput_orders_per_second
        wall_s      = [double]$meta.wall_seconds
        meta_path   = $metaPath
    }
}

& docker compose @compose up -d | Out-Null
Wait-Pretix
& docker compose @compose exec -T -e ALLOW_DESTRUCTIVE_RESET=1 -e QUOTA_SIZE=20000 pretix pretix shell -c "exec(open('/scripts/reset_pretix.py').read())" | Out-Null
Invoke-Smoke -C 10 -N $WarmupOrders | Out-Null

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $repo "results/p1-100-$stamp.csv"
$rows = @()
for ($r = 1; $r -le $Reps; $r++) {
    Write-Host "run concurrency=$Concurrency rep=$r/$Reps"
    $row = Invoke-Smoke -C $Concurrency -N $Orders
    $row | Add-Member -NotePropertyName rep -NotePropertyValue $r
    $rows += $row
    $rows | Select-Object concurrency, rep, orders, success, p50_ms, p95_ms, p99_ms, throughput |
        Export-Csv -Path $out -NoTypeInformation -Encoding utf8
}
$summary = $rows | ForEach-Object {
    [pscustomobject]@{
        concurrency = $_.concurrency
        runs        = $rows.Count
        success     = ($rows | Measure-Object success -Sum).Sum
        orders      = ($rows | Measure-Object orders -Sum).Sum
        p95_median  = ($rows.p95_ms | Sort-Object)[[int][math]::Floor($rows.Count / 2)]
        tp_median   = ($rows.throughput | Sort-Object)[[int][math]::Floor($rows.Count / 2)]
        tp_min      = ($rows.throughput | Measure-Object -Minimum).Minimum
        tp_max      = ($rows.throughput | Measure-Object -Maximum).Maximum
    }
} | Select-Object -First 1
$summary | Format-Table -AutoSize
$summaryPath = Join-Path $repo "results/p1-100-summary-$stamp.csv"
$summary | Export-Csv -Path $summaryPath -NoTypeInformation -Encoding utf8
Write-Host "raw: $out"
Write-Host "summary: $summaryPath"


