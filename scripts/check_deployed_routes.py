#!/usr/bin/env python3
"""Audit 8, T8-6: asks the deployed dashboard's server routes one question each, without a session, and says which
answer is not the one expected. Run by .github/workflows/deployed-routes.yml after each production deployment.

    python3 scripts/check_deployed_routes.py [--base https://kaibot-zeta.vercel.app] [--report FILE]

On 22 Dec 2026 two routes crashed on every call in production while every test was green. Every question here is one
that the route refuses by itself (no session, no input), so nothing is read, sent or spent. Exit 0: every route
answered as expected; 1: one did not (asked three times); 2: the site did not let us ask (403 or 429 from its firewall,
or no connection at all), which is said and is no proof either way. Stdlib only."""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

BASE = "https://kaibot-zeta.vercel.app"  # docs/ops/notifications.md
# path: the status of a bare GET (apps/web/api/*.ts; tests/unit/test_deployed_routes_t8_6.py holds the two together)
ROUTES = {"/": 200, "/api/check-ticker": 405, "/api/csp-report": 405, "/api/extended": 401, "/api/intel": 200,
          "/api/logo-domain": 400, "/api/logo": 400, "/api/marks": 401, "/api/news": 401,
          "/api/summary?symbol=AAPL": 401}
REFUSED = (0, 403, 429)  # not an answer of the route


def ask(url: str, timeout: float = 20) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": "kaibot-route-check", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def check(base: str, ask: Callable[[str], int] = ask, sleep: Callable[[float], None] = time.sleep,
          tries: int = 3) -> tuple[int, list[str]]:
    lines, wrong, unseen = [], 0, 0
    for path, want in ROUTES.items():
        for n in range(tries):
            got = ask(base.rstrip("/") + path)
            if got == want:
                break
            if n + 1 < tries:
                sleep(20)
        state = "ok" if got == want else "not asked" if got in REFUSED else "WRONG"
        wrong += state == "WRONG"
        unseen += state == "not asked"
        tail = "" if state == "ok" else f", expected {want}"
        lines.append(f"- {state}: `{path}` answered {got or 'nothing'}{tail}")
    return (1 if wrong else 2 if unseen else 0), lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--report", help="also write the lines to this file")
    a = ap.parse_args(argv)
    code, lines = check(a.base)
    text = "\n".join([f"{a.base}: " + {0: "every route answers", 1: "a route is broken",
                                       2: "not every route could be asked"}[code], "", *lines]) + "\n"
    print(text, end="")
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
