# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""W4-07 (#1221): Positions > Closed with closed positions and no day-trade row shows no "No trades in this run yet"
and no "0 total" pager under them. W4-08 (#1223): a holding's sheet dates its "Sells when" readings."""
from __future__ import annotations

import mobile_check as mc
import stress_mock
from mobile_check import audit

NAME = "W4-07/W4-08 Positions"


class NoDayTrades(stress_mock.StressMock):
    def rpc(self, fn, a):
        if fn == "kb_trades":
            return {"total": 0, "rows": []}
        return super().rpc(fn, a)


def run(browser, dist, fails: list[str]) -> None:
    now = mc.CLOSED
    for w, h in [(320, 568), (393, 852)]:
        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(now))
        mock = NoDayTrades("running", now)
        ctx.route("**/*", mc.serve(mock, dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/positions", wait_until="load")
        try:
            pg.wait_for_selector("main .row", timeout=10000)
            pg.wait_for_timeout(800)
            pg.locator("main .row").first.click()
            pg.wait_for_selector("[role=dialog] [data-note=readings-as-of]", timeout=6000)
            asof = pg.evaluate("document.querySelector('[role=dialog] [data-note=readings-as-of]').innerText")
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(500)
        except Exception as e:
            asof = f"none ({str(e)[:60]})"
        try:
            pg.get_by_role("tab", name="Closed").click(timeout=4000)
        except Exception:
            pg.locator("button", has_text="Closed").first.click()
        pg.wait_for_timeout(1500)
        body = pg.evaluate("document.querySelector('main').innerText")
        closed_rows = body.count("held ")
        print(f"  {w}: as-of {asof!r}; closed rows {closed_rows}; empty-list line {'No trades in this run yet' in body}; pager {'0 total' in body}")
        if not asof.startswith("as of the decision after the close of"):
            fails.append(f"W4-08 at {w} px: the sheet's readings are not dated: {asof!r}")
        if closed_rows < 1 or "No trades in this run yet" in body or "0 total" in body:
            fails.append(f"W4-07 at {w} px: closed rows {closed_rows}, empty day-trade list shown under them")
        ctx.close()
