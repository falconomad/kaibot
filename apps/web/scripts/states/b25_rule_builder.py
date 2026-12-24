# ruff: noqa: E501  (state sentences and JavaScript in strings run past 120)
"""The single rule builder (23 Dec 2026, apps/web/src/profiles/builder) and the old rule cards' results (decision 25, #1341 #1342), at 393, 820
and 1440 px, on the mock: the Rules page with and without the rule storage, New rule, the twelve steps, the typed words, and R6 / R7.
Screenshots go to $SHOTS (default /tmp/bui_shots) for the eye; the check fails on a thrown page, sideways scrolling, a
missing state sentence, a small target or Back and Next out of view."""
from __future__ import annotations

import copy
import json
import os
import pathlib

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "B25 the rule builder and the old cards' results"
WIDTHS = [(393, 852), (820, 1180), (1440, 900)]
SHOTS = pathlib.Path(os.environ.get("SHOTS", "/tmp/bui_shots"))

F = {"universe": {"kind": "sp500"}, "signals": ["mom_12_1"], "holds": {"top": 30, "keep_until_rank": 54}, "cadence": {"every": "week", "day": "tue"},
     "filter": "none", "why": "Steady leaders keep leading for a few months."}
CHART = [{"date": f"20{16 + i // 12}-{i % 12 + 1:02d}-01", "rule": 100 * (1.006 ** i) * (0.97 if 40 < i < 52 else 1),
          "spy_same_exposure": 100 * (1.0055 ** i) * (0.95 if 40 < i < 50 else 1)} for i in range(96)]
# the planned result of #1392 section 3 (not final): only for drawing the states; the runner does not exist yet
RES = {"verdict": "did_not_pass", "marks": {"s1_after_costs": True, "s2_doubled_costs": True, "s3_chance": None, "s4_luck": False, "s5_point_in_time": False},
       "after_costs_vs_spy": 1.1, "doubled_costs_vs_spy": 0.2, "luck_range": [-2.0, 4.1],
       "power_line": {"could_detect_pts": 3.0, "shows_pts": 1.1}, "exposure_pct": 82, "window": {"from": "2016-01-01", "to": "2025-06-30"},
       "deepest_fall": 18, "spy_deepest_fall": 24, "trades_week": 6, "idea_no_user": 2, "idea_no_programme": 31, "pass_mark_now": "2.4%",
       "holdout": {"kept_unseen_from": "2025-07-01", "final_check_used": False}, "chart": CHART}
MENU = {"signals": [{"key": k, "label": lbl, "text": t} for k, lbl, t in [
    ("trend_90", "Steady 90-day rise", "The strongest, steadiest rise over the last 90 trading days."),
    ("mom_12_1", "Strongest 12-month trend", "Rose the most over the past year, not counting the last month."),
    ("mom_6_1", "Strongest 6-month trend", "Rose the most over the past six months, not counting the last month."),
    ("near_high", "Nearest its 52-week high", "Closest to the highest price of the past year."),
    ("above_avg_100", "Furthest above its 100-day average", "Furthest above the average price of the last 100 trading days."),
    ("calm", "Calmest", "The smallest daily ups and downs.")]],
    "signals_max": 2, "holds": {"top_min": 5, "top_max": 30, "keep_until_rank_max": 100}}


def rule(i, name, state, test=None, result=None):
    """A Rule object of migration 0073 (#1341), with `result` in #1392's planned shape where a state needs one."""
    return {"id": i, "name": name, "state": state, "parent_id": None, "fields": copy.deepcopy(F),
            "created_at": "2026-12-12T19:00:00Z", "updated_at": "2026-12-12T19:00:00Z",
            "frozen_at": None if state == "draft" else "2026-12-12T20:00:00Z", "retired_at": None,
            "readback": None, "plan_sha256": "a" * 64 if state == "draft" else None, "prereg_sha256": None if state == "draft" else "c" * 64,
            "blocked_by": [], "can_freeze": state == "draft", "test": test, "result": result}


SEED = [
    rule(1, "12-month trend, weekly", "frozen", {"state": "queued", "idea_no": 1}),
    rule(2, "Quality dip, weekly", "tested", {"state": "done", "idea_no": 2}, RES),
    rule(3, "Calm leaders, monthly", "tested", {"state": "done", "idea_no": 3},
         {**RES, "verdict": "passed", "marks": dict.fromkeys(RES["marks"], True), "after_costs_vs_spy": 4.6, "doubled_costs_vs_spy": 3.1, "luck_range": [0.8, 8.2], "power_line": {"could_detect_pts": 3.0, "shows_pts": 4.6}}),
    rule(4, "52-week highs", "frozen", {"state": "could_not_run", "idea_no": 4}, {"missing": "ten years of prices for 3 stocks of your list (CRWV, NBIS, SMCI)"}),
    rule(5, "Low-volatility leaders", "draft"),
    rule(6, "Old idea", "retired", {"state": "done", "idea_no": 6}),
]


