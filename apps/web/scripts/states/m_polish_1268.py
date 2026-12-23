# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""#1268 (audit 4, area M polish): M-6, a phone sideways (852x393) scrolls the header away instead of keeping 175 px
of it; M-10, every select is at least 16 px on a touch screen (no iOS zoom
on focus): Portfolio's sort menu (#2023), the statement's month in its sheet on Results (#2011; /report leads there), and
whatever Settings has. A tab page built ahead is in the document too (#1998), so its selects are measured on every page."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

from states.b2_tracking_statement import Mock as WithStatement  # the mock alone has no monthly statement

NAME = "#1268 mobile polish"
SELECTS = "[...document.querySelectorAll('select')].map((s) => parseFloat(getComputedStyle(s).fontSize))"


def run(browser, dist, fails: list[str]) -> None:
    now = mc.CLOSED
    ctx = mc.context(browser, now, viewport={"width": 852, "height": 393}, is_mobile=True, has_touch=True)
    ctx.add_init_script(mc.signed_in(now))
    ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
    pg = ctx.new_page()
    pg.goto(audit.APP + "/", wait_until="load")
    pg.wait_for_selector("main > *", timeout=10000)
    pg.wait_for_timeout(1200)
    pg.evaluate("window.scrollTo(0, 600)")
    pg.wait_for_timeout(300)
    bottom = pg.evaluate("Math.round(document.querySelector('header.top').getBoundingClientRect().bottom)")
    print(f"  M-6 852x393, scrolled 600 px: header bottom at {bottom} px")
    if bottom > 0:
        fails.append(f"M-6: at 852x393 the header still covers {bottom} px after scrolling")
    ctx.close()
    for path, shown in [("/settings", None), ("/report", "[role=dialog] select"), ("/positions", "main select")]:
        ctx = mc.context(browser, now, viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(now))
        ctx.route("**/*", mc.serve(WithStatement("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + path, wait_until="load")
        pg.wait_for_selector("main > *", timeout=10000)
        pg.wait_for_timeout(1500)
        if path == "/report":
            pg.click("main button:has-text('See the statement')", timeout=8000)
            pg.wait_for_timeout(800)
        if shown and not pg.locator(shown).first.is_visible():
            fails.append(f"M-10: {path} shows no select to measure ({shown})")
        sizes = pg.evaluate(SELECTS)
        print(f"  M-10 {path}: select font sizes {sizes}")
        if any(s < 16 for s in sizes):
            fails.append(f"M-10: {path} has a select under 16 px: {sizes}")
        ctx.close()
