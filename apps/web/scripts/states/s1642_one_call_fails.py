# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""S7-1 (#1642, audit 7): one database call fails on a page; the page says so (with Try again) or shows the rest, and it
does not keep asking. Before the fix, Results with a failing kb_equity_series showed its skeleton for ever and called
kb_equity_series about 9 times a second (92 calls in 10 s). Each page here gets 8 s with one call answering HTTP 500 (a
statement timeout); a page may ask that call a few times (the app's own retry, a second reader), never more than 6."""
from __future__ import annotations

from collections import Counter

import mobile_check as mc
from mobile_check import audit

NAME = "S7-1 one call fails"
TIMEOUT = '{"code":"57014","message":"canceling statement due to statement timeout"}'
# (page, the call that fails)
CASES = [("/results", "kb_equity_series"), ("/", "kb_equity_series"), ("/rule", "kb_equity_series"), ("/positions", "kb_book")]
MOST = 6


def failing(fn: str, calls: Counter, base):
    """Answer `fn` with a statement timeout, count every database call, serve the rest from the mock."""
    def handler(route):
        url = route.request.url
        if "/rest/v1/rpc/" in url:
            name = url.split("/rest/v1/rpc/")[1].split("?")[0]
            calls[name] += 1
            if name == fn:
                return route.fulfill(status=500, content_type="application/json", body=TIMEOUT)
        return base(route)
    return handler


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for path, fn in CASES:
        ctx = mc.context(browser, now, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(now))
        calls: Counter = Counter()
        ctx.route("**/*", failing(fn, calls, mc.serve(mc.HonestMock("running", now), dist, now)))
        pg = ctx.new_page()
        pg.goto(audit.APP + path, wait_until="load")
        pg.wait_for_timeout(8000)
        skeleton = pg.locator('[aria-busy="true"]').count()
        alert = pg.locator('[role="alert"]').count()
        print(f"  {path} with {fn} failing: {calls[fn]} call(s) of it, {sum(calls.values())} in all, skeletons {skeleton}, alerts {alert}")
        if calls[fn] > MOST:
            fails.append(f"S7-1 {path}: {fn} was called {calls[fn]} times in 8 s while it failed (at most {MOST})")
        if path == "/results" and (alert == 0 or pg.get_by_role("button", name="Try again").count() == 0):
            fails.append(f"S7-1 {path}: no error with Try again while {fn} fails")
        ctx.close()
