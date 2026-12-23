"""W4-11 (#1225): Home's experiment row shows the engine's ten-year verdict; no date in the web turns it into "being
re-run" (the mock's heartbeat carries a verdict dated 13 Nov, before the 27 Nov date the web used to apply).
Since #2011 the row is a name and its line."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "W4-11 ten-year label"


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    ctx = mc.context(browser, now, viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True)
    ctx.add_init_script(mc.signed_in(now))
    ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
    pg = ctx.new_page()
    pg.goto(audit.APP + "/", wait_until="load")
    try:
        pg.wait_for_selector(".status-row.exp", timeout=10000)
        got = pg.evaluate("document.querySelector('.status-row.exp').innerText.trim()")
    except Exception:
        got = None
    body = pg.evaluate("document.body.innerText")
    print(f"  experiment row: {got!r}")
    if got != "Experiment\nFailed the ten-year test · paper only" or "being re-run" in body:
        fails.append(f"W4-11: Home's experiment row reads {got!r} (re-run on the page: {'being re-run' in body})")
    ctx.close()
