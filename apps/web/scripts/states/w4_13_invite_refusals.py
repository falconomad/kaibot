# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""W4-13 (#1227): Settings' invite card (Settings > People since S7-26; its form is in the sheet of
"Invite someone" since #2002) says each refusal of kb_invite_create in plain words (the server's sentence is
not shown), at 320 and 393 px."""
from __future__ import annotations

import json

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "W4-13 invite refusals"
REFUSALS = {
    "has an account": ({"code": "22023", "message": "an invite can't be made for this email"}, "This email already has an account"),
    "full": ({"code": "22023", "message": "invite limit reached: 5 accounts and open invites at most while multi-user is not launched"}, "All 5 places are taken"),
    "session": ({"code": "42501", "message": "not authorised"}, "The database didn't accept this session for invites"),
}


def refusing(inner, body: dict):
    def handler(route):
        url = route.request.url
        if url.startswith(audit.SUPA) and "/rest/v1/rpc/kb_invite_list" in url:
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"cap": 5, "taken": 2, "invites": []}))
        if url.startswith(audit.SUPA) and "/rest/v1/rpc/kb_invite_create" in url:
            return route.fulfill(status=400, content_type="application/json", body=json.dumps({**body, "details": None, "hint": None}))
        return inner(route)
    return handler


def run(browser, dist, fails: list[str]) -> None:
    now = mc.CLOSED
    for w, h in [(320, 568), (393, 852)]:
        for what, (body, want) in REFUSALS.items():
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            ctx.add_init_script(mc.signed_in(now))
            ctx.route("**/*", refusing(mc.serve(mock_data.Mock("running", now), dist, now), body))
            pg = ctx.new_page()
            pg.goto(audit.APP + "/settings?s=people", wait_until="load")
            try:
                pg.get_by_role("button", name="Invite someone").click(timeout=10000)
                pg.wait_for_selector("[role=dialog] #inv-email", timeout=8000)
                pg.fill("#inv-email", "friend@example.com")
                pg.click("[role=dialog] form button.primary")
                pg.wait_for_selector("[role=dialog] [role=alert]", timeout=8000)
                got = pg.evaluate("(() => { const a = document.querySelector('[role=dialog] [role=alert]'); const b = a.getBoundingClientRect(); return [a.innerText, b.right <= innerWidth + 1]; })()")
            except Exception as e:
                got = [str(e)[:120], False]
            print(f"  {what} {w}: {got}")
            if want not in got[0] or body["message"] in got[0] or not got[1]:
                fails.append(f"W4-13 {what} at {w} px: {got}")
            ctx.close()
