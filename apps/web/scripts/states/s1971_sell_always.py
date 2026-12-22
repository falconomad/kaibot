# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""#1971: the emergency sale on Safety never waits for the page's list of holdings.
With kb_book failing, and with no close booked yet (a run's first day), at 320 and 393 px: the sheet says the holdings
can't be read and that everything is still sold, never "holds no stocks"; it fits; its red button is on, 44 px high, and
sends one flatten_and_stop."""
from __future__ import annotations

import json

import mobile_check as mc
import stress_mock
from mobile_check import audit

NAME = "#1971 Sell everything is always sendable"
SAYS = "can't read the holdings right now. It will still sell everything it holds."
NO_CLOSE = {"run_id": 1, "session": None, "mtm": None, "positions": [], "exposure": None, "reconciled": None}
SHEET = """() => { const d = document.querySelector('[role=dialog]'), b = [...d.querySelectorAll('button.danger')].pop(), r = b.getBoundingClientRect();
  return { text: d.innerText.replace(/\\s+/g, ' '), on: !b.disabled, tall: Math.round(r.height), inside: r.left >= 0 && r.right <= innerWidth + 1,
    wide: document.documentElement.scrollWidth > innerWidth + 1 || d.scrollWidth > d.clientWidth + 1 }; }"""


def answering(inner, book: dict | None, sent: list):
    def handler(route):
        url = route.request.url
        if url.startswith(audit.SUPA) and url.split("?")[0].endswith("/rpc/kb_book"):
            if book is not None:
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(book))
            return route.fulfill(status=500, content_type="application/json",
                                 body=json.dumps({"code": "57014", "message": "canceling statement due to statement timeout"}))
        if url.startswith(audit.SUPA) and url.split("?")[0].endswith("/rpc/kb_command"):
            sent.append(json.loads(route.request.post_data or "{}").get("p_kind"))
        return inner(route)
    return handler


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for w, h in [(320, 568), (393, 852)]:
        for what, book in [("the read fails", None), ("no close booked yet", NO_CLOSE)]:
            sent: list[str] = []
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            ctx.add_init_script(mc.signed_in(now))
            ctx.route("**/*", answering(mc.serve(stress_mock.StressMock("running", now), dist, now), book, sent))
            pg = ctx.new_page()
            try:
                pg.goto(audit.APP + "/safety", wait_until="load")
                pg.click("main button:has-text('Sell everything and end the run')", timeout=15000)
                pg.wait_for_function("(t) => document.querySelector('[role=dialog]')?.innerText.includes(t)", arg=SAYS, timeout=8000)
                pg.wait_for_timeout(400)
                m = pg.evaluate(SHEET)
                pg.click("[role=dialog] button.danger", timeout=5000)
                pg.wait_for_timeout(800)
            except Exception as e:
                m = {"text": str(e)[:200], "on": False, "tall": 0, "inside": False, "wide": True}
            print(f"  {what} {w}: on={m['on']} {m['tall']} px, sent {sent}: {m['text'][:140]!r}")
            if not m["on"] or m["tall"] < 44 or not m["inside"] or m["wide"] or "holds no stocks" in m["text"] or sent != ["flatten_and_stop"]:
                fails.append(f"#1971 {what} at {w} px: {m}, sent {sent}")
            ctx.close()
