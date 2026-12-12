# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""M-3 (#1230): a sign-in link opened in another browser (PKCE, no verifier here) or an expired one says so in one line;
the code field is offered in a browser tab after sending, not only in the installed app."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "M-3 sign-in link"
UUID = "8f14e45f-ceea-467f-a8b2-3c1a2b3c4d5e"
URLS = {
    "other browser": (f"/?from=signin&code={UUID}", "opened in a different browser or app"),
    "expired": ("/?error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired",
                "has expired or was already used"),
}
LINE = "(() => { const e = document.querySelector('[data-state=link-problem]'); if (!e) return null; const b = e.getBoundingClientRect(); " \
       "return [e.innerText, b.right <= innerWidth + 1, location.search, document.documentElement.scrollWidth > innerWidth + 1]; })()"


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for w, h in [(320, 568), (393, 852)]:
        for what, (url, want) in URLS.items():
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            asked: list[str] = []
            ctx.on("request", lambda r, asked=asked: asked.append(r.url) if r.url.startswith(audit.SUPA + "/auth") else None)
            ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
            pg = ctx.new_page()
            pg.goto(audit.APP + url, wait_until="load")
            try:
                pg.wait_for_selector("[data-state=link-problem]", timeout=8000)
                got = pg.evaluate(LINE)
            except Exception:
                got = None
            print(f"  {what} {w}: {got}")
            if not got or want not in got[0] or not got[1] or got[2] != "" or got[3]:
                fails.append(f"M-3 {what} at {w} px: the link line {got}")
            ctx.close()
    # a browser tab, after sending: the code field is there, with the note that the link works only in this browser
    ctx = mc.context(browser, now, viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True)
    ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
    pg = ctx.new_page()
    pg.goto(audit.APP + "/", wait_until="load")
    pg.fill("#email", "owner@example.com")
    pg.click("button.primary")
    try:
        pg.wait_for_selector('input[autocomplete="one-time-code"]', timeout=8000)
        note = pg.evaluate("document.body.innerText.includes('Open the link in this same browser, or type the code from the email here.')")
    except Exception:
        note = None
    print(f"  code field in a tab: {note}")
    if not note:
        fails.append("M-3: after sending, a browser tab shows no code field or no same-browser note")
    ctx.close()
