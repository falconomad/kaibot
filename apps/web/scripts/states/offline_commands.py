# ruff: noqa: E501
"""No command is ever sent later by itself (lib/writes.ts): with the connection gone, Pause buying and Sell everything are
refused at once in words, and when it is back nothing has been sent. Then a press sends one command, once. And the level."""
from __future__ import annotations

import json

import mobile_check as mc
from mobile_check import audit, mock_data

NAME = "offline: no command is sent later"
SAYS = "Not sent: you are offline. Nothing was changed."
WRITES = ("kb_command", "kb_new_run", "kb_profile_save", "kb_rule_save", "kb_save_config", "kb_apply_config")


class Calm(mock_data.Mock):
    """Remembers every write that reaches the network."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.sent: list[tuple[str, dict]] = []

    def rpc(self, fn, a):
        if fn in WRITES:
            self.sent.append((fn, a))
            return {"queued": True}
        return super().rpc(fn, a)


def net(ctx, pg, on: bool) -> None:
    ctx.set_offline(not on)
    pg.evaluate("(on) => { if (navigator.onLine !== on) Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => on }); window.dispatchEvent(new Event(on ? 'online' : 'offline')); }", on)
    pg.wait_for_timeout(400)


def run(browser, dist, fails: list[str]) -> None:
    now = mc.OPEN
    ctx = mc.context(browser, now, viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True)
    ctx.add_init_script(mc.signed_in(now))
    mock = Calm("running", now)
    ctx.route("**/*", mc.serve(mock, dist, now))
    pg = ctx.new_page()

    def press(name: str, where=None) -> None:
        (where or pg).get_by_role("button", name=name).first.click(timeout=8000)
        pg.wait_for_timeout(500)

    def told(where, what: str) -> None:
        got = [t.strip() for t in where.get_by_role("alert").all_inner_texts()]
        if SAYS not in got:
            fails.append(f"offline, {what}: does not say {SAYS!r} at once, but {got}")

    pg.goto(audit.APP + "/safety", wait_until="load")
    pg.get_by_role("button", name="Pause buying").wait_for(timeout=15000)
    pg.wait_for_timeout(1000)
    net(ctx, pg, False)
    press("Pause buying")
    told(pg, "Pause buying")
    press("Sell everything and end the run")
    sheet = pg.get_by_role("dialog").last
    sheet.locator("button.danger").click(timeout=8000)
    pg.wait_for_timeout(500)
    told(sheet, "Sell everything")
    if mock.sent:
        fails.append(f"offline: {json.dumps(mock.sent)} reached the network")
    net(ctx, pg, True)
    pg.wait_for_timeout(6000)  # a held command goes out within a moment of the connection's return
    if mock.sent:
        fails.append(f"back online: sent by itself: {json.dumps(mock.sent)}")
        ctx.close()
        return
    sheet.locator("button.danger").click(timeout=8000)
    pg.wait_for_timeout(1500)
    kinds = [a.get("p_kind") for _f, a in mock.sent]
    if kinds != ["flatten_and_stop"]:
        fails.append(f"back online, one press of Sell everything sent {kinds}")
    ctx.close()
