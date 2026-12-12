# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""W4-14 (#1267): a trading day with no close is said under Home's chart (one session dropped from the mock's
record), fitting at 320 and 393 px."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "W4-14 dashboard polish"
NOTE = "(() => { const n = document.querySelector('[data-note=missing-session]'); if (!n) return null; const b = n.getBoundingClientRect(); " \
       "return [n.innerText, b.right <= innerWidth + 1, document.documentElement.scrollWidth > innerWidth + 1]; })()"


def without(v, session: str):
    """The answer with every row of `session` left out (lists of rows anywhere in it)."""
    if isinstance(v, list):
        return [without(x, session) for x in v if not (isinstance(x, dict) and str(x.get("session", ""))[:10] == session)]
    if isinstance(v, dict):
        return {k: without(x, session) for k, x in v.items()}
    return v


class Gap(mock_data.Mock):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.gone = str(self.days[5])

    def rpc(self, fn, args):
        return without(super().rpc(fn, args), self.gone)


def run(browser, dist, fails: list[str]) -> None:
    now = mc.CLOSED
    for w, h in [(320, 568), (393, 852)]:
        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(mc.signed_in(now))
        mock = Gap("running", now)
        ctx.route("**/*", mc.serve(mock, dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        try:
            pg.wait_for_selector("[data-note=missing-session]", timeout=10000)
            got = pg.evaluate(NOTE)
        except Exception:
            got = None
        print(f"  missing {mock.gone} at {w}: {got}")
        if not got or "No close in the record for" not in got[0] or not got[1] or got[2]:
            fails.append(f"W4-14 at {w} px: the missing-session note {got}")
        ctx.close()
