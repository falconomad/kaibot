# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""#1915 (Product, 22 Dec 2026): the top of the page fits every phone and the tablet, in every state that matters.
The run switcher pushed "Sell only" off the screen on all phones, where nobody could see that buying was blocked.
At 320, 360, 393, 430 and 820 px, with a halt, sells only, a pause, safety nets off (a Custom run with a long name) and the night
("Not running · market closed", the longest everyday status):
- no page is wider than the screen, and nothing in the top bar passes its edge;
- the trading status shows, whole and on the screen, in the top bar or in the strip under it (never only in the page). Since
  #2007 (#2012) the strip leaves it to the red notice right under it, and to Safety's status card: there the notice or the
  card must say it, whole and in the first screen, and the strip says the market alone, not the state a second time;
- with nets off, the "Safety nets off" badge shows, whole;
- a run name of 14 characters or fewer ("Paper 1") is never cut in the run switcher (profiles_v1.md 3.8), from 360 px;
- on a scrolled phone the halt bar sits right under the top bar: no strip of the page shows between them."""
from __future__ import annotations

import datetime as dt
import re

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "#1915 the top bar in every state"
SIZES = [(320, 568), (360, 640), (393, 852), (430, 932), (820, 1180)]
PAGES = ["/", "/results", "/safety"]
STATUS = {"halt": r"Sell(ing)? only|Halted", "sell only": r"Sell(ing)? only", "paused": r"Sell(ing)? only|Paused", "nets off": r"Running",
          "night": r"Not running|Off"}
# what says the status where the strip is quiet: the red notice (a phone's halt bar, a tablet's risk strip) and Safety's card
NOTICE = r"halted buying"
CARD = {"halt": r"^Halted$", "sell only": r"^No new buys$", "paused": r"^Buying paused$", "nets off": r"^Running$", "night": r"is off while the market is closed"}
MARKET = r"^(Market open|After hours)$"
NETS = ["market_filter", "run_end_pct", "max_name_pct", "max_sector_pct"]


class StateMock(mock_data.Mock):
    def __init__(self, state, now):
        super().__init__("running", now)
        self.state = state
        if state == "paused":
            self.run = {**self.run, "status": "paused"}
        if state == "nets off":
            self.run = {**self.run, "label": "My own fast growers"}

    def halts(self):
        return super().halts() if self.state == "halt" else []

    def heartbeat(self):
        rows = super().heartbeat()
        if self.state != "halt":
            block = ("reducing_only", "data_check") if self.state == "sell only" else ("reducing_only", "paused") if self.state == "paused" else ("active", None)
            if self.state == "night":  # the Mac sleeps: the last heartbeat is hours old
                rows[0]["ts"] = mock_data.iso(self.now - dt.timedelta(hours=3))
            rows[0]["detail"].update(halted=False, lease="ok", trading_state=block[0], entry_block=block[1])
        return rows

    def rpc(self, fn, a):
        if fn == "kb_run_profile":
            if self.state != "nets off":
                return {"run_id": a.get("p_run_id"), "profile": None}
            return {"run_id": a.get("p_run_id"), "profile": {"id": 4, "kind": "custom", "name": "My own fast growers", "archived": False, "started_version": 1,
                    "current_version": 1, "pending": False, "current": {"settings": {"level": "aggressive"}, "effective": {"level": "aggressive"},
                                                                         "nets_off": NETS, "market_filter_off": True}}}
        return super().rpc(fn, a)


# A phone lays a too wide page out wider and shrinks it, so everything is measured against the screen's own width `w`.
MEASURE = r"""([w, status, notice, card, market]) => {
  const words = new RegExp(status), shown = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('.sr-only'); };
  const whole = (e) => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= w && r.top >= 0 && e.scrollWidth <= e.clientWidth + 1; };
  const leaves = (root) => [...root.querySelectorAll('*')].filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && shown(e));
  const top = leaves(document.body).filter((e) => !e.closest('main, nav, [role=dialog]') && e.getBoundingClientRect().bottom < 220);
  const said = top.filter((e) => words.test(e.textContent));
  const seen = (e) => whole(e) && e.getBoundingClientRect().bottom <= innerHeight;
  const drawn = (sel, re) => [...document.querySelectorAll(sel)].flatMap((r) => [r, ...leaves(r)]).some((e) => shown(e) && new RegExp(re).test(e.textContent.trim()) && seen(e));
  // the strip's words that a person can see: not those clipped away for screen readers
  const strip = leaves(document.querySelector('header.top .ts-chip') || document.body).map((e) => e.textContent.trim());
  const badge = leaves(document.querySelector('main') || document.body).filter((e) => /Safety nets off/.test(e.textContent));
  const name = document.querySelector('header.top .kb-runsw-name');
  return { cut: name && name.textContent.length <= 14 && name.scrollWidth > name.clientWidth ? name.textContent : null, page: document.documentElement.scrollWidth,
    past: [...document.querySelectorAll('header.top > *')].filter((e) => shown(e) && e.getBoundingClientRect().right > w + 0.5).map((e) => `${e.className.toString().split(' ')[0]} ends at ${Math.round(e.getBoundingClientRect().right)}`),
    notice: drawn('.haltbar-text, .riskstrip.breach', notice), card: drawn('main .lc-status', card), strip,
    marketAlone: strip.some((t) => new RegExp(market).test(t)) && !strip.some((t) => words.test(t)), status: said.length > 0, statusWhole: said.some(whole), badge: badge.some(whole) };
}"""


GAP = """() => { const b = document.querySelector('.haltbar-wrap'), h = document.querySelector('header.top').getBoundingClientRect();
  if (!b || !b.getBoundingClientRect().height) return null; return Math.round(b.getBoundingClientRect().top - h.bottom); }"""


def run(browser, dist, fails: list[str]) -> None:
    for w, h in SIZES:
        for state, words in STATUS.items():
            now = mc.CLOSED if state == "night" else mc.OPEN
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=w < 761, has_touch=w < 761)
            ctx.add_init_script(mc.signed_in(now))
            ctx.route("**/*", mc.serve(StateMock(state, now), dist, now))
            pg = ctx.new_page()
            for path in PAGES:
                pg.goto(audit.APP + path, wait_until="load")
                pg.wait_for_selector("main > *", timeout=15000)
                pg.wait_for_timeout(1500)
                m = pg.evaluate(MEASURE, [w, words, NOTICE, CARD[state], MARKET])
                bad = [f"the page is {m['page']} px wide"] if m["page"] > w else []
                bad += m["past"]
                # quiet: something else on the screen says it, and then the strip does not say it again
                notice = state == "halt" and (w < 761 or path == "/results")
                if notice and not m["notice"]:
                    bad.append("the red notice does not say that buying is halted")
                if path == "/safety" and not m["card"]:
                    bad.append(f"Safety's status card does not say {CARD[state]!r} in the first screen")
                if notice or path == "/safety":
                    if not m["marketAlone"]:
                        bad.append(f"the strip does not say the market alone, but {m['strip']}")
                elif not m["statusWhole"]:
                    bad.append("the trading status is cut off or off the screen" if m["status"] else f"no trading status at the top (want {re.sub(r'[()?]', '', words)})")
                if state == "nets off" and not m["badge"]:
                    bad.append("no whole 'Safety nets off' badge")
                if m["cut"] and w >= 360:
                    bad.append(f"the run's name {m['cut']!r} is cut")
                if state == "halt" and path == "/" and w < 761:
                    pg.evaluate("scrollTo(0, 500)")
                    pg.wait_for_timeout(300)
                    gap = pg.evaluate(GAP)
                    if gap is None or not -1 <= gap <= 4:
                        bad.append(f"scrolled, the halt bar is {gap} px under the top bar (want 0 to 4)")
                if bad:
                    fails.append(f"top bar at {w} px, {state}, {path}: {'; '.join(bad)}")
                print(f"  {w} {state} {path}: {'; '.join(bad) or 'fits'}")
            ctx.close()
