# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""W4-06 (#1220): Go / no-go says the run's sessions across releases beside the gate's count on the current code."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "W4-06 gate across releases"


def run(browser, dist, fails: list[str]) -> None:
    now = mc.CLOSED
    for w, h in [(320, 568), (393, 852)]:
        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(now))
        ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/gate", wait_until="load")
        try:
            pg.wait_for_selector("[data-note=gate-across]", timeout=10000)
            got = pg.evaluate("(() => { const e = document.querySelector('[data-note=gate-across]'); const b = e.getBoundingClientRect(); return [e.innerText, b.right <= innerWidth + 1, document.documentElement.scrollWidth > innerWidth + 1]; })()")
        except Exception:
            got = None
        print(f"  {w}: {got}")
        if not got or "code version" not in got[0] or not got[1] or got[2]:
            fails.append(f"W4-06 at {w} px: {got}")
        ctx.close()
