# ruff: noqa: E501  (state sentences run past 120)
"""#1474 (decision 25, owner 14 Dec): R7 Start a paper experiment against kb_rule_start_experiment (migration 0083).
On the B25 mock: a rule that did not pass, opened by its address, shows no form; a passed rule's request is recorded and says that nothing runs it yet (#1582); the
server's refusals (KB412 with its hint, 55000) are one sentence each, never the raw error or its code."""
from __future__ import annotations

import json

import mobile_check as mc
from mobile_check import audit

from states.b25_rule_builder import RulesMock, look, serve

NAME = "S1474 R7 start and refusals"
WIDTHS = [(393, 852), (1440, 900)]
RAW = ("KB412", "55000", "only a rule that passed its own test can run as a paper experiment (this rule", "this rule already has")


class R7Mock(RulesMock):
    """kb_rule_start_experiment answers `refuse` (a PostgREST error body) or the 0083 answer, and records each key."""

    def __init__(self, now, refuse=None):
        super().__init__(now)
        self.refuse, self.keys = refuse, []

    def rpc(self, fn, a):
        if fn == "kb_rule_start_experiment":
            self.keys.append(a.get("p_idem"))
            return {"experiment": {"id": 1, "rule_id": a.get("p_id"), "ends_on": a.get("p_ends_on"), "confirm_first": a.get("p_confirm_first"),
                                   "requested_at": "2026-11-20T21:00:00Z", "state": "requested", "paper_only": True}, "rule": self.find(a.get("p_id"))}
        return super().rpc(fn, a)


def serve_r7(mock, dist, now):
    inner = serve(mock, dist, now)

    def handler(route):
        url = route.request.url
        if url.startswith(audit.SUPA) and "/rest/v1/rpc/kb_rule_start_experiment" in url and mock.refuse:
            mock.keys.append(json.loads(route.request.post_data or "{}").get("p_idem"))
            code, msg, hint = mock.refuse
            return route.fulfill(status=400, content_type="application/json", body=json.dumps({"code": code, "message": msg, "details": None, "hint": hint}))
        return inner(route)
    return handler


def page(browser, dist, mock, w, h, path):
    ctx = mc.context(browser, mc.CLOSED, viewport={"width": w, "height": h}, is_mobile=w < 761, has_touch=w < 761)
    ctx.add_init_script(mc.signed_in(mc.CLOSED))
    ctx.route("**/*", serve_r7(mock, dist, mc.CLOSED))
    pg = ctx.new_page()
    pg.goto(audit.APP + path, wait_until="load")
    pg.wait_for_selector("h1.page-title", timeout=30000)
    pg.wait_for_load_state("networkidle", timeout=30000)
    pg.wait_for_timeout(800)
    return ctx, pg


def start(pg):
    pg.get_by_role("checkbox").check()
    pg.get_by_role("button", name="Request it on paper from", exact=False).click()
    pg.wait_for_timeout(1200)


def run(browser, dist, fails: list[str]) -> None:
    for w, h in WIDTHS:
        ctx, pg = page(browser, dist, R7Mock(mc.CLOSED), w, h, "/rule/rules/2/experiment")
        look(pg, "r7_did_not_pass", w, fails, must=("Only a rule that passed its own test can run as a paper experiment.",),
             never=("I confirm each of the first", "Request it on paper from", "Ends on"))
        ctx.close()

        m = R7Mock(mc.CLOSED)
        ctx, pg = page(browser, dist, m, w, h, "/rule/rules/3/experiment")
        start(pg)
        look(pg, "r7_started", w, fails, must=("Requested.", "Nothing runs it yet: it would run on paper from Mon 23 Nov"), never=RAW)
        ctx.close()

        for nm, refuse, sentence in [
            ("r7_refused_no_result", ("KB412", "only a rule that passed its own test can run as a paper experiment (this rule: no_result)", "no_result"),
             "This rule's test has no result yet, so it can't run as a paper experiment."),
            ("r7_refused_exists", ("55000", "this rule already has a paper experiment", None), "This rule already has a paper experiment."),
        ]:
            m = R7Mock(mc.CLOSED, refuse=refuse)
            ctx, pg = page(browser, dist, m, w, h, "/rule/rules/3/experiment")
            start(pg)
            body = look(pg, nm, w, fails, must=(sentence,))
            if any(r in body for r in RAW):
                fails.append(f"{nm} @{w}: the raw error reached the page")
            pg.get_by_role("button", name="Request it on paper from", exact=False).click()  # a retry keeps the key
            pg.wait_for_timeout(1200)
            if len(m.keys) != 2 or m.keys[0] != m.keys[1]:
                fails.append(f"{nm} @{w}: a retry sent keys {m.keys}, not the same key twice")
            ctx.close()
