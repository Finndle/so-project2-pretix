$ErrorActionPreference = "Stop"
Set-Location "E:\first_year_master\system_optimize\SO-project2"

Write-Host "=== pretix runtime evidence (best config) ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "PS> docker compose --project-directory . -f deploy/docker-compose.yml -f deploy/docker-compose.celery2.yml ps" -ForegroundColor Yellow
docker compose --project-directory . -f deploy/docker-compose.yml -f deploy/docker-compose.celery2.yml ps
Write-Host ""
Write-Host "PS> powershell -File scripts/reproduce.ps1 -Mode best" -ForegroundColor Yellow
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reproduce.ps1 -Mode best
Write-Host ""
Write-Host "PS> DB check" -ForegroundColor Yellow
docker compose --project-directory . -f deploy/docker-compose.yml -f deploy/docker-compose.celery2.yml exec -T pretix pretix shell -c "from django_scopes import scope; from pretix.base.models import Organizer,Order,Quota; o=Organizer.objects.get(slug='solab'); s=scope(organizer=o); s.__enter__(); q=Quota.objects.get(pk=1); print('ORDERS',Order.objects.filter(event_id=1).count()); print('QUOTA',q.availability()); s.__exit__(None,None,None)"
Write-Host ""
Write-Host "Keep this window open for the screenshot..." -ForegroundColor Green
Read-Host "Press Enter to close"


