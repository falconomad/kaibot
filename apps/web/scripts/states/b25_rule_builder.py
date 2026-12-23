# ruff: noqa: E501  (state sentences and JavaScript in strings run past 120)
"""Decision 25, the rule-card builder (#1341 #1342): every screen and state of R3 to R7 (R8 removed, N7-5 #1604) at 393, 820 and 1440 px, on the
mock. Two worlds: the storage functions missing (PGRST202, as on main until lane builder-store's migration is applied)
and present (a small stateful store of kb_rule* answers, shaped as posted on #1341). Screenshots go to $SHOTS (default
/tmp/bui_shots) for the eye; the check fails on a thrown page, sideways scrolling, a missing state sentence, a Run
button or a number about the future on the New rule screen, or a blue element other than the one primary action."""
from __future__ import annotations

import copy
import json
import os
import pathlib

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "B25 rule builder (R3-R7)"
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
        if fn == "kb_rule_save":
            body, r = a.get("p_rule") or {}, self.find(a.get("p_id"))
            if r is None or r["state"] != "draft":
                r = rule(len(self.rules) + 10, "", "draft")
                self.rules.append(r)
            r["name"] = body.get("name")
            r["fields"] = {k: body.get(k) for k in ("universe", "signals", "holds", "cadence", "filter", "why")}
            if body.get("universe", {}).get("kind") == "list":
                r["fields"]["universe"]["list_name"] = {3: "AI infrastructure", 4: "Dividend payers"}.get(body["universe"].get("list_id"))
            r["blocked_by"] = [] if body.get("why") else [{"code": "why_missing"}]
            r["can_freeze"] = not r["blocked_by"] and self.left > 0
            return {**r, "plan_text": "# Written test plan", "new_rule": False}
        if fn == "kb_rule_freeze":
            r = self.find(a.get("p_id"))
            self.left -= 1
            r.update({"state": "frozen", "frozen_at": "2026-12-12T21:00:00Z", "plan_sha256": None, "test": {"state": "queued", "idea_no": 7}})
            return {"rule": r, "request_id": 1, "state": "queued", "idea_no": 7, "prereg_sha256": "d" * 64, "budget": self.budget()}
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
        if (e.matches('.primary, .primary *, svg *, .rules-key, .rv-dots i')) return false;  // the chart's pot line is the chart colour; the tests left are figures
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


def steps(pg, w, fails):
    """#1943: each step's picture answers, with the pinned sentence and the step bar in view (phone)."""
    def said(sel):
        return pg.locator(sel).first.inner_text()
    pg.locator(".rb-wall button").nth(2).click()
    if " · " not in said(".rb-wallbox [role=status]"):
        fails.append(f"r4_step1 @{w}: a tile does not say its company and sector")
    for i in range(1, 6):
        pg.get_by_role("button", name="Next", exact=False).click()
        pg.wait_for_timeout(400)
        targets(pg, f"r4_step{i + 1} @{w}", fails)
        if i == 2:
            pg.locator(".rb-play button").click()
            pg.wait_for_timeout(1700)
            if "so it is" not in said(".rb-play [role=status]"):
                fails.append(f"r4_step3 @{w}: the slip says nothing")
        if i == 3:
            pg.get_by_role("radio", name="Monthly").click()
            pg.wait_for_timeout(300)
            if "it ranks and decides" not in said(".rb-moments"):
                fails.append(f"r4_step4 @{w}: monthly does not say when it decides")
            pg.get_by_role("radio", name="Weekly").click()
        if i == 4 and "Sample" not in said(".rb-scene"):
            fails.append(f"r4_step5 @{w}: the drawn market is not marked as a sample")
        box = pg.locator(".rules-stepbar").bounding_box()
        if box is None or box["y"] + box["height"] > pg.viewport_size["height"] + 1:
            fails.append(f"r4_step{i + 1} @{w}: Back and Next are not in view ({box})")


NO_FUTURE = ("Run", "trades a month", "trades/mo", "estimated", "a year")


