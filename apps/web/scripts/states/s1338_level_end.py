# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in mobile_check.py)
"""#1338 follow-up (#1353's answer): the Change level sheet. Past a lower level's end line the note is red and the
confirm is the destructive "End the rule: change to Steady"; the stocks line says what a lower level does. Phone 390
and desktop 1280, dark and light; nothing is sent."""
from __future__ import annotations

import pathlib

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "#1338 level sheet: the end line and the stocks"
OUT = pathlib.Path("/tmp/kb-1338")


class Fallen(mock_data.Mock):
    """The running mock, with the book 15% below its peak and the run at Hunter (Steady's line is 13%)."""
    def rpc(self, fn: str, a: dict):
        out = super().rpc(fn, a)
        if fn == "kb_overview" and isinstance(out, dict):
            out["run"] = {**out["run"], "level": "aggressive"}
            out["halts_today"] = []  # the sheet is off while a halt is in force
            for h in out.get("heartbeat") or []:
                if h.get("process") == "engine":
                    d = h.setdefault("detail", {}) or {}
                    md = d.setdefault("multi_day", {}) or {}
                    md["book_line"] = {"run_id": 1, "equity": 8680, "peak": 10212.4, "drawdown_pct": 15, "end_pct": 27, "ended": False}
                    d["halted"] = False
        return out


def watch(inner, sent: list[str]):
    """The mock, noting any command sent (one argument: Playwright passes the request too to a two-argument handler)."""
    def handler(route):
        if "/rpc/kb_command" in route.request.url:
            sent.append(route.request.post_data or "")
        return inner(route)
    return handler


def run(browser, dist, fails: list[str]) -> None:
    OUT.mkdir(exist_ok=True)
    now = mc.OPEN
    for w, h, mobile in [(390, 844, True), (1280, 900, False)]:
        for theme in ["dark", "light"]:
            tag = f"{w} {theme}"
            ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=mobile, has_touch=mobile)
            ctx.add_init_script(mc.signed_in(now))
            ctx.add_init_script(f"localStorage.setItem('kb-theme', '{theme}');")
            sent: list[str] = []

            ctx.route("**/*", watch(mc.serve(Fallen("running", now), dist, now), sent))
            pg = ctx.new_page()
            pg.goto(audit.APP + "/rule", wait_until="load")
            try:
                pg.wait_for_selector("button:has-text('Change level')", timeout=15000)
                pg.click("button:has-text('Change level')")
                pg.click("label:has-text('Steady')")
                got = pg.evaluate("""() => ({
                  note: document.querySelector('[role=dialog] [role=alert].loss')?.innerText ?? null,
                  btn: [...document.querySelectorAll('[role=dialog] button')].map((b) => [b.innerText.trim(), b.className]).find((b) => /^End the rule|^Change to/.test(b[0])) ?? null,
                  stocks: document.querySelector('[role=dialog] .rule-effect')?.innerText ?? '',
                  wide: document.documentElement.scrollWidth > innerWidth + 1 })""")
                pg.screenshot(path=str(OUT / f"sheet_{w}_{theme}.png"))
            except Exception as e:
                got = {"error": str(e)}
            print(f"  {tag}: {got}")
            ok = (got.get("note") or "").startswith("The pot is 15% below its peak: at Steady") and got.get("btn") == ["End the rule: change to Steady", "destructive"] \
                and "buys nothing new" in got.get("stocks", "") and not got.get("wide") and not sent
            if not ok:
                fails.append(f"#1338 {tag}: {got}; sent {sent}")
            ctx.close()
