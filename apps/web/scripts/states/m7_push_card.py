# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""M-7 (#1233): Settings' Notifications card (Settings > This device since S7-26), before the database update of migration 0074 (the check's mock has no
kb_notify_status, or no sender key yet), says it is not set up yet (or almost ready) and offers no switch; at 320 and 393 px it fits."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "M-7 push card"
CARD = "(() => { const c = document.querySelector('[data-state=push]'); if (!c) return null; const b = c.getBoundingClientRect(); " \
       "return [c.innerText.replace(/\\s+/g, ' '), c.querySelectorAll('button').length, b.right <= innerWidth + 1, document.documentElement.scrollWidth > innerWidth + 1]; })()"


def run(browser, dist, fails: list[str]) -> None:
    now = mc.CLOSED
    for w, h in [(320, 568), (393, 852)]:
        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, service_workers="allow")
        ctx.add_init_script(mc.signed_in(now))
        ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/settings?s=device", wait_until="load")
        try:
            pg.wait_for_selector("[data-state=push]", timeout=10000)
            pg.wait_for_function("!document.querySelector('[data-state=push]').innerText.includes('Checking…')", timeout=10000)
            got = pg.evaluate(CARD)
        except Exception as e:
            got = None
            print("  ", str(e)[:300])
        print(f"  {w}: {got}")
        if not got or not ("Not set up yet" in got[0] or "Almost ready" in got[0]) or got[1] != 0 or not got[2] or got[3]:
            fails.append(f"M-7 at {w} px: the Notifications card {got}")
        ctx.close()
