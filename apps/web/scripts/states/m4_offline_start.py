# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""M-4 (#1231): a cold start with no connection says "You seem to be offline. Nothing in the engine changed." with Try
again only (no Sign out), and opens Home by itself when the connection is back."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "M-4 offline cold start"
SEEN = "(() => { const c = document.querySelector('[data-state=offline]'); if (!c) return null; " \
       "return [c.innerText.replace(/\\s+/g, ' ').trim(), [...c.querySelectorAll('button')].map((b) => b.innerText.trim()), " \
       "document.documentElement.scrollWidth > innerWidth + 1]; })()"
# the device says it is offline until the check flips it (navigator.onLine is read-only; a getter on the prototype)
DEVICE = "window.__kbOnline = %s; Object.defineProperty(Navigator.prototype, 'onLine', { get: () => window.__kbOnline, configurable: true });"


def cut(inner, down: dict):
    """The mock, with the data API refused at the connection while down["on"] (one argument: Playwright passes the
    request too to a handler that takes two)."""
    def handler(route):
        if down["on"] and route.request.url.startswith(audit.SUPA + "/rest/"):
            return route.abort("internetdisconnected")
        return inner(route)
    return handler


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for how, device_online in [("data API unreachable", True), ("device offline", False)]:
        for w, h in [(320, 568), (393, 852)]:
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            ctx.add_init_script(mc.signed_in(now))
            ctx.add_init_script(DEVICE % ("true" if device_online else "false"))
            down = {"on": True}
            ctx.route("**/*", cut(mc.serve(mock_data.Mock("running", now), dist, now), down))
            pg = ctx.new_page()
            pg.goto(audit.APP + "/", wait_until="load")
            try:
                pg.wait_for_selector("[data-state=offline]", timeout=15000)
                got = pg.evaluate(SEEN)
            except Exception:
                got = [pg.evaluate("document.body.innerText.slice(0, 160)")]
            print(f"  {how} {w}: {got}")
            if not got or len(got) < 3 or "You seem to be offline. Nothing in the engine changed." not in got[0] or got[1] != ["Try again"] or got[2]:
                fails.append(f"M-4 {how} at {w} px: {got}")
                ctx.close()
                continue
            # the connection comes back: no tap, Home opens
            down["on"] = False
            pg.evaluate("() => { window.__kbOnline = true; window.dispatchEvent(new Event('online')); }")
            try:
                pg.wait_for_selector("main > *", timeout=10000)
                back = True
            except Exception:
                back = False
            print(f"  {how} {w}: back online, Home opened by itself: {back}")
            if not back:
                fails.append(f"M-4 {how} at {w} px: Home did not open by itself on the online event")
            ctx.close()