def run(browser, dist, fails: list[str]) -> None:
    for w, h in WIDTHS:
        # --- storage missing (main today)
        m = RulesMock(mc.CLOSED, missing=True)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules")
        look(pg, "r3_nostore", w, fails, must=("Tests left this month", "Not available yet", "Rule storage is not ready yet", "Trend momentum", "No drafts yet"))
        ctx.close()
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/new")
        look(pg, "r4_new_nostore", w, fails, must=("New rule", "Picks from"), never=NO_FUTURE)
        if w >= 761:
            pg.get_by_role("button", name="Strongest 12-month trend").click()
            pg.fill("#rule-why", "Leaders keep leading.")
            pg.wait_for_timeout(1500)
            look(pg, "r4_saved_device", w, fails, must=("Draft saved on this device", "Locking needs the rule storage"), never=NO_FUTURE)
        ctx.close()

        # --- storage present
        m = RulesMock(mc.CLOSED)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules")
        look(pg, "r3", w, fails, must=("2 of 3 tests left", "Did not pass", "Passed on its own", "Not locked yet", "Waiting for its test"))
        pg.get_by_role("button", name="Why tests are limited").click()
        pg.wait_for_timeout(500)
        look(pg, "r3_why", w, fails, must=("every test raises the pass mark",), blue=False)
        ctx.close()

        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/5")
        look(pg, "r4_draft", w, fails, must=("Draft rule", "kaibo sets these" if w >= 761 else "Step 1 of 6"), never=NO_FUTURE)
        if w < 761:
            for i in range(5):
                look(pg, f"r4_step{i + 1}", w, fails, never=NO_FUTURE)
                pg.get_by_role("button", name="Next", exact=False).click()
                pg.wait_for_timeout(300)
            look(pg, "r4_step6", w, fails, must=("Your rule in words", "kaibo sets these", "Why should this work?"), never=NO_FUTURE)
            pg.get_by_role("button", name="Back").click()
            pg.get_by_role("button", name="Back").click()
            pg.get_by_role("button", name="Back").click()
            pg.get_by_role("button", name="Back").click()
            pg.get_by_role("button", name="Back").click()
            steps(pg, w, fails)
            pg.locator(".rules-dots button").first.click()
            pg.wait_for_timeout(400)
        # pick a list with a refused ticker: freezing is blocked with the reason
        pg.get_by_role("radio", name="One of my lists").click()
        pg.wait_for_timeout(800)
        pg.get_by_role("radio", name="AI infrastructure", exact=False).click()
        pg.wait_for_timeout(1500)
        if w < 761:
            for _ in range(5):
                pg.get_by_role("button", name="Next", exact=False).click()
            pg.wait_for_timeout(300)
        look(pg, "r4_list_refused", w, fails, must=("has a refused ticker",) if w < 761 else ("Refused", "has a refused ticker"), never=NO_FUTURE)
        ctx.close()

        # freeze: R5 sheet -> R6 queued (a fresh store: the step above saved draft 5 with the refused list)
        m = RulesMock(mc.CLOSED)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/5")
        if w < 761:
            for _ in range(5):
                pg.get_by_role("button", name="Next", exact=False).click()
            pg.wait_for_timeout(300)
        pg.get_by_role("button", name="Lock and test…").click()
        pg.wait_for_timeout(600)
        look(pg, "r5_sheet", w, fails, must=("Lock this rule and test it?", "cannot be edited", "This uses 1 of my 3 tests this month (2 left)", "your idea number 7"), blue=False)
        for cb in pg.locator(".rules-ticks input").all():
            cb.check()
        look(pg, "r5_ticked", w, fails, blue=False)
        # #1943: a short press on the ring locks nothing; a hold of 0.9 s locks; the sheet seals, then the rule's own page
        ring = pg.get_by_role("button", name="Hold to lock and run the test")
        ring.scroll_into_view_if_needed()
        box = ring.bounding_box()
        pg.mouse.move(box["x"] + 60, box["y"] + 60)
        pg.mouse.down()
        pg.wait_for_timeout(250)
        pg.mouse.up()
        pg.wait_for_timeout(900)
        if m.left != 2:
            fails.append(f"r5 @{w}: a short press used a test")
        targets(pg, f"r5 @{w}", fails)
        pg.mouse.down()
        pg.wait_for_timeout(1100)
        pg.mouse.up()
        pg.wait_for_timeout(700)
        look(pg, "r5_sealed", w, fails, must=("Locked. Its test is next.", "Tests left this month: 1 of 3"), blue=False)
        pg.get_by_role("button", name="Follow its test").click()
        pg.wait_for_timeout(1500)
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

        ctx, pg = page(browser, dist, RulesMock(mc.CLOSED, left=0), w, h, "/rule/rules/5")
        if w < 761:
            pg.get_by_role("radio", name="One of my lists").wait_for()
            for _ in range(5):
                pg.get_by_role("button", name="Next", exact=False).click()
            pg.wait_for_timeout(300)
        look(pg, "r4_budget_out", w, fails, must=("No tests left this month. Next test available on Fri 1 Jan",))
        ctx.close()

        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/3/experiment")
        look(pg, "r7", w, fails, must=("Start a paper experiment", "I confirm each of the first 4 weekly order lists", "On paper from Mon 23 Nov", "Request it", "Paper experiments are not switched on yet"))
        ctx.close()
