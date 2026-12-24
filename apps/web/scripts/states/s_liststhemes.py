# ruff: noqa: E501  (state sentences in strings run past 120)
"""Themes in Rules > Stock lists (owner, 14 Dec 2026; redesigned #1943), on the mock, at 393, 360 and 1440 px, in dark and
light. The flow: three themes > their stocks checked > "Save as a list". Then a tap opens the theme's sheet, the arrows go
on, "Add to my pick", and the save bar. The rule builder takes such a list in its first step (b25_rule_builder.py). Fails on a thrown page, a page that scrolls sideways, a missing sentence, a target under 44 px or a lost save."""
from __future__ import annotations

import copy
import json
import pathlib

import mobile_check as mc

from states.b25_rule_builder import RulesMock, look, page

THEMES = json.loads((pathlib.Path(__file__).resolve().parents[2] / "src/data/themes.json").read_text())

NAME = "My lists and Themes (Rules)"
WIDTHS = [(393, 852), (360, 740), (1440, 900)]


class ListsMock(RulesMock):
    """RulesMock plus a store of the owner's lists (kb_ticker_lists, kb_save_ticker_list) that kb_rules lists by id."""

    def __init__(self, now):
        super().__init__(now)
        self.lists = copy.deepcopy(mc.mock_data.Mock("running", now).rpc("kb_ticker_lists", {})["lists"])
        self.saves = []

    def ids(self):
        return [{"id": 3 + i, "name": lst["name"], "size": len(lst["symbols"])} for i, lst in enumerate(self.lists)]

    def rpc(self, fn, a):
        if fn == "kb_ticker_lists":
            return {"max_tickers": 40, "max_lists": 20, "min_only": 5, "lists": self.lists}
        if fn == "kb_save_ticker_list":
            name, syms = a.get("p_name"), a.get("p_symbols") or []
            self.saves.append((name, syms))
            row = {"name": name, "updated_at": "2026-12-14T18:00:00Z",
                   "symbols": [{"symbol": s, "status": "accepted", "in_catalogue": True, "reason": None, "etf": None, "name": None} for s in syms]}
            self.lists = [x for x in self.lists if x["name"] != name] + [row]
            return {"ok": True, "name": name, "symbols": syms}
        if fn == "kb_check_ticker":
            s = a.get("p_symbol")
            return {"symbol": s, "status": "accepted", "reason": None, "etf": None, "in_catalogue": True, "name": None}
        if fn == "kb_history_status":
            return []
        got = super().rpc(fn, a)
        if fn == "kb_rules" and isinstance(got, dict):
            got["lists"] = self.ids()
        return got


def themed(browser, dist, w, h, scheme, path):
    m = ListsMock(mc.CLOSED)
    ctx, pg = page(browser, dist, m, w, h, path)
    pg.evaluate(f"localStorage.setItem('kb-theme', '{scheme}')")
    pg.reload(wait_until="load")
    pg.wait_for_selector("h1.page-title", timeout=30000)
    pg.wait_for_timeout(600)
    return m, ctx, pg


SMALL = """() => [...document.querySelectorAll('.lists-card button, .lists-card input, .themes-pick button, .sheet button')]
  .map((e) => [e, e.getBoundingClientRect()]).filter(([, r]) => r.width && (r.width < 43.5 || r.height < 43.5))
  .map(([e, r]) => (e.getAttribute('aria-label') || e.textContent).slice(0, 30) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height))"""
NM = "Theme: Semiconductors + 2 more"


def pick(pg, sel):
    """Tap a card as a thumb does: scrolled into the free part of the screen, between the header and the save bar."""
    pg.locator(sel).evaluate("(e) => window.scrollBy(0, e.getBoundingClientRect().top - 190)")
    pg.wait_for_timeout(150)
    pg.locator(sel).click(timeout=8000)


def targets(pg, what, fails):
    small = pg.evaluate(SMALL)
    if small:
        fails.append(f"{what}: targets under 44 px: {small[:4]}")


def run(browser, dist, fails: list[str]) -> None:
    for w, h in WIDTHS:
        for scheme in ("dark", "light"):
            tag, at = scheme, f"lists @{w} {scheme}"
            # --- the Themes tab: three themes > checked > save; then the list in the editor
            m, ctx, pg = themed(browser, dist, w, h, scheme, "/rule/lists?themes=1")
            if pg.evaluate("document.documentElement.dataset.theme") != scheme:
                fails.append(f"{at}: the page is not in {scheme}")
            for key in ("semiconductors", "big_tech", "financials"):
                pick(pg, f"#sl-th-{key}")
                pg.wait_for_timeout(500)
                pg.get_by_role("button", name="Add to my pick").click()
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(400)
            pg.wait_for_timeout(1500)
            n = len(dict.fromkeys(s for k in ("semiconductors", "big_tech", "financials") for s in THEMES[k]["symbols"]))
            look(pg, f"lt_themes_three_{tag}", w, fails, must=(f"Saves {n} checked stocks", "Save as a list"))
            pg.get_by_role("button", name="Save as a list").click()
            pg.wait_for_timeout(2500)
            if not m.saves or m.saves[-1][0] != NM or len(m.saves[-1][1]) != n:
                fails.append(f"{at}: the theme list was not saved with its {n} stocks ({m.saves})")
            ctx.close()

            # --- the Themes tab: the sheet, its arrows, a sector over 40 stocks, add, save
            m, ctx, pg = themed(browser, dist, w, h, scheme, "/rule/lists?themes=1")
            look(pg, f"lt_themes_{tag}", w, fails, must=("Themes", "Sectors of the S&P 500", "Tap one to see its stocks"))
            pick(pg, "#sl-th-sector-XLK")
            pg.wait_for_timeout(700)
            look(pg, f"lt_sheet_big_{tag}", w, fails, must=("more than a list holds (40)",), blue=False)
            if pg.get_by_role("button", name="Add to my pick").is_enabled():
                fails.append(f"{at}: a sector over 40 stocks can be added to the pick")
            pg.get_by_role("button", name="Done").click()
            pg.wait_for_timeout(500)
            pick(pg, "#sl-th-big_tech")
            pg.wait_for_timeout(700)
            pg.get_by_role("button", name="Next theme").click()
            pg.get_by_role("button", name="Previous theme").click()
            pg.wait_for_timeout(500)
            look(pg, f"lt_sheet_{tag}", w, fails, must=("Big Tech", "7 stocks", "3 of 22"), blue=False)
            targets(pg, at, fails)
            pg.get_by_role("button", name="Add to my pick").click()
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(1500)
            look(pg, f"lt_themes_picked_{tag}", w, fails, must=("Saves 7 checked stocks as “Theme: Big Tech”",))
            ctx.close()
