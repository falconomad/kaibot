# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""#1443: the Safety page (Pause buying, Sell everything) never waits on the network.
1. Warm: after the first screen, with no tap, the Safety chunk is fetched in the background; then every request for the
   app's files is cut, and Safety still opens from the navigation with its Pause buying button.
2. Cold: the Safety chunk cannot load at all; Safety shows the inline "Pause buying", which sends kb_command pause.
Phone 390 px and desktop 1280 px, dark and light."""
from __future__ import annotations

import json
import pathlib

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "#1443 Safety chunk prefetch and fallback"
OUT = pathlib.Path("/tmp/kb-1443")


def safety_chunk(dist: pathlib.Path) -> str:
    """pages/Safety.tsx' own chunk (#1933: named Health-*.js until #1901)."""
    names = sorted(p.name for p in (dist / "assets").glob("Safety-*.js"))
    if len(names) != 1:
        raise SystemExit(f"{NAME}: expected one Safety-*.js chunk in {dist / 'assets'}, found {names}")
    return names[0]


def wrap(inner, state: dict):
    def handler(route):
        url = route.request.url
        if "/assets/" in url:
            state["assets"].append(url.rsplit("/", 1)[-1])
            if state["cut_all"] or (state["cut_safety"] and state["safety"] in url):
                return route.abort("internetdisconnected")
        if url.startswith(audit.SUPA) and url.split("?")[0].endswith("/rpc/kb_command"):
            state["commands"].append(json.loads(route.request.post_data or "{}"))
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"queued": True}))
        return inner(route)
    return handler


def open_safety(pg, w: int) -> None:
    # the nav's Safety link (client-side navigation, as a tap does); the phone's nav may be a menu, so go by href
    pg.evaluate("() => { const a = [...document.querySelectorAll('a[href=\"/safety\"]')].find((x) => x.offsetParent); a ? a.click() : (history.pushState({}, '', '/safety'), dispatchEvent(new PopStateEvent('popstate'))); }")


def run(browser, dist, fails: list[str]) -> None:
    OUT.mkdir(exist_ok=True)
    now = mc.OPEN
    safety = safety_chunk(dist)
    for w, h, mobile in [(390, 844, True), (1280, 800, False)]:
        for theme in ["dark", "light"]:
            for mode in ["warm", "cold"]:
                tag = f"{mode} {w} {theme}"
                ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=mobile, has_touch=mobile)
                ctx.add_init_script(mc.signed_in(now))
                ctx.add_init_script(f"localStorage.setItem('kb-theme', '{theme}');")
                state = {"assets": [], "commands": [], "cut_all": False, "cut_safety": mode == "cold", "safety": safety}
                ctx.route("**/*", wrap(mc.serve(mock_data.Mock("running", now), dist, now), state))
                pg = ctx.new_page()
                pg.goto(audit.APP + "/", wait_until="load")
                pg.wait_for_selector("main > *", timeout=15000)
                pg.wait_for_timeout(4500)  # the idle warm-up (at most 3 s after the first screen)
                fetched = safety in state["assets"]
                if mode == "warm":
                    if not fetched:
                        fails.append(f"{tag}: the Safety chunk was not fetched after the first screen")
                    state["cut_all"] = True
                    open_safety(pg, w)
                    try:
                        pg.wait_for_selector("button:has-text('Pause buying'), button:has-text('Resume buying')", timeout=8000)
                        ok = pg.evaluate("() => !document.querySelector('[role=alert][data-part=Safety]')")
                    except Exception:
                        ok = False
                    print(f"  {tag}: fetched in background {fetched}; Safety opened with the network cut: {ok}")
                    if not ok:
                        fails.append(f"{tag}: Safety did not open from memory with the network cut")
                else:
                    open_safety(pg, w)
                    try:
                        pg.wait_for_selector("[role=alert][data-part=Safety] button:has-text('Pause buying')", timeout=10000)
                        pg.screenshot(path=str(OUT / f"fallback_{w}_{theme}.png"), full_page=False)
                        pg.click("[role=alert][data-part=Safety] button:has-text('Pause buying')")
                        pg.wait_for_selector("text=Pause is sent.", timeout=5000)
                        sent = [c.get("p_kind") for c in state["commands"]]
                        wide = pg.evaluate("() => document.documentElement.scrollWidth > innerWidth + 1")
                    except Exception as e:
                        sent, wide = [f"error {e}"], None
                    print(f"  {tag}: fallback Pause buying sent {sent}; sideways scroll {wide}")
                    if sent != ["pause"] or wide:
                        fails.append(f"{tag}: fallback: sent {sent}, sideways scroll {wide}")
                    # the fallback is the page's error, by design: do not count its alert as a broken page
                ctx.close()
