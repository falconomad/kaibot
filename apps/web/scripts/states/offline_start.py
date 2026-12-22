# ruff: noqa: E501
"""Opened without a connection, the app shows the last visit's figures with their time (P7-2, #1633), also when the session
is an hour old and cannot be renewed; Safety says it needs a connection; when it is back the live figures come."""
from __future__ import annotations

import json

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "offline: the start shows the last figures"
AWAY = "Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => window.__on === true });"


def cuttable(inner, cut: list[bool]):
    def handler(route):
        return route.abort("internetdisconnected") if cut[0] and "localhost:54321" in route.request.url else inner(route)
    return handler


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for old in (False, True):
        what = "session an hour old" if old else "fresh session"
        ctx = mc.context(browser, now, viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True)
        inner, cut = mc.serve(mock_data.Mock("running", now), dist, now), [False]
        ctx.route("**/*", cuttable(inner, cut))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.evaluate(mc.signed_in(now))
        pg.reload(wait_until="load")
        pg.locator("#main .hero").first.wait_for(timeout=15000)
        pg.wait_for_timeout(1500)
        pot = pg.locator("#main .hero").first.inner_text()
        if old:
            s = mock_data.session_blob(now) | {"expires_at": int(now.timestamp()) - 60}
            pg.evaluate("(s) => localStorage.setItem('sb-localhost-auth-token', s)", json.dumps(s))
        pg.close()
        cut[0] = True
        ctx.add_init_script(AWAY)
        for path in ("/", "/safety"):
            pg = ctx.new_page()
            pg.goto(audit.APP + path, wait_until="load")
            pg.wait_for_timeout(4000)
            text = pg.locator("body").inner_text()
            if path == "/":
                if pot not in text or "offline · as of" not in text:
                    fails.append(f"{what}: Home without a connection does not show {pot} with its time: {text[:160]!r}")
                cut[0] = False
                pg.evaluate("window.__on = true; window.dispatchEvent(new Event('online'))")
                if not old:  # the mock cannot renew a session, so only a fresh one goes on by itself here
                    pg.wait_for_timeout(4000)
                    if "offline · as of" in pg.locator("body").inner_text():
                        fails.append(f"{what}: the live figures did not come when the connection was back")
                cut[0] = True
            elif "This page needs a connection" not in text or "Pause buying" in text:
                fails.append(f"{what}: Safety without a connection: {text[:200]!r}")
            pg.close()
        ctx.close()
