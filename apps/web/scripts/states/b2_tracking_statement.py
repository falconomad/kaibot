# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""#1363 / #1291 "Against the test", #1290 "Download" on Results, and #1289 the review-date line on Home (lane bff2).

Results with a tracking report and a statement shows both blocks, without a report hides "Against the test"; at 320,
393 and 1440 px nothing sticks out. Home on Mon 25 Jan 2027 (6 days before the experiment's end date) shows the
review line under the experiment label, and on 22 Jan it does not."""
from __future__ import annotations

import datetime as dt
import os

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "bff2 tracking, statement, review line"
AT = dt.datetime(2026, 12, 14, 22, 30, tzinfo=dt.UTC)
SHOTS = os.environ.get("KB_STATE_SHOTS")  # a folder: screenshots for the PR, else none

TRACK = {"rule": "trend_momentum", "computed_at": "2026-12-11T00:00:00+00:00", "tolerance_bp": 10, "verdict": "not_judged",
         "reason": "8 of 20 sessions so far since the stock list changed.", "compared": 8, "newer_sessions": 1, "mean_abs_bp": 52.4,
         "sessions": [{"session": s, "live_ret": lv, "replay_ret": rp, "diff_bp": (lv - rp) * 1e4}
                      for s, lv, rp in [("2026-12-01", -0.0012, -0.0057), ("2026-12-03", 0.0064, -0.0017), ("2026-12-04", 0.0009, 0.0095),
                                        ("2026-12-07", -0.0024, -0.0011), ("2026-12-08", 0.0013, 0.0021), ("2026-12-09", -0.0057, -0.0049),
                                        ("2026-12-10", -0.0154, -0.0118), ("2026-12-11", -0.0051, -0.0044)]]}


def statement(month: str | None) -> dict:
    return {"month": "2026-12", "from": "2026-12-01", "to": "2026-12-31", "closed": False, "months": ["2026-12", "2026-11"], "sessions": 9,
            "first": "2026-12-01", "last": "2026-12-11", "start_usd": 95191.91, "end_usd": 93184.17, "deposits_usd": 0, "withdrawals_usd": 0,
            "pnl_usd": -2007.74, "realized_usd": 323.78, "dividends_usd": 0, "held_change_usd": -2331.52, "fees_usd": 0, "bought_usd": 81400.73,
            "sold_usd": 8729.21, "spy_ret": -0.031, "same_spy_ret": -0.024, "check": {"reconciles": True, "diff_usd": 0}, "breaks": [],
            "cash_check": {"diff_usd": -0.22}, "corporate_actions": [],
            "fills": [{"ts": "2026-12-04T20:50:00Z", "session": "2026-12-04", "symbol": "XOM", "side": "buy", "qty": 40, "px": 120.5, "value_usd": 4820}]}


class Mock(mock_data.Mock):
    def __init__(self, *a, track=True, ends_on="2027-01-31", **kw):
        super().__init__(*a, **kw)
        self.track, self.ends_on = track, ends_on

    def heartbeat(self):  # the experiment row with the review date (#1390)
        rows = super().heartbeat()
        for r in rows:
            for e in (r.get("detail") or {}).get("experiments", []):
                e["ends_on"] = self.ends_on
        return rows

    def rpc(self, fn, a):
        if fn == "kb_tracking":
            return TRACK if self.track else {"verdict": "no_data", "sessions": []}
        if fn == "kb_statement":
            return statement(a.get("p_month"))
        return super().rpc(fn, a)


FIT = "(() => [document.documentElement.scrollWidth > innerWidth + 1, [...document.querySelectorAll('section h2')].map((h) => h.innerText)])()"


def page(browser, at, mock, path, w, h):
    ctx = mc.context(browser, at, viewport={"width": w, "height": h}, is_mobile=w < 760, has_touch=w < 760)
    ctx.add_init_script(mc.signed_in(at))
    ctx.route("**/*", mc.serve(mock, mc.pathlib.Path(DIST), at))
    pg = ctx.new_page()
    pg.goto(audit.APP + path, wait_until="load")
    return ctx, pg


DIST = ""


def run(browser, dist, fails: list[str]) -> None:
    global DIST
    DIST = str(dist)
    for w, h in [(320, 568), (393, 852), (1440, 900)]:
        ctx, pg = page(browser, AT, Mock("running", AT), "/results", w, h)
        try:
            pg.wait_for_selector("#dl-h", timeout=15000)
            pg.wait_for_selector("#test-h", timeout=8000)
            pg.wait_for_timeout(800)
            over, heads = pg.evaluate(FIT)
            txt = pg.inner_text("body")
            if SHOTS:
                pg.locator(".res-test").screenshot(path=f"{SHOTS}/against_test_{w}.png")
                pg.locator(".res-dl").screenshot(path=f"{SHOTS}/download_{w}.png")
        except Exception as e:
            over, heads, txt = True, [], str(e)[:120]
        print(f"  results {w}: overflow={over} heads={heads}")
        if over or "Against the test" not in heads or "Download" not in heads or "Adds up to the ledger to the cent." not in txt \
                or "Not judged yet." not in txt:
            fails.append(f"bff2 results at {w} px: overflow {over}, heads {heads}, {txt[:120]!r}")
        ctx.close()
    # no report: the block is not there
    ctx, pg = page(browser, AT, Mock("running", AT, track=False), "/results", 393, 852)
    try:
        pg.wait_for_selector("#dl-h", timeout=15000)
        pg.wait_for_timeout(500)
        none = pg.locator("#test-h").count() == 0
    except Exception:
        none = False
    print(f"  results without a report: hidden={none}")
    if not none:
        fails.append("bff2: 'Against the test' shows without a report")
    ctx.close()
    # the review line on Home: from 7 Berlin days before 31 Jan, not 8 or more
    for at, want in [(dt.datetime(2027, 1, 25, 18, 0, tzinfo=dt.UTC), True), (dt.datetime(2027, 1, 22, 18, 0, tzinfo=dt.UTC), False)]:
        ctx, pg = page(browser, at, Mock("running", at), "/", 393, 852)
        try:
            pg.wait_for_function("document.body.innerText.includes('Experiment')", timeout=30000)
            pg.wait_for_timeout(500)
            line = pg.evaluate("document.querySelector('.status-review')?.innerText ?? null")
            over = pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
            if SHOTS and want:
                pg.locator(".status-rows").screenshot(path=f"{SHOTS}/home_review_393.png")
        except Exception as e:
            line, over = str(e)[:80], True
        print(f"  home {at.date()}: line={line!r}")
        if over or (want and (not line or "Your review is due." not in line)) or (not want and line):
            fails.append(f"bff2 home {at.date()}: line {line!r}, overflow {over}")
        ctx.close()
