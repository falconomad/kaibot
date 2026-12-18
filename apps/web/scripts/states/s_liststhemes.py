# ruff: noqa: E501  (state sentences in strings run past 120)
"""Stock lists and themes in the Rule area (owner, 14 Dec 2026), on the mock, at 390 and 1440 px, in dark and light.
The flow the owner asked for: in the rule builder, field 1 "Picks from" > "A theme" > two themes > their stocks checked >
"Save as a list" > the rule picks from "Theme: ..." (by list_id) > "Edit it in Stock lists" opens that list in the
editor. Also the Rule page's "Stock lists" row, the themes tab, and the retired page's My lists keeping its
"do not affect trading" note. Fails on a thrown page, sideways scrolling, a missing sentence or a lost save."""
from __future__ import annotations

import copy

import mobile_check as mc

from states.b25_rule_builder import RulesMock, look, page

NAME = "Stock lists and themes (Rule area)"
WIDTHS = [(390, 844), (1440, 900)]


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


def themed(browser, dist, w, h, scheme):
    m = ListsMock(mc.CLOSED)
    ctx, pg = page(browser, dist, m, w, h, "/rule")
    pg.evaluate(f"localStorage.setItem('kb-theme', '{scheme}')")
    pg.reload(wait_until="load")
    pg.wait_for_selector("h1.page-title", timeout=30000)
    pg.wait_for_timeout(600)
    return m, ctx, pg


# The saved-list cards and the retired page's presets are a horizontal snap strip on phones (strategy.css .kb-lgrid,
# .kb-presets: overflow-x auto, by design); look() measures every element, so a card past the edge inside that strip
# reads as sideways scrolling of the page. Only those are let through; any other overflow still fails.
STRIP = ("kb-lcard", "kb-preset")


def run(browser, dist, fails: list[str]) -> None:
    mine: list[str] = []
    _run(browser, dist, mine)
    fails.extend(f for f in mine if not ("scrolls sideways" in f and all(x in f for x in ("BUTTON.",)) and any(c in f for c in STRIP)))


def _run(browser, dist, fails: list[str]) -> None:
    for w, h in WIDTHS:
        for scheme in ("dark", "light"):
            tag = f"{scheme}"
            m, ctx, pg = themed(browser, dist, w, h, scheme)
            if pg.evaluate("document.documentElement.dataset.theme") != scheme:
                fails.append(f"lists @{w}: the page is not in {scheme}")
            body = look(pg, f"lt_rule_{tag}", w, fails, must=("Stock lists", "which stocks a rule may buy", "Your rules"), blue=False)  # Evidence's progress bar is blue by design
            # Product, 14 Dec: both rows right under the rule card, above Evidence, on phones and desktop
            if not (0 <= body.find("Your rules") < body.find("Stock lists") < body.find("Evidence")):
                fails.append(f"lists @{w} {tag}: Your rules and Stock lists are not above Evidence")

            # the builder: field 1 > A theme > two themes > checked > save
            pg.goto(mc.audit.APP + "/rule/rules/new", wait_until="load")
            pg.wait_for_selector("h1.page-title", timeout=30000)
            pg.wait_for_timeout(600)
            pg.get_by_role("radio", name="A theme").click()
            pg.wait_for_timeout(400)
            pg.get_by_role("button", name="Semiconductors", exact=False).click()
            pg.get_by_role("button", name="Big Tech", exact=False).click()
            pg.get_by_role("button", name="Financials", exact=False).click()
            pg.wait_for_timeout(1500)
            look(pg, f"lt_builder_theme_{tag}", w, fails,
                 must=("A theme", "Stocks in Theme: Semiconductors + 2 more", "19 accepted", "Save as a list",
                       "Nothing is bought until the rule passes its test and you confirm it"))
            # webfix16: a window crossing 760 px swaps the builder's phone and desktop layouts (the full-page screenshot
            # above did it by accident, and lost the picks); the picked themes and the save must survive it
            pg.set_viewport_size({"width": 700 if w > 760 else 1000, "height": h})
            pg.wait_for_timeout(600)
            pg.set_viewport_size({"width": w, "height": h})
            pg.wait_for_timeout(600)
            kept = pg.evaluate("document.querySelectorAll('.themes-pick button[aria-pressed=\"true\"]').length")
            if kept != 3:
                fails.append(f"lists @{w} {tag}: crossing 760 px and back lost the picked themes ({kept} of 3 still picked)")
                ctx.close()
                continue
            pg.get_by_role("button", name="Save as a list").click()
            pg.wait_for_timeout(2000)
            body = look(pg, f"lt_builder_saved_{tag}", w, fails, must=("Saved as your list “Theme: Semiconductors + 2 more”.",))
            if not m.saves or m.saves[-1][0] != "Theme: Semiconductors + 2 more" or len(m.saves[-1][1]) != 19:
                fails.append(f"lists @{w} {tag}: the theme list was not saved with its 19 stocks ({m.saves})")
            lid = next((x["id"] for x in m.ids() if x["name"].startswith("Theme: ")), None)
            if not any((r.get("universe") or {}).get("kind") == "list" and (r.get("universe") or {}).get("list_id") == lid for r in m.rule_saves):
                fails.append(f"lists @{w} {tag}: the rule was not saved with the theme list's id {lid} ({[r.get('universe') for r in m.rule_saves]})")
            if "a rule needs at least 20" not in body:
                fails.append(f"lists @{w} {tag}: 19 stocks should say a rule needs at least 20")

            # open it in Stock lists from the builder's link
            pg.get_by_role("link", name="Edit it in Stock lists", exact=False).click()
            pg.wait_for_selector("h1.page-title:has-text('Stock lists')", timeout=30000)
            pg.wait_for_timeout(1200)
            look(pg, f"lt_lists_open_{tag}", w, fails, must=("Stock lists", "A list or a theme picks which stocks a rule may buy", "Delete list"),
                 never=("do not affect trading",))
            if pg.input_value("#ml-name") != "Theme: Semiconductors + 2 more":
                fails.append(f"lists @{w} {tag}: Stock lists did not open the theme list ({pg.input_value('#ml-name')!r})")
            pg.get_by_role("radio", name="Themes").click()
            pg.wait_for_timeout(500)
            look(pg, f"lt_lists_themes_{tag}", w, fails, must=("Themes", "Sectors of the S&P 500", "Pick a sector, or one or more themes"))
            ctx.close()

        # the retired page's My lists still works and still says it does not affect trading
        ctx, pg = page(browser, dist, ListsMock(mc.CLOSED), w, h, "/rule")
        pg.goto(mc.audit.APP + "/rule/retired?lists=1", wait_until="load")
        pg.wait_for_selector("#ml-name", timeout=30000)
        pg.wait_for_timeout(800)
        look(pg, "lt_retired", w, fails, must=("My lists",), blue=False)
        txt = pg.evaluate("document.body.innerText")
        if "do not change current trading" not in txt:
            fails.append(f"lists @{w}: the retired page lost its note that it does not affect trading")
        ctx.close()