def field(key, group, kind, default, **kw):
    return {"key": key, "group": group, "type": kind, "label": key, "help": "", "warning": None, "options": None, "min": None, "max": None, "step": None,
            "unit": None, "off_ok": False, "is_net": False, "default": default, "by_level": False, "kinds": ["custom"], "live": True, "main_run_only": False, **kw}


# enough of kb_profile_capabilities for the steps; the settings left out here are drawn closed ("arrives with the next release")
FIELDS = [
    field("level", "level", "enum", "balanced", options=["conservative", "balanced", "aggressive"]),
    field("universe", "stocks", "enum", "sp500", options=["sp500", "sectors", "list", "picked"]),
    field("universe_sectors", "stocks", "sectors", [], options=["XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"]),
    field("universe_exclude", "stocks", "symbols", [], min=0, max=100),
    field("rule", "algorithm", "enum", "trend_momentum", options=["trend_momentum", "mom_12_1_band"]),
    field("max_names", "algorithm", "int", 30, min=1, max=50, step=1, unit="names"),
    field("max_exposure_pct", "limits", "number", 60, min=0, max=100, step=1, unit="%"),
    field("max_name_pct", "limits", "number", 15, min=1, max=100, step=1, unit="%", off_ok=True, is_net=True),
    field("stop_loss_pct", "sell", "number", None, min=1, max=50, step=0.5, unit="%", off_ok=True),
    field("net_watchdog", "nets", "bool", True, off_ok=True, is_net=True, main_run_only=True),
]
CAPS = {"version": 1, "kinds": [{"kind": "custom", "order": 4, "title": "Custom", "blurb": "", "editable": [f["key"] for f in FIELDS]}], "fields": FIELDS,
        "always_on": []}
TITLES = ["Which stocks?", "How it ranks", "What must be true?", "When the market is weak", "How it buys", "How much it buys", "Stop loss",
          "Take profit and selling", "Loss limits", "Safety nets", "Test it first", "Review and save"]


class RulesMock(mock_data.Mock):
    """kb_rule* of migration 0073 answered from a store; `missing=True` answers them as functions that do not exist."""

    def __init__(self, now, missing=False, left=2, rules=None):
        super().__init__("running", now)
        self.missing, self.left = missing, left
        self.rules = copy.deepcopy(SEED if rules is None else rules)

    def budget(self):
        return {"limit": 3, "used": 3 - self.left, "left": self.left, "month": "2026-11", "resets_on": "2027-01-01"}

    def find(self, rid):
        return next((r for r in self.rules if str(r["id"]) == str(rid)), None)

    def rpc(self, fn, a):
        if fn == "kb_rules":
            for r in self.rules:
                if r["state"] == "draft" and self.left <= 0:
                    r["blocked_by"], r["can_freeze"] = [{"code": "budget_used_up", "resets_on": "2027-01-01"}], False
            return {"rules": self.rules, "budget": self.budget(), "menu": MENU, "lists": [{"id": 3, "name": "AI infrastructure", "size": 7},
                                                                                         {"id": 4, "name": "Dividend payers", "size": 5}], "max_rules": 50}
        if fn == "kb_rule_result":
            r = self.find(a.get("p_id"))
            if r is None:
                return None
            return {"rule": r, "plan_text": "# Written test plan\n\nHypothesis: " + str(r["fields"].get("why")) if r["state"] == "draft" else None,
                    "prereg_text": None if r["state"] == "draft" else "# Written test plan (frozen)", "request": r["test"], "result": r["result"],
                    "result_note": None}
        if fn == "kb_profile_capabilities":
            return CAPS
        if fn == "kb_profile_list":
            return []
        return super().rpc(fn, a)


def serve(mock, dist, now):
    inner = mc.serve(mock, dist, now)

    def handler(route):
        url = route.request.url
        if url.startswith(audit.SUPA) and "/rest/v1/rpc/kb_rule" in url and mock.missing:
            return route.fulfill(status=404, content_type="application/json",
                                 body=json.dumps({"code": "PGRST202", "message": "Could not find the function", "details": None, "hint": None}))
        return inner(route)
    return handler


