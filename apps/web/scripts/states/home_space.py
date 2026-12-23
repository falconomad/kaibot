# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""Home's late cards (owner, 23 Dec 2026): a visit with less to say than the last one leaves no empty space (a block 400 px
tall last time, one card now), the news stands under the pot and above the chart, and the chart under it does not move
while the headlines change, one or two lines, with or without a tag."""
from __future__ import annotations

import datetime as dt

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "Home: no empty space, news at the top"
SCREENS = [(320, 568), (390, 844), (820, 1180), (1440, 900), (1920, 1080)]
BOXES = """() => { const y = (s) => { const e = document.querySelector(s); return e ? e.getBoundingClientRect() : null; };
  const news = y('.hl'), pot = y('.home-change'), chart = y('.home-chart');
  return { news: news && Math.round(news.top + scrollY), pot: Math.round(pot.bottom + scrollY), chart: Math.round(chart.top + scrollY), since: !!y('.since-card'),
    spare: [...document.querySelectorAll('[data-reserve]')].map((e) => [e.dataset.reserve, Math.round(e.getBoundingClientRect().height - e.firstElementChild.getBoundingClientRect().height)]) }; }"""


class NewsMock(mc.OwnerNotesMock):
    TEXTS = [("GILD", "Jefferies Adjusts Price Target on Gilead Sciences", []),
             ("GILD", "Gilead Sciences to Present at J.P. Morgan 2027 Healthcare Conference, With a Webcast of the Talk for Everyone on the Company's Site", ["analyst_up"])]

    def rpc(self, fn: str, a: dict):
        if fn == "kb_headlines":
            return {"items": [{"id": -i, "symbols": [s], "headline": t, "source": "alpaca_benzinga", "licence": "owner_only", "url": "https://example.com/a",
                     "tags": tags, "focus": True, "created_at": mock_data.iso(self.now - dt.timedelta(minutes=58))} for i, (s, t, tags) in enumerate(self.TEXTS)]}
        return super().rpc(fn, a)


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
            if not got["pot"] <= got["news"] < got["chart"]:
                fails.append(f"{NAME} at {where}: the news is not between the pot and the chart: {got}")
            if theme == "dark":  # the next headline: more lines and a tag
                pg.wait_for_function("() => document.querySelector('.hl-count')?.textContent.startsWith('2')", timeout=10000)
                chart = pg.evaluate(BOXES)["chart"]
                if abs(chart - got["chart"]) > 1:
                    fails.append(f"{NAME} at {where}: the chart moved from {got['chart']} to {chart} px with the next headline")
            ctx.close()
