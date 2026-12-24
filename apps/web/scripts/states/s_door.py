# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""Signing in and out as one movement (owner, 24 Dec 2026; src/lib/door.ts). Sign out dims the page at the tap and gives way
to the sign-in card with no loading page between; a code typed there keeps its card until the dashboard is ready, and the
next page is Home. With reduced motion the same pages come without a view transition."""
from __future__ import annotations

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "Sign-out and sign-in movement"
WATCH = """() => { window.__door = []; window.__skeleton = false;
  new MutationObserver(() => { const d = document.documentElement.dataset; for (const w of [d.leaving && 'leaving', d.door]) if (w && !__door.includes(w)) __door.push(w);
    if (document.querySelector('.center .sk, .boot-host')) __skeleton = true; })
    .observe(document.documentElement, { attributes: true, childList: true, subtree: true }); }"""


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    for motion, want in [("no-preference", ["leaving", "out", "step", "in"]), ("reduce", ["leaving"])]:
        ctx = mc.context(browser, now, viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True, reduced_motion=motion)
        ctx.route("**/*", mc.serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.evaluate(mc.signed_in(now))
        pg.goto(audit.APP + "/more", wait_until="load")
        pg.wait_for_selector(".tabbar")
        pg.wait_for_timeout(3000)  # the idle work, which fetches the sign-in page too
        pg.evaluate(WATCH)
        pg.get_by_text("Sign out", exact=True).first.click()
        pg.fill("#email", "owner@example.com")
        pg.click("button.primary")
        pg.fill('input[autocomplete="one-time-code"]', "123456")
        pg.click("button.primary")
        pg.wait_for_selector(".tabbar")
        pg.wait_for_function("!document.documentElement.dataset.door")
        got = pg.evaluate("[__door, __skeleton, location.pathname, document.documentElement.dataset.leaving ?? null]")
        print(f"  {motion}: {got}")
        if got != [want, False, "/", None]:
            fails.append(f"sign-out and sign-in ({motion}): {got}, wanted {want}, no loading page, Home")
        ctx.close()