def blue_count(pg) -> int:
    """Elements filled or bordered with the primary blue that are not the primary action (design system: blue only for
    the one primary action, links and focus). A tab page built ahead and kept out of sight (#1998, components/KeptPages.tsx)
    is in the document but not on the screen: only what is drawn counts."""
    return pg.evaluate("""() => {
      const sea = getComputedStyle(document.documentElement).getPropertyValue('--sea').trim();
      const probe = document.createElement('i'); probe.style.color = sea; document.body.appendChild(probe);
      const blue = getComputedStyle(probe).color; probe.remove();
      return [...document.querySelectorAll('main *')].filter((e) => {
        if (!e.checkVisibility()) return false;
        const s = getComputedStyle(e);
        if (e.matches('.primary, .primary *, svg *, .bar i, .sw, .chart-point, .rules-key, .rv-dots i')) return false;  // chart colours: the pot's bar, line, key and end point; the tests left are figures
        return s.backgroundColor === blue || (s.borderTopColor === blue && s.borderTopWidth !== '0px' && s.borderTopStyle !== 'none');
      }).length; }""")


# These checks resize the window (full-page pictures, the 760 px crossing), and a draft saves by itself at any moment: a page
# transition caught by a resize is aborted by the browser ("Viewport size changed", an uncaught error of its own). So they
# run as a browser without view transitions, which the app supports; the transitions have tests of their own.
NO_VT = "delete Document.prototype.startViewTransition"


def page(browser, dist, mock, w, h, path):
    ctx = mc.context(browser, mc.CLOSED, viewport={"width": w, "height": h}, is_mobile=w < 761, has_touch=w < 761)
    ctx.add_init_script(mc.signed_in(mc.CLOSED))
    ctx.add_init_script(NO_VT)
    ctx.route("**/*", serve(mock, dist, mc.CLOSED))
    pg = ctx.new_page()
    pg.goto(audit.APP + path, wait_until="load")
    # the page's own title, then its data (the workspace is shared: a fixed wait alone was too short under load)
    pg.wait_for_selector("h1.page-title", timeout=30000)
    pg.wait_for_load_state("networkidle", timeout=30000)
    pg.wait_for_timeout(800)
    return ctx, pg


def look(pg, name, w, fails, must=(), never=(), blue=True):
    SHOTS.mkdir(parents=True, exist_ok=True)
    body = pg.evaluate("document.body.innerText")
    body = body.replace('Run:', '')  # the header's run switcher says 'Run: Main run' to screen readers (#1915); the builder itself still offers no 'Run'
    # sideways scrolling caused by these screens: anything in the page area (or a sheet) past the viewport's right edge.
    # The shell's fixed tab bar is measured by mobile_check; under this workspace's load it read 9 px wide for a moment.
    OVER = """() => { const W = document.documentElement.clientWidth;
      return Math.max(0, ...[...document.querySelectorAll('main *, .sheet *')].map((e) => Math.round(e.getBoundingClientRect().right - W))); }"""
    over = pg.evaluate(OVER)
    if over > 1:  # measured again once anything moving has settled, with the culprit named
        pg.wait_for_timeout(1500)
        over = pg.evaluate(OVER)
        wide = pg.evaluate("""() => { const W = document.documentElement.clientWidth;
          return [...document.querySelectorAll('main *, .sheet *')].filter((e) => e.getBoundingClientRect().right > W + 1).slice(0, 3)
            .map((e) => e.tagName + '.' + String(e.className).slice(0, 40)); }""")
        if over > 1:
            fails.append(f"{name} @{w}: scrolls sideways by {over}px ({wide})")
    for m in must:
        if m not in body:
            fails.append(f"{name} @{w}: missing {m!r}")
    for n in never:
        if n in body:
            fails.append(f"{name} @{w}: shows {n!r}")
    caught = pg.evaluate(mc.BOUNDARY_JS)
    # the screenshot last: a full-page capture resizes the page for a moment
    pg.screenshot(path=str(SHOTS / f"{name}_{w}.png"), full_page=True)
    if caught:
        fails.append(f"{name} @{w}: error boundary {caught}")
    if blue:
        b = blue_count(pg)
        if b:
            fails.append(f"{name} @{w}: {b} blue element(s) besides the primary action")
    return body


SMALL = """() => [...document.querySelectorAll('main button, main input, .sheet button')]
  .map((e) => [e, e.getBoundingClientRect()]).filter(([e, r]) => r.width && (r.width < 43.5 || r.height < 43.5) && !['checkbox', 'radio'].includes(e.type))
  .map(([e, r]) => (e.getAttribute('aria-label') || e.textContent).slice(0, 30) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height))"""


def targets(pg, what, fails):
    small = pg.evaluate(SMALL)
    if small:
        fails.append(f"{what}: targets under 44 px: {small[:4]}")


UNDER = """() => { const e = document.activeElement, f = document.querySelector('.bld-foot');
  if (!e || !f || f.contains(e) || !e.closest('.bld')) return null;
  const r = e.getBoundingClientRect(), b = f.getBoundingClientRect();
  return r.top < b.bottom && r.bottom > b.top + 1 && r.height < b.top ? (e.getAttribute('aria-label') || e.textContent).slice(0, 30) + ' ' + Math.round(r.bottom - b.top) + 'px' : null; }"""


