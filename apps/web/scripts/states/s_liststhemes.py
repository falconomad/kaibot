# ruff: noqa: E501  (state sentences in strings run past 120)
"""My lists and Themes in Rules > Lists, and "A theme" in the rule builder (owner, 14 Dec 2026; redesigned #1943), on the
mock, at 393, 360 and 1440 px, in dark and light. The flow: the builder's field 1 "Picks from" > "A theme" > three themes
> their stocks checked > "Save as a list" > the rule picks from "Theme: ..." (by list_id) > "Edit it in My lists" opens
that list in the editor. Then the Themes tab: a tap opens the theme's sheet, the arrows go on, "Add to my pick", and the
save. Fails on a thrown page, a page that scrolls sideways, a missing sentence, a target under 44 px or a lost save."""
from __future__ import annotations

import copy
import json
import pathlib

import mobile_check as mc

from states.b25_rule_builder import RulesMock, look, page, still

THEMES = json.loads((pathlib.Path(__file__).resolve().parents[2] / "src/data/themes.json").read_text())

NAME = "My lists and Themes (Rules)"
WIDTHS = [(393, 852), (360, 740), (1440, 900)]


class ListsMock(RulesMock):
    """RulesMock plus a store of the owner's lists (kb_ticker_lists, kb_save_ticker_list) that kb_rules lists by id."""

    def __init__(self, now):
        super().__init__(now)
        self.lists = copy.deepcopy(mc.mock_data.Mock("running", now).rpc("kb_ticker_lists", {})["lists"])
        self.saves = []
        self.rule_saves = []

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
        if fn == "kb_rule_save":
            self.rule_saves.append(a.get("p_rule") or {})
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
            # --- the builder: field 1 > A theme > three themes > checked > save
            m, ctx, pg = themed(browser, dist, w, h, scheme, "/rule/rules/5")
            if pg.evaluate("document.documentElement.dataset.theme") != scheme:
                fails.append(f"{at}: the page is not in {scheme}")
            pg.get_by_role("radio", name="A theme").click()
            pg.wait_for_timeout(400)
            for key in ("semiconductors", "big_tech", "financials"):
                pick(pg, f"#rb-th-{key}")
            pg.wait_for_timeout(1500)
            n = len(dict.fromkeys(s for k in ("semiconductors", "big_tech", "financials") for s in THEMES[k]["symbols"]))
            look(pg, f"lt_builder_theme_{tag}", w, fails, must=("A theme", f"Stocks in {NM}", f"Saves {n} checked stocks", "Save as a list"))
            targets(pg, at, fails)
            # webfix16: a window crossing 760 px swaps the builder's layouts; the picked themes and the save survive it
            still(pg)
            pg.set_viewport_size({"width": 700 if w > 760 else 1000, "height": h})
            pg.wait_for_timeout(600)
            still(pg)
            pg.set_viewport_size({"width": w, "height": h})
            pg.wait_for_timeout(600)
            kept = pg.locator(".themes-pick button[aria-pressed='true']").count()
            if kept != 3:
                fails.append(f"{at}: crossing 760 px and back lost the picked themes ({kept} of 3 still picked)")
                ctx.close()
                continue
            pg.get_by_role("button", name="Save as a list").click()
            pg.wait_for_timeout(2500)
            look(pg, f"lt_builder_saved_{tag}", w, fails, must=(f"Saved as your list “{NM}”.",))
            if not m.saves or m.saves[-1][0] != NM or len(m.saves[-1][1]) != n:
                fails.append(f"{at}: the theme list was not saved with its {n} stocks ({m.saves})")
            lid = next((x["id"] for x in m.ids() if x["name"].startswith("Theme: ")), None)
            if not any((r.get("universe") or {}).get("list_id") == lid for r in m.rule_saves):
                fails.append(f"{at}: the rule was not saved with the theme list's id {lid} ({[r.get('universe') for r in m.rule_saves]})")
            pg.get_by_role("link", name="Edit it in My lists", exact=False).click()
            pg.wait_for_selector("#ml-name", timeout=30000)
            pg.wait_for_timeout(1200)
            look(pg, f"lt_lists_open_{tag}", w, fails, must=("My lists", f"{n} of 40 tickers", "Delete list", "Safety filters always on"))
            if pg.input_value("#ml-name") != NM:
                fails.append(f"{at}: My lists did not open the theme list ({pg.input_value('#ml-name')!r})")
            targets(pg, at, fails)

            # --- the Themes tab: the sheet, its arrows, a sector over 40 stocks, add, save
            pg.get_by_role("radio", name="Themes").click()
            pg.wait_for_timeout(500)
            look(pg, f"lt_themes_{tag}", w, fails, must=("Themes", "Sectors of the S&P 500", "Pick a sector, or one or more themes"))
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
