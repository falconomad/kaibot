#!/usr/bin/env python3
"""Record a planned stop of the engine, so the alarms off the Mac do not page for it (audit 3 10D.1, #852).

`scripts/service.sh stop|restart|hold` calls `stop` before it stops the engine; `start|unhold` call `clear`. The record
is one row through `public.kb_planned_stop` (migration 0057; service_role only, the key the engine's .env holds).
The liveness rule (`kaibot.engine_liveness`) then says `planned_stop`, not `stale`, for a heartbeat that stopped
within 10 minutes of the record, until it runs out:

    planned_stop.py stop [--hold] [--env-file FILE]   until the next calendar start (the next weekday at
                                                        --start-hour, default 15:00 local, plus 30 minutes);
                                                        --hold: until cleared
    planned_stop.py clear [--env-file FILE]           end every open planned stop (the engine is meant to run)

A stop that is not recorded is said, never fatal: the engine still stops, and the alarms page for it. Exit 0
recorded, 1 not recorded. The key is never printed. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import urllib.request
from datetime import datetime, timedelta

DEFAULT_SUPABASE_URL = "https://dosdkdlxejqynbgkjhup.supabase.co"
KEYS = ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY")


def settings(env_file: str | None) -> dict:
    got = {}
    if env_file:
        try:
            with open(env_file, encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            lines = []
        for line in lines:
            m = re.match(r"^\s*(?:export\s+)?([A-Z_]+)=(.*)$", line)
            if m and m.group(1) in KEYS:
                got[m.group(1)] = re.sub(r"\s+#.*$", "", m.group(2)).strip().strip("'\"")
    for k in KEYS:
        if os.environ.get(k):
            got[k] = os.environ[k]
    return got


def next_start(now: datetime, hour: int) -> datetime:
    """The next calendar start of the service (weekdays at `hour`, local time), plus 30 minutes to beat again."""
    d = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if d <= now:
        d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d + timedelta(minutes=30)


def main(argv=None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=["stop", "clear"])
    ap.add_argument("--hold", action="store_true")
    ap.add_argument("--env-file", help="the engine's .env (service.sh passes it)")
    ap.add_argument("--start-hour", type=int, default=15, help="the service's daily start hour (service.sh passes it)")
    a = ap.parse_args(argv)
    s = settings(a.env_file)
    key = s.get("SUPABASE_SERVICE_KEY") or s.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        print("planned stop not recorded: no Supabase key in the .env (the alarms will page for this stop)",
              file=sys.stderr)
        return 1
    args: dict = {"p_action": a.action}
    if a.action == "stop":
        hour = a.start_hour if 0 <= a.start_hour <= 23 else 15
        local = (now or datetime.now().astimezone())
        args["p_until"] = None if a.hold else next_start(local, hour).isoformat()
        args["p_note"] = f"{'hold' if a.hold else 'stop'} on {socket.gethostname().split('.')[0]}"[:200]
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):  # a legacy JWT key also goes in Authorization; an sb_secret_ key only in apikey
        headers["Authorization"] = f"Bearer {key}"
    url = (s.get("SUPABASE_URL") or DEFAULT_SUPABASE_URL).rstrip("/") + "/rest/v1/rpc/kb_planned_stop"
    try:
        req = urllib.request.Request(url, data=json.dumps(args).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            got = json.loads(r.read().decode() or "{}")
    except Exception as e:  # noqa: BLE001 - said, never fatal
        print(f"planned stop not recorded ({type(e).__name__}; migration 0057 applied?): the alarms will page",
              file=sys.stderr)
        return 1
    if a.action == "stop":
        print(f"planned stop recorded (until {args['p_until'] or 'cleared by start/unhold'})")
    else:
        print(f"planned stops cleared: {got.get('cleared', 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
