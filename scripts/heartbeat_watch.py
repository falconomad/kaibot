#!/usr/bin/env python3
"""The engine's heartbeat, watched from outside the engine's host (M20 9.5, #729; audit 3 10D.1, #852).

`scripts/healthcheck.py` pings from the machine the engine runs on: when that machine is off, asleep or offline, it
sends nothing and the check turns red only by its own silence. This script asks the question from anywhere else
(a scheduled GitHub Actions workflow, `.github/workflows/heartbeat-watch.yml`): is the engine alive? It calls one
narrow read, `public.kb_monitor_engine(key)` (migration 0057), with the project's publishable key and a monitor key
of its own: no service key. The answer is the liveness rule the dead-man uses too (`kaibot.engine_liveness`):
`alive`, `planned_stop` (a stop recorded by `service.sh stop|hold`: no page), or down: `stale` (heartbeat older than
180 s), `error` (fresh, but failing every pass for 180 s or more), `missing`. It pings a Healthchecks.io check of its
own: success while alive or stopped as planned, `/fail` with the reason while down. A run that cannot read the
answer pings `/fail` too (the watcher cannot vouch for the engine). Everything is configuration, read from the
environment or from the given env file:

    SUPABASE_URL                    the project (default: the engine's, kaibot.engine.config)
    SUPABASE_PUBLISHABLE_KEY        the publishable key (public: the dashboard ships it; default: the project's)
    HEARTBEAT_MONITOR_KEY              the monitor key; its sha256 must be registered (kaibot.monitor_key_add, 0057)
    HEALTHCHECKS_HEARTBEAT_URL      this watcher's own check (not the engine's HEALTHCHECKS_PING_URL); without it the
                                    run still reads and its exit code is the alarm (a red workflow run)
    HEARTBEAT_STALE_S               optional: also down when the heartbeat is older than this (the weekly synthetic
                                    alert sets 1)

    heartbeat_watch.py [--env-file FILE] [--dry-run]

One run, one ping. Exit 0 alive (or planned stop), 1 down, 2 unreadable or not configured. The keys and the URLs are
never printed; an unregistered key prints only its sha256, to register. Stdlib only, Python 3.9+.
Design: docs/ops/monitoring.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request

DEFAULT_SUPABASE_URL = "https://dosdkdlxejqynbgkjhup.supabase.co"  # public project URL (engine/config.py)
DEFAULT_PUBLISHABLE_KEY = "sb_publishable_njVLIcSSKlgIluj4tqfdvA_SHGEquED"  # public: the dashboard ships it
KEYS = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "HEARTBEAT_MONITOR_KEY", "HEALTHCHECKS_HEARTBEAT_URL",
        "HEARTBEAT_STALE_S")
DOWN = ("stale", "error", "missing")
TIMEOUT_S = 10


def settings(env_file: str | None) -> dict:
    """The keys above: the process environment first, then only those lines of the env file."""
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


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def read_liveness(base: str, publishable: str, key: str) -> dict:
    req = urllib.request.Request(f"{base.rstrip('/')}/rest/v1/rpc/kb_monitor_engine",
                                 data=json.dumps({"p_key": key}).encode(), method="POST",
                                 headers={"apikey": publishable, "Content-Type": "application/json",
                                          "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        got = json.loads(r.read().decode())
    if not isinstance(got, dict) or not got.get("ok"):
        raise PermissionError(f"the monitor key is not registered (sha256 {fingerprint(key)}: "
                              f"select kaibot.monitor_key_add('<that sha256>'); docs/ops/monitoring.md)")
    return got


def ping(url: str, fail: bool, msg: str) -> None:
    try:
        req = urllib.request.Request(url.rstrip("/") + ("/fail" if fail else ""), data=msg.encode()[:2000],
                                     method="POST")
        urllib.request.urlopen(req, timeout=TIMEOUT_S).close()
    except Exception as e:  # noqa: BLE001 - a ping that cannot go out is said, never raised
        print(f"ping not sent ({type(e).__name__})", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--env-file")
    ap.add_argument("--dry-run", action="store_true", help="say what would be pinged; send nothing")
    a = ap.parse_args(argv)
    s = settings(a.env_file)
    url = s.get("HEALTHCHECKS_HEARTBEAT_URL", "")
    if url and not url.startswith(("https://", "http://127.0.0.1:")):  # (the second: the tests' server)
        print("HEALTHCHECKS_HEARTBEAT_URL is not an https URL: it is not used", file=sys.stderr)
        url = ""
    limit = None
    if s.get("HEARTBEAT_STALE_S"):
        try:
            limit = float(s["HEARTBEAT_STALE_S"])
        except ValueError:
            print("HEARTBEAT_STALE_S is not a number: not used", file=sys.stderr)
    code, fail = 0, False
    try:
        key = s.get("HEARTBEAT_MONITOR_KEY", "")
        if not key:
            raise LookupError("no monitor key (HEARTBEAT_MONITOR_KEY)")
        got = read_liveness(s.get("SUPABASE_URL") or DEFAULT_SUPABASE_URL,
                            s.get("SUPABASE_PUBLISHABLE_KEY") or DEFAULT_PUBLISHABLE_KEY, key)
        verdict, msg = str(got.get("verdict")), str(got.get("msg") or "")
        age = got.get("age_s")
        if verdict not in DOWN and limit is not None and isinstance(age, (int, float)) and age > limit:
            verdict, msg = "stale", f"kaibot engine heartbeat {age:.0f} s old, limit {limit:.0f} s (HEARTBEAT_STALE_S)"
        if verdict in DOWN:
            code, fail = 1, True
        elif verdict not in ("alive", "planned_stop"):
            raise ValueError(f"unexpected verdict {verdict!r}")
        msg = f"kaibot heartbeat {verdict}: {msg}"
    except Exception as e:  # noqa: BLE001 - unreadable is an alarm: the watcher cannot vouch for the engine
        code, fail = 2, True
        msg = f"kaibot heartbeat unreadable: {type(e).__name__}: {str(e)[:300]}"
    print(msg, file=sys.stderr)
    if a.dry_run:
        print(f"dry run: would ping {'fail' if fail else 'success'}", file=sys.stderr)
    elif url:
        ping(url, fail, msg)
    else:
        print("HEALTHCHECKS_HEARTBEAT_URL is not set: no ping; the exit code is the alarm", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
