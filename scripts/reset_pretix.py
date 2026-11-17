"""Reset local pretix test data between benchmark runs.

DESTRUCTIVE: this truncates order-related tables for the whole local pretix database.
It is intended only for the disposable lab database created by docker-compose.yml.

Run inside the pretix container:
  ALLOW_DESTRUCTIVE_RESET=1 pretix shell -c "exec(open('/scripts/reset_pretix.py').read())"
"""

import os

from django.db import connection
from django_scopes import scope

from pretix.base.models import Event, Organizer, Quota

ORG_SLUG = os.environ.get("PRETIX_ORGANIZER", "solab")
EVENT_SLUG = os.environ.get("PRETIX_EVENT", "hot-event")
QUOTA_SIZE = int(os.environ.get("QUOTA_SIZE", "1000"))

if os.environ.get("ALLOW_DESTRUCTIVE_RESET") != "1":
    raise SystemExit("Refusing destructive reset: set ALLOW_DESTRUCTIVE_RESET=1 for the local lab only.")


def main():
    with connection.cursor() as cursor:
        cursor.execute("TRUNCATE pretixbase_order CASCADE")

    org = Organizer.objects.get(slug=ORG_SLUG)
    with scope(organizer=org):
        event = Event.objects.get(organizer=org, slug=EVENT_SLUG)
        quota = Quota.objects.get(event=event, name="Hot quota")
        quota.size = QUOTA_SIZE
        quota.closed = False
        quota.save()
        quota.rebuild_cache()
        print(f"RESET_JSON:{{\"quota_size\": {quota.size}, \"availability\": {quota.availability()}}}")


main()