def keyboard(browser, dist, m, w, h, fails):
    """Tab through the longest steps: the control in focus is never under the bar with Back and Next."""
    for step in ("stocks", "size"):
        ctx, pg = page(browser, dist, m, w, h, f"/profiles/custom?d=k&s={step}")
        for _ in range(70):
            pg.keyboard.press("Tab")
            pg.wait_for_timeout(20)
            hidden = pg.evaluate(UNDER)
            if hidden:
                fails.append(f"keyboard, {step} @{w}: the control in focus is under the bar ({hidden})")
                break
        # and backwards, from the bar up through the list of steps beside the page (wide screens)
        pg.evaluate("window.scrollTo(0, 0)")
        pg.locator(".bld-foot button").first.focus()
        for _ in range(70):
            pg.keyboard.press("Shift+Tab")
            pg.wait_for_timeout(20)
            hidden = pg.evaluate(UNDER)
            if hidden:
                fails.append(f"keyboard backwards, {step} @{w}: the control in focus is under the bar ({hidden})")
                break
        ctx.close()


def steps(browser, dist, m, w, h, fails):
    """The twelve steps by Next: each has its title, its targets and Back and Next in view; then the typed words."""
    ctx, pg = page(browser, dist, m, w, h, "/profiles/custom")
    for i, title in enumerate(TITLES):
        look(pg, f"b_step{i + 1:02d}", w, fails, must=(title,), blue=False)
        targets(pg, f"b_step{i + 1:02d} @{w}", fails)
        box = pg.locator(".bld-foot").bounding_box()
        if box is None or box["y"] + box["height"] > h + 1:
            fails.append(f"b_step{i + 1:02d} @{w}: Back and Next are not in view ({box})")
        if title == "Stop loss":
            pg.get_by_role("switch", name="Stop loss").first.click()
            pg.wait_for_timeout(200)
            if "The stop loss sells it at about" not in pg.evaluate("document.body.innerText"):
                fails.append(f"b_step{i + 1:02d} @{w}: the picture does not say where it is sold")
        if title == "Safety nets":
            pg.get_by_role("switch").first.click()
        if i < 11:
            pg.locator(".bld-foot .primary").click()
            pg.wait_for_timeout(350)
    pg.get_by_role("button", name="Save rule").click()
    pg.wait_for_timeout(500)
    look(pg, "b_typed", w, fails, must=("Type turn off to confirm",), blue=False)
    ctx.close()
    if w < 761:
        ctx, pg = page(browser, dist, m, w, h, "/profiles/custom?d=x&s=all")
        look(pg, "b_all", w, fails, must=("All steps", "What to buy", "Protection"), blue=False)
        ctx.close()




def run(browser, dist, fails: list[str]) -> None:
    for w, h in WIDTHS:
        m = RulesMock(mc.CLOSED, missing=True)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules")
        look(pg, "r3_nostore", w, fails, must=("Trend momentum", "New rule", "None yet."))
        ctx.close()

        m = RulesMock(mc.CLOSED)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules")
        look(pg, "r3", w, fails, must=("My old rule cards", "Quality dip, weekly", "My stock lists", "AI infrastructure"))
        ctx.close()
        keyboard(browser, dist, m, w, h, fails)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/new")
        look(pg, "b_new", w, fails, must=("Say your idea in a sentence", "An empty rule"))
        targets(pg, f"b_new @{w}", fails)
        ctx.close()
        # an old card that was never tested opens as a new rule
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/5")
        look(pg, "b_card", w, fails, must=("Which stocks?",), blue=False)
        ctx.close()
        steps(browser, dist, m, w, h, fails)

        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/1")
        look(pg, "r6_queued", w, fails, must=("Waiting for its test", "can be retired once its result is in"), never=("Retire…",))
        ctx.close()
        for rid, nm, must in [("2", "r6_failed", ("Did not pass", "The five marks", "2 of 5 met", "not judged", "After costs", "If costs were double", "Could it be luck?", "Smallest edge it can see", "Deepest fall 18% (SPY 24%)")),
                              ("3", "r6_passed", ("Passed the first test", "5 of 5 met", "Run as a paper experiment…")),
                              ("4", "r6_could_not", ("The test could not run", "Missing: ten years of prices"))]:
            ctx, pg = page(browser, dist, m, w, h, f"/rule/rules/{rid}")
            look(pg, nm, w, fails, must=must)
            if rid == "2" and pg.locator(".rules-figure").count() != 4:
                fails.append(f"{nm} @{w}: {pg.locator('.rules-figure').count()} tiles, not four")
            ctx.close()

        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/3/experiment")
        look(pg, "r7", w, fails, must=("Start a paper experiment", "I confirm each of the first 4 weekly order lists", "On paper from Mon 23 Nov", "Request it", "Paper experiments are not switched on yet"))
        ctx.close()
