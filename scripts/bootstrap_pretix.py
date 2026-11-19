"""Idempotent local pretix lab bootstrap.

Run inside the pretix container:
  pretix shell -c "exec(open('/scripts/bootstrap_pretix.py').read())"

Prints a machine-readable line:
  BOOTSTRAP_JSON:{...}
"""

import json
import os
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from django_scopes import scope

from pretix.base.models import (
    Event, Item, Organizer, Quota, Team, TeamAPIToken,
)

ORG_SLUG = os.environ.get("PRETIX_ORGANIZER", "solab")
EVENT_SLUG = os.environ.get("PRETIX_EVENT", "hot-event")
QUOTA_SIZE = int(os.environ.get("QUOTA_SIZE", "100"))
ITEM_NAME = "General Admission"
QUOTA_NAME = "Hot quota"
TEAM_NAME = "Load Test"
TOKEN_NAME = "load-test"


def main():
    org, _ = Organizer.objects.get_or_create(
        slug=ORG_SLUG,
        defaults={"name": "SO Lab"},
    )

    with scope(organizer=org):
        event, _ = Event.objects.get_or_create(
            organizer=org,
            slug=EVENT_SLUG,
            defaults={
                "name": "Hot Event - SO Lab Load Test",
                "live": True,
                "currency": "EUR",
                "date_from": timezone.now() + timedelta(days=30),
                "date_to": timezone.now() + timedelta(days=30, hours=3),
                "location": "Shanghai",
            },
        )
        event.live = True
        event.save()
        event.settings.timezone = "Asia/Shanghai"
        event.settings.show_times = True

        item, _ = Item.objects.get_or_create(
            event=event,
            name=ITEM_NAME,
            defaults={
                "default_price": Decimal("0.00"),
                "active": True,
                "admission": True,
            },
        )
        item.active = True
        item.save()

        quota, _ = Quota.objects.get_or_create(
            event=event,
            name=QUOTA_NAME,
            defaults={"size": QUOTA_SIZE},
        )
        quota.size = QUOTA_SIZE
        quota.closed = False
        quota.save()
        quota.items.set([item])

    team, _ = Team.objects.get_or_create(
        organizer=org,
        name=TEAM_NAME,
        defaults={
            "all_events": True,
            "all_event_permissions": True,
            "all_organizer_permissions": True,
        },
    )
    team.all_events = True
    team.all_event_permissions = True
    team.all_organizer_permissions = True
    team.save()

    token, _ = TeamAPIToken.objects.get_or_create(
        team=team,
        name=TOKEN_NAME,
        defaults={"active": True},
    )
    token.active = True
    token.save()

    result = {
        "organizer": org.slug,
        "event": event.slug,
        "event_id": event.pk,
        "item_id": item.pk,
        "quota_id": quota.pk,
        "quota_size": quota.size,
        "token": token.token,
        "base_url": "http://localhost:18000",
    }
    print("BOOTSTRAP_JSON:" + json.dumps(result, ensure_ascii=False))


main()
