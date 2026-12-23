# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""Home's late cards (owner, 23 Dec 2026): a visit with less to say than the last one leaves no empty space (a block 400 px
tall last time, one card now), the news stands at the top (beside the pot from 1,100 px, under it below that, above the
chart always), the chart does not move while the headlines change, one or two lines, with or without a tag, and the
"Next" line takes one line, uncut on a phone, and is not there while the engine is off."""
from __future__ import annotations

import datetime as dt

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "Home: no empty space, news at the top"
SCREENS = [(320, 568), (390, 844), (820, 1180), (1440, 900), (1920, 1080)]
BOXES = """() => { const y = (s) => { const e = document.querySelector(s); return e ? e.getBoundingClientRect() : null; };
  const news = y('.hl'), pot = y('.home-change'), chart = y('.home-chart');
  return { news: news && Math.round(news.top + scrollY), pot: Math.round(pot.bottom + scrollY), chart: Math.round(chart.top + scrollY), since: !!y('.since-card'),
    side: news && pot && news.left > pot.right, next: (() => { const e = document.querySelector('.home-next > span'); return e && [Math.round(e.getBoundingClientRect().height), e.scrollWidth > e.clientWidth]; })(),
    spare: [...document.querySelectorAll('[data-reserve]')].map((e) => [e.dataset.reserve, Math.round(e.getBoundingClientRect().height - e.firstElementChild.getBoundingClientRect().height)]) }; }"""


class NewsMock(mc.OwnerNotesMock):
    TEXTS = [("GILD", "Jefferies Adjusts Price Target on Gilead Sciences", []),
             ("GILD", "Gilead Sciences to Present at J.P. Morgan 2027 Healthcare Conference, With a Webcast of the Talk for Everyone on the Company's Site", ["analyst_up"])]

    def rpc(self, fn: str, a: dict):
        if fn == "kb_headlines":
            return {"items": [{"id": -i, "symbols": [s], "headline": t, "source": "alpaca_benzinga", "licence": "owner_only", "url": "https://example.com/a",
                     "tags": tags, "focus": True, "created_at": mock_data.iso(self.now - dt.timedelta(minutes=58))} for i, (s, t, tags) in enumerate(self.TEXTS)]}
        return super().rpc(fn, a)


class NextMock(mock_data.Mock):
    """The engine runs and its weekly orders went out: the next ones are a week away."""

    def heartbeat(self):
        rows = super().heartbeat()
        for r in rows:
            if r["process"] == "engine":
                r["detail"] = {"state": "trading", "trading_state": "active", "multi_day": {"rules": {"trend_momentum": {
                    "exit": "trend_exit", "standing": {"state": "met", "decided": "2026-11-10", "fill_session": "2026-11-11"}}}}}
        return rows


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    at = int((now - dt.timedelta(hours=8)).timestamp() * 1000)
    for w, h in SCREENS:
        for theme in ("dark", "light"):
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, color_scheme=theme)
            ctx.add_init_script(mc.signed_in(now))
            ctx.add_init_script(f"localStorage.setItem('kb.lastLook.1', JSON.stringify({{ at: {at} }}));"
                                f"for (const b of ['since', 'lines']) localStorage.setItem('kb.reserve.' + b + '.{w}', '400');")
            ctx.route("**/*", mc.serve(NewsMock("running", now), dist, now))
            pg = ctx.new_page()
            pg.goto(audit.APP + "/", wait_until="load")
            pg.wait_for_selector(".hl", timeout=10000)
            pg.wait_for_timeout(1500)
            got = pg.evaluate(BOXES)
            where = f"{w}x{h} {theme}"
            print(f"  {where}: {got}")
            if not got["since"] or any(px > 1 for _, px in got["spare"]):
                fails.append(f"{NAME} at {where}: empty space under a late card, or no card: {got}")
            if not got["news"] < got["chart"] or (not got["side"] if w >= 1100 else got["news"] < got["pot"]):
                fails.append(f"{NAME} at {where}: the news is not beside the pot, or not between it and the chart: {got}")
            if got["next"]:
                fails.append(f"{NAME} at {where}: a Next block with the engine off: {got}")
            if theme == "dark":  # the next headline: more lines and a tag
                pg.wait_for_function("() => document.querySelector('.hl-count')?.textContent.startsWith('2')", timeout=10000)
                chart = pg.evaluate(BOXES)["chart"]
                if abs(chart - got["chart"]) > 1:
                    fails.append(f"{NAME} at {where}: the chart moved from {got['chart']} to {chart} px with the next headline")
            ctx.close()
    for w, h in SCREENS:  # the engine runs: one line
        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, timezone_id="Europe/Berlin")
        ctx.add_init_script(mc.signed_in(now))
        ctx.route("**/*", mc.serve(NextMock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector(".home-next", timeout=10000)
        pg.wait_for_timeout(500)
        got = pg.evaluate(BOXES)["next"]
        print(f"  Next at {w}: {got} {pg.inner_text('.home-next')!r}")
        if got[0] > 26 or got[1]:
            fails.append(f"{NAME}: the Next line at {w} px takes two lines or is cut: {got}")
        ctx.close()
