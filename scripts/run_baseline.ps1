param(
    [string]$Workers = "1,2,4,8",
    [string]$ConcurrencyLevels = "20,50",
    [int]$Orders = 200,
    [int]$Reps = 5,
    [int]$WarmupOrders = 30
)

$WorkerList = @($Workers.Split(",") | ForEach-Object { [int]$_.Trim() })
$ConcurrencyList = @($ConcurrencyLevels.Split(",") | ForEach-Object { [int]$_.Trim() })

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

if (-not $env:PRETIX_TOKEN) { throw "Set PRETIX_TOKEN first (see README / deploy/.env.example)." }

$composeArgs = @("--project-directory", ".", "-f", "deploy/docker-compose.yml")

function Wait-Pretix {
    param([int]$TimeoutSec = 60)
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
    param([int]$Concurrency, [int]$Count)
    $env:ORDERS = "$Count"
    $env:CONCURRENCY = "$Concurrency"
    $output = & python scripts/order_smoke.py 2>&1
    $exit = $LASTEXITCODE
    $metaLine = $output | Where-Object { $_ -match '^meta=' } | Select-Object -Last 1
    if (-not $metaLine) {
        $output | Select-Object -Last 20 | ForEach-Object { Write-Host $_ }
        throw "No meta= line from order_smoke.py (exit $exit)"
    }
    $metaPath = ($metaLine -replace '^meta=', '').Trim()
    $meta = Get-Content $metaPath -Raw | ConvertFrom-Json
    return [pscustomobject]@{
        workers     = [int]$env:PRETIX_WORKERS
        concurrency = $Concurrency
        orders      = $Count
        success     = [int]$meta.success_201
        p50_ms      = [double]$meta.latency_ms.p50
        p95_ms      = [double]$meta.latency_ms.p95
        p99_ms      = [double]$meta.latency_ms.p99
        throughput  = [double]$meta.throughput_orders_per_second
        wall_s      = [double]$meta.wall_seconds
        status      = ($meta.status_counts | ConvertTo-Json -Compress)
        meta_path   = $metaPath
    }
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $repo "results/baseline-matrix-$stamp.csv"
$rows = @()

foreach ($w in $WorkerList) {
    Write-Host "=== workers=$w ==="
    $env:PRETIX_WORKERS = "$w"
    docker compose @composeArgs up -d pretix | Out-Null
    Wait-Pretix

    # Warm up this worker configuration once.
    Write-Host "warmup workers=$w"
    Invoke-Smoke -Concurrency 10 -Count $WarmupOrders | Out-Null

    foreach ($c in $ConcurrencyList) {
        for ($r = 1; $r -le $Reps; $r++) {
            Write-Host "run workers=$w concurrency=$c rep=$r/$Reps"
            $row = Invoke-Smoke -Concurrency $c -Count $Orders
            $row | Add-Member -NotePropertyName rep -NotePropertyValue $r
            $rows += $row
            $rows | Select-Object workers, concurrency, rep, orders, success, p50_ms, p95_ms, p99_ms, throughput |
                Export-Csv -Path $out -NoTypeInformation -Encoding utf8
        }
    }
}

# Restore the working default.
$env:PRETIX_WORKERS = "4"
docker compose @composeArgs up -d pretix | Out-Null

Write-Host ""
Write-Host "raw matrix: $out"
$summary = $rows |
    Group-Object workers, concurrency |
    ForEach-Object {
        $g = $_.Group
        [pscustomobject]@{
            workers     = $g[0].workers
            concurrency = $g[0].concurrency
            runs        = $g.Count
            success     = ($g | Measure-Object success -Sum).Sum
            orders      = ($g | Measure-Object orders -Sum).Sum
            p95_median  = ($g.p95_ms | Sort-Object)[[int][math]::Floor($g.Count / 2)]
            tp_median   = ($g.throughput | Sort-Object)[[int][math]::Floor($g.Count / 2)]
            tp_min      = ($g.throughput | Measure-Object -Minimum).Minimum
            tp_max      = ($g.throughput | Measure-Object -Maximum).Maximum
        }
    } | Sort-Object workers, concurrency
$summary | Format-Table -AutoSize
$summaryPath = Join-Path $repo "results/baseline-summary-$stamp.csv"
$summary | Export-Csv -Path $summaryPath -NoTypeInformation -Encoding utf8
Write-Host "summary: $summaryPath"


