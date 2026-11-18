"""Reset local pretix test data between benchmark runs.

DESTRUCTIVE: this truncates order-related tables for the whole local pretix database.
It is intended only for the disposable lab database created by docker-compose.yml.

Run inside the pretix container:
  ALLOW_DESTRUCTIVE_RESET=1 pretix shell -c "exec(open('/scripts/reset_pretix.py').read())"

It resets every quota named "Hot quota" in the lab organizer, which supports the
single-hotspot / multi-hotspot experiments.
"""

import os

from django.db import connection
from django_scopes import scope

from pretix.base.models import Organizer, Quota

ORG_SLUG = os.environ.get("PRETIX_ORGANIZER", "solab")
QUOTA_SIZE = int(os.environ.get("QUOTA_SIZE", "1000"))

if os.environ.get("ALLOW_DESTRUCTIVE_RESET") != "1":
    raise SystemExit("Refusing destructive reset: set ALLOW_DESTRUCTIVE_RESET=1 for the local lab only.")


def main():
    with connection.cursor() as cursor:
        cursor.execute("TRUNCATE pretixbase_order CASCADE")

    org = Organizer.objects.get(slug=ORG_SLUG)
    with scope(organizer=org):
        quotas = list(Quota.objects.filter(event__organizer=org, name="Hot quota").select_related("event"))
        results = []
        for quota in quotas:
            quota.size = QUOTA_SIZE
            quota.closed = False
            quota.save()
            quota.rebuild_cache()
            results.append({
                "event": quota.event.slug,
                "quota_id": quota.pk,
                "availability": quota.availability(),
            })
        print(f"RESET_JSON:{{\"quota_size\": {QUOTA_SIZE}, \"quotas\": {results}}}")


main()
