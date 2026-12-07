#!/usr/bin/env python3
"""Bounded model check of the quota critical section.

This is a deliberately small abstraction, not a model of all pretix code:
clients may read the remaining quota, optionally take the quota lock,
recheck, and commit one order.  The checker enumerates all interleavings
for a small quota and reports whether the no-oversell invariant can fail.
"""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path

QUOTA = 3
CLIENTS = 2
MAX_STATES = 200000
OUT = Path(__file__).resolve().parent / "result.json"


def explore(use_lock: bool) -> dict:
    # state = (remaining, orders, lock_held, pending_reads)
    start = (QUOTA, 0, False, ())
    seen = {start}
    q = deque([start])
    bad = None
    while q:
        remaining, orders, locked, pending = q.popleft()
        if remaining < 0 or orders > QUOTA or remaining + orders != QUOTA:
            bad = {
                "remaining": remaining,
                "orders": orders,
                "locked": locked,
                "pending_reads": list(pending),
            }
            break

        nxt = []
        if use_lock:
            if not locked:
                nxt.append((remaining, orders, True, pending))
            if locked and not pending:
                nxt.append((remaining, orders, True, (remaining,)))
            if locked and pending and remaining > 0:
                nxt.append((remaining - 1, orders + 1, True, ()))
            if locked and pending and remaining == 0:
                nxt.append((remaining, orders, True, ()))
            if locked:
                nxt.append((remaining, orders, False, pending))
        else:
            if len(pending) < CLIENTS:
                nxt.append((remaining, orders, False, pending + (remaining,)))
            if pending:
                value = pending[0]
                if value > 0:
                    nxt.append((value - 1, orders + 1, False, pending[1:]))

        for state in nxt:
            if state not in seen:
                if len(seen) >= MAX_STATES:
                    raise RuntimeError("state cap reached")
                seen.add(state)
                q.append(state)

    return {
        "use_lock": use_lock,
        "states": len(seen),
        "invariant_holds": bad is None,
        "counterexample": bad,
    }


def main() -> int:
    safe = explore(True)
    unsafe = explore(False)
    result = {
        "model": "bounded quota critical-section model",
        "quota": QUOTA,
        "clients": CLIENTS,
        "safe_with_lock": safe,
        "unsafe_without_lock": unsafe,
        "expected": {
            "safe_with_lock": True,
            "unsafe_without_lock": False,
        },
        "violation": "remaining + orders > QUOTA (quota conservation broken; orders may still be <= QUOTA)",
        "pass": safe["invariant_holds"] and not unsafe["invariant_holds"],
    }
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
