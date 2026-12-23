# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""W4-12 (#1226): the SPY line says it is price only, and with SPY's ex-dividend day (Fri 18 Dec 2026) in view Home's
chart carries the footnote (a line that opens to the full words), fitting at 320 and 393 px, closed and open."""
from __future__ import annotations

import datetime as dt

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "W4-12 SPY price only"
AFTER = dt.datetime(2026, 12, 21, 22, 30, tzinfo=dt.UTC)  # Mon 21 Dec, after the close: 18 Dec is in the last week
NOTE = "(() => { const n = document.querySelector('[data-note=spy-dividend]'); if (!n) return null; const b = n.getBoundingClientRect(); " \
       "return [n.innerText, b.right <= innerWidth + 1, document.documentElement.scrollWidth > innerWidth + 1]; })()"


def run(browser, dist, fails: list[str]) -> None:
    for w, h in [(320, 568), (393, 852)]:
        ctx = mc.context(browser, AFTER, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(AFTER))
        ctx.route("**/*", mc.serve(mock_data.Mock("running", AFTER), dist, AFTER))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        try:
            pg.wait_for_selector(".chart-legend", timeout=10000)
            pg.wait_for_timeout(600)
            closed = pg.evaluate(NOTE)
            pg.click("[data-note=spy-dividend] summary")
            note = pg.evaluate(NOTE)
            tip = pg.evaluate("[...document.querySelectorAll('.chart-legend span[title]')].map((s) => s.title).find((t) => t.includes('price only')) || null")
        except Exception as e:
            closed, note, tip = None, None, str(e)[:80]
        said = pg.evaluate("[...document.querySelectorAll('.chart-legend')].filter((e) => e.checkVisibility()).map((e) => e.textContent).join(' ')")
        print(f"  {w}: tip={tip!r} closed={closed} open={note}")
        if "price only" not in said:
            fails.append(f"W4-12 at {w} px: the SPY line does not say it is price only to a screen reader: {said!r}")
        if not tip or not note or not closed or "SPY paid a dividend in this view" not in closed[0] or not closed[1] or closed[2] or "SPY went ex-dividend on" not in note[0] or not note[1] or note[2]:
            fails.append(f"W4-12 at {w} px: tip {tip!r}, footnote {note}")
        ctx.close()
