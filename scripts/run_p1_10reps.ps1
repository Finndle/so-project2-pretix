param(
    [string]$ConcurrencyLevels = "20,50",
    [int]$Orders = 200,
    [int]$Reps = 10,
    [int]$WarmupOrders = 30
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

if (-not $env:PRETIX_TOKEN) { throw "Set PRETIX_TOKEN first (see README / deploy/.env.example)." }

$ConcurrencyList = @($ConcurrencyLevels.Split(",") | ForEach-Object { [int]$_.Trim() })
$baseCompose = @("--project-directory", ".", "-f", "deploy/docker-compose.yml")
$bestCompose = @("--project-directory", ".", "-f", "deploy/docker-compose.yml", "-f", "deploy/docker-compose.celery2.yml")
$configs = @(
    [pscustomobject]@{ Name = "b0"; Workers = 1; Celery = 8; Compose = $baseCompose },
    [pscustomobject]@{ Name = "best"; Workers = 4; Celery = 2; Compose = $bestCompose }
)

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
    param([int]$Concurrency, [int]$Count)
    $env:ORDERS = "$Count"
    $env:CONCURRENCY = "$Concurrency"
    $output = & python scripts/order_smoke.py 2>&1
    $exit = $LASTEXITCODE
    $metaLine = $output | Where-Object { $_ -match '^meta=' } | Select-Object -Last 1
    if (-not $metaLine) {
        $output | Select-Object -Last 20 | ForEach-Object { Write-Host $_ }
        throw "No meta= from order_smoke.py (exit $exit)"
    }
    $metaPath = ($metaLine -replace '^meta=', '').Trim()
    $meta = Get-Content $metaPath -Raw | ConvertFrom-Json
    return [pscustomobject]@{
        config      = $script:currentConfig.Name
        workers     = $script:currentConfig.Workers
        celery      = $script:currentConfig.Celery
        concurrency = $Concurrency
        orders      = $Count
        success     = [int]$meta.success_201
        p50_ms      = [double]$meta.latency_ms.p50
        p95_ms      = [double]$meta.latency_ms.p95
        p99_ms      = [double]$meta.latency_ms.p99
        throughput  = [double]$meta.throughput_orders_per_second
        wall_s      = [double]$meta.wall_seconds
        meta_path   = $metaPath
    }
}

$env:PRETIX_PORT = "18000"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $repo "results/p1-10reps-$stamp.csv"
$rows = @()
$script:currentConfig = $null

foreach ($cfg in $configs) {
    $script:currentConfig = $cfg
    $env:PRETIX_WORKERS = "$($cfg.Workers)"
    Write-Host "=== config=$($cfg.Name) workers=$($cfg.Workers) celery=$($cfg.Celery) ==="
    & docker compose @($cfg.Compose) up -d | Out-Null
    Wait-Pretix

    $resetOut = & docker compose @($cfg.Compose) exec -T -e ALLOW_DESTRUCTIVE_RESET=1 -e QUOTA_SIZE=20000 pretix pretix shell -c "exec(open('/scripts/reset_pretix.py').read())" 2>&1
    if ($LASTEXITCODE -ne 0) { $resetOut | Select-Object -Last 20 | Write-Host; throw "reset failed" }

    Write-Host "warmup config=$($cfg.Name)"
    Invoke-Smoke -Concurrency 10 -Count $WarmupOrders | Out-Null

    foreach ($c in $ConcurrencyList) {
        for ($r = 1; $r -le $Reps; $r++) {
            Write-Host "run config=$($cfg.Name) concurrency=$c rep=$r/$Reps"
            $row = Invoke-Smoke -Concurrency $c -Count $Orders
            $row | Add-Member -NotePropertyName rep -NotePropertyValue $r
            $rows += $row
            $rows | Select-Object config, workers, celery, concurrency, rep, orders, success, p50_ms, p95_ms, p99_ms, throughput |
                Export-Csv -Path $out -NoTypeInformation -Encoding utf8
        }
    }
}

# Leave the lab in the best-known configuration.
$env:PRETIX_WORKERS = "4"
& docker compose @bestCompose up -d | Out-Null

Write-Host ""
Write-Host "raw matrix: $out"
$summary = $rows |
    Group-Object config, concurrency |
    ForEach-Object {
        $g = $_.Group
        [pscustomobject]@{
            config      = $g[0].config
            workers     = $g[0].workers
            celery      = $g[0].celery
            concurrency = $g[0].concurrency
            runs        = $g.Count
            success     = ($g | Measure-Object success -Sum).Sum
            orders      = ($g | Measure-Object orders -Sum).Sum
            p95_median  = ($g.p95_ms | Sort-Object)[[int][math]::Floor($g.Count / 2)]
            tp_median   = ($g.throughput | Sort-Object)[[int][math]::Floor($g.Count / 2)]
            tp_min      = ($g.throughput | Measure-Object -Minimum).Minimum
            tp_max      = ($g.throughput | Measure-Object -Maximum).Maximum
        }
    } | Sort-Object config, concurrency
$summary | Format-Table -AutoSize
$summaryPath = Join-Path $repo "results/p1-10reps-summary-$stamp.csv"
$summary | Export-Csv -Path $summaryPath -NoTypeInformation -Encoding utf8
Write-Host "summary: $summaryPath"


