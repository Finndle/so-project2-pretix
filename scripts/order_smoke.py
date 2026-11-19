#!/usr/bin/env python3
"""Small pretix order-creation smoke test using only the Python standard library.

Required environment variables:
  PRETIX_BASE_URL       e.g. http://localhost:18000
  PRETIX_TOKEN          API token with event/order permissions
  PRETIX_ORGANIZER      organizer slug
  PRETIX_EVENT          event slug
  PRETIX_ITEM_ID        item (product) numeric id
Optional:
  PRETIX_TARGETS           comma-separated event:item pairs, e.g.
                           hot-event:1,hot-event-2:2
                           (alternative to PRETIX_EVENT + PRETIX_ITEM_ID)
  PRETIX_PAYMENT_PROVIDER  default: manual
  PRETIX_QUOTA_ID           only used for reporting
  ORDERS                    default: 100
  CONCURRENCY               default: 10
  PRETIX_TIMEOUT            default: 30 seconds
"""

from __future__ import annotations

import csv
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path


BASE_URL = os.environ.get("PRETIX_BASE_URL", "http://localhost:18000").rstrip("/")
TOKEN = os.environ.get("PRETIX_TOKEN", "")
ORGANIZER = os.environ.get("PRETIX_ORGANIZER", "")
EVENT = os.environ.get("PRETIX_EVENT", "")
ITEM_ID = os.environ.get("PRETIX_ITEM_ID", "")
PAYMENT_PROVIDER = os.environ.get("PRETIX_PAYMENT_PROVIDER", "manual")
QUOTA_ID = os.environ.get("PRETIX_QUOTA_ID", "")
ORDERS = int(os.environ.get("ORDERS", "100"))
CONCURRENCY = int(os.environ.get("CONCURRENCY", "10"))
TIMEOUT = float(os.environ.get("PRETIX_TIMEOUT", "30"))


def parse_targets() -> list[tuple[str, str]]:
    raw = os.environ.get("PRETIX_TARGETS", "").strip()
    if raw:
        targets = []
        for part in raw.split(","):
            event, item = part.split(":", 1)
            targets.append((event.strip(), item.strip()))
        return targets
    if EVENT and ITEM_ID:
        return [(EVENT, ITEM_ID)]
    return []


TARGETS = parse_targets()


def require_env() -> None:
    missing = [
        name
        for name, value in {
            "PRETIX_TOKEN": TOKEN,
            "PRETIX_ORGANIZER": ORGANIZER,
        }.items()
        if not value
    ]
    if not TARGETS:
        missing.append("PRETIX_TARGETS or PRETIX_EVENT+PRETIX_ITEM_ID")
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}")


def order_url(event: str) -> str:
    return (
        f"{BASE_URL}/api/v1/organizers/{ORGANIZER}/events/{event}/orders/"
    )


def make_payload(item_id: str, order_no: int, run_id: str) -> dict:
    email = f"smoke+{run_id}-{order_no}@example.org"
    full_name = f"Smoke User {order_no}"
    payload = {
        "email": email,
        "locale": "en",
        "sales_channel": "web",
        "send_mail": False,
        "invoice_address": {
            "is_business": False,
            "name_parts": {"full_name": full_name},
            "street": "1 Test Street",
            "zipcode": "200062",
            "city": "Shanghai",
            "country": "CN",
            "internal_reference": "",
            "vat_id": "",
        },
        "positions": [
            {
                "item": int(item_id),
                "variation": None,
                "attendee_name_parts": {"full_name": full_name},
                "answers": [],
            }
        ],
        "fees": [],
    }
    if PAYMENT_PROVIDER:
        payload["payment_provider"] = PAYMENT_PROVIDER
    return payload


def create_order(order_no: int, run_id: str) -> dict:
    event, item_id = TARGETS[(order_no - 1) % len(TARGETS)]
    payload = json.dumps(make_payload(item_id, order_no, run_id)).encode("utf-8")
    req = urllib.request.Request(
        order_url(event),
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Token {TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    started = time.perf_counter()
    status = 0
    body = ""
    error = ""
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            status = resp.status
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status = exc.code
        body = exc.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    order_code = ""
    detail = ""
    if body:
        try:
            parsed = json.loads(body)
            order_code = parsed.get("code", "")
            detail = parsed.get("detail", "") or parsed.get("error", "")
            if not detail and isinstance(parsed, dict):
                # pretix validation errors are often nested by field
                detail = json.dumps(parsed, ensure_ascii=False)[:300]
        except json.JSONDecodeError:
            detail = body[:300]

    return {
        "order_no": order_no,
        "event": event,
        "item_id": int(item_id),
        "status": status,
        "latency_ms": round(elapsed_ms, 3),
        "order_code": order_code,
        "error": error,
        "detail": detail,
    }


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def main() -> int:
    require_env()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    out_dir = Path("results")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{run_id}-smoke.csv"

    print("targets=" + ",".join(f"{event}:{item}" for event, item in TARGETS))
    print(
        f"orders={ORDERS} concurrency={CONCURRENCY} "
        f"payment={PAYMENT_PROVIDER} quota={QUOTA_ID or '-'}"
    )

    started = time.perf_counter()
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        futures = [pool.submit(create_order, i, run_id) for i in range(1, ORDERS + 1)]
        for future in as_completed(futures):
            results.append(future.result())

    wall = time.perf_counter() - started
    results.sort(key=lambda row: row["order_no"])
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    latencies = [r["latency_ms"] for r in results]
    status_counts: dict[int, int] = {}
    for row in results:
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1

    successes = status_counts.get(201, 0)
    print("\n=== summary ===")
    print(f"success(201)={successes}/{len(results)} rate={successes / len(results):.1%}")
    print(f"status_counts={dict(sorted(status_counts.items()))}")
    print(
        f"p50={percentile(latencies, 0.50):.1f}ms "
        f"p95={percentile(latencies, 0.95):.1f}ms "
        f"p99={percentile(latencies, 0.99):.1f}ms "
        f"mean={statistics.fmean(latencies):.1f}ms "
        f"wall={wall:.2f}s throughput={len(results) / wall:.1f} orders/s"
    )
    print(f"raw={out_path.resolve()}")

    meta = {
        "run_id": run_id,
        "base_url": BASE_URL,
        "organizer": ORGANIZER,
        "targets": [{"event": event, "item_id": int(item)} for event, item in TARGETS],
        "hotspots": len(TARGETS),
        "quota_id": QUOTA_ID,
        "payment_provider": PAYMENT_PROVIDER,
        "orders": ORDERS,
        "concurrency": CONCURRENCY,
        "wall_seconds": round(wall, 3),
        "throughput_orders_per_second": round(len(results) / wall, 3),
        "success_201": successes,
        "status_counts": {str(k): v for k, v in sorted(status_counts.items())},
        "latency_ms": {
            "p50": round(percentile(latencies, 0.50), 3),
            "p95": round(percentile(latencies, 0.95), 3),
            "p99": round(percentile(latencies, 0.99), 3),
            "mean": round(statistics.fmean(latencies), 3),
        },
    }
    meta_path = out_path.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"meta={meta_path.resolve()}")

    failures = [r for r in results if r["status"] != 201]
    if failures:
        print("\n=== first failures ===")
        for row in failures[:5]:
            print(
                f"#{row['order_no']} status={row['status']} "
                f"detail={row['error'] or row['detail']!r}"
            )
    return 0 if successes == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
