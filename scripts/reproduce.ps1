param(
    [ValidateSet("smoke", "full", "best")]
    [string]$Mode = "smoke",
    [int]$Orders = 20,
    [int]$Concurrency = 5
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$script:composeArgs = if ($Mode -eq "best") {
    @("-f", "docker-compose.yml", "-f", "docker-compose.celery2.yml")
} else {
    @("-f", "docker-compose.yml")
}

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

function Invoke-PretixShell {
    param([string]$Code)
    $out = docker compose @script:composeArgs exec -T pretix pretix shell -c $Code 2>&1
    if ($LASTEXITCODE -ne 0) {
        $out | Select-Object -Last 30 | ForEach-Object { Write-Host $_ }
        throw "pretix shell failed"
    }
    return $out
}

Write-Host "=== 1. Docker / pretix ==="
docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker is not running. Start Docker Desktop first." }
$env:PRETIX_PORT = "18000"
$env:PRETIX_WORKERS = "4"
docker compose @script:composeArgs up -d | Out-Null
Wait-Pretix
Write-Host "pretix ready on http://localhost:18000/control/"

Write-Host "=== 2. fixture + reset ==="
$bootOut = Invoke-PretixShell "exec(open('/scripts/bootstrap_pretix.py').read())"
$bootLine = $bootOut | Where-Object { $_ -match '^BOOTSTRAP_JSON:' } | Select-Object -Last 1
if (-not $bootLine) { $bootOut | Select-Object -Last 30 | ForEach-Object { Write-Host $_ }; throw "No BOOTSTRAP_JSON" }
$boot = ($bootLine -replace '^BOOTSTRAP_JSON:', '').Trim() | ConvertFrom-Json
$env:PRETIX_TOKEN = $boot.token
$env:PRETIX_ORGANIZER = $boot.organizer
$env:PRETIX_EVENT = $boot.event
$env:PRETIX_ITEM_ID = "$($boot.item_id)"
$env:PRETIX_QUOTA_ID = "$($boot.quota_id)"
Write-Host "fixture: organizer=$($boot.organizer) event=$($boot.event) item=$($boot.item_id) quota=$($boot.quota_id)"

$resetOut = docker compose @script:composeArgs exec -T -e ALLOW_DESTRUCTIVE_RESET=1 -e QUOTA_SIZE=20000 pretix pretix shell -c "exec(open('/scripts/reset_pretix.py').read())" 2>&1
if ($LASTEXITCODE -ne 0) {
    $resetOut | Select-Object -Last 30 | ForEach-Object { Write-Host $_ }
    throw "reset failed"
}
$resetLine = $resetOut | Where-Object { $_ -match '^RESET_JSON:' } | Select-Object -Last 1
if (-not $resetLine) { throw "No RESET_JSON" }
Write-Host "reset: $resetLine"

Write-Host "=== 3. order smoke ==="
if ($Mode -eq "full" -or $Mode -eq "best") {
    $Orders = 200
    $Concurrency = 20
}
$env:ORDERS = "$Orders"
$env:CONCURRENCY = "$Concurrency"
$smokeOut = python scripts/order_smoke.py 2>&1
$exit = $LASTEXITCODE
$smokeOut | Select-Object -Last 12 | ForEach-Object { Write-Host $_ }
$metaLine = $smokeOut | Where-Object { $_ -match '^meta=' } | Select-Object -Last 1
if (-not $metaLine) { throw "No meta= from order_smoke.py (exit $exit)" }
$meta = Get-Content (($metaLine -replace '^meta=', '').Trim()) -Raw | ConvertFrom-Json

Write-Host "=== 4. correctness check ==="
$checkCode = @"
from django_scopes import scope
from pretix.base.models import Organizer, Order, Quota
o = Organizer.objects.get(slug='$($boot.organizer)')
s = scope(organizer=o); s.__enter__()
q = Quota.objects.get(pk=$($boot.quota_id))
print('CHECK_JSON:' + __import__('json').dumps({'orders': Order.objects.filter(event_id=$($boot.event_id)).count(), 'availability': q.availability()}))
s.__exit__(None, None, None)
"@
$checkOut = Invoke-PretixShell $checkCode
$checkLine = $checkOut | Where-Object { $_ -match '^CHECK_JSON:' } | Select-Object -Last 1
if (-not $checkLine) { throw "No CHECK_JSON" }
$check = ($checkLine -replace '^CHECK_JSON:', '').Trim() | ConvertFrom-Json
$ordersInDb = [int]$check.orders
$quotaLeft = [int]$check.availability[1]

$ok = ($meta.success_201 -eq $Orders) -and ($ordersInDb -eq $Orders) -and ($quotaLeft -eq (20000 - $Orders))
if (-not $ok) {
    Write-Host "REPRO_FAIL: expected success=$Orders, db_orders=$Orders, quota_left=$((20000 - $Orders)); actual success=$($meta.success_201), db_orders=$ordersInDb, quota_left=$quotaLeft" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "REPRO_PASS"
Write-Host "  mode=$Mode orders=$Orders concurrency=$Concurrency success=$($meta.success_201)"
Write-Host "  p95=$($meta.latency_ms.p95) ms throughput=$($meta.throughput_orders_per_second) orders/s"
Write-Host "  db_orders=$ordersInDb quota_left=$quotaLeft"
Write-Host "  raw=$($meta.run_id)-smoke.csv"
