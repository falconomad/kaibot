# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""M-5 (#1232): with notices stacked (the mock's halt, experiment and earnings card, the market open so today's change
shows), the pot and today's change are on the first screen of 393x852 and 320x568, above the tab bar, and the notices
come after the pot."""
from __future__ import annotations

import mobile_check as mc
import stress_mock
from mobile_check import audit

NAME = "M-5 pot first"
WHERE = """() => { const tab = document.querySelector('nav.tabbar, .tabbar'); const fold = tab ? tab.getBoundingClientRect().top : innerHeight;
  const pot = document.querySelector('#pot-h'), ch = document.querySelector('.home-change'), st = document.querySelector('.status-rows');
  return { fold: Math.round(fold), pot: pot && Math.round(pot.getBoundingClientRect().top), change: ch && Math.round(ch.getBoundingClientRect().bottom),
    notices: st && Math.round(st.getBoundingClientRect().top) }; }"""


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for w, h in [(320, 568), (393, 852)]:
        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(now))
        ctx.route("**/*", mc.serve(stress_mock.StressMock("running", now, live=True), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("#pot-h", timeout=10000)
        pg.wait_for_timeout(1800)
        got = pg.evaluate(WHERE)
        print(f"  {w}x{h}: {got}")
        if got["pot"] is None or got["change"] is None or got["change"] > got["fold"] or (got["notices"] is not None and got["notices"] < got["pot"]):
            fails.append(f"M-5 at {w}x{h}: pot or today's change below the fold, or notices above the pot: {got}")
        ctx.close()
