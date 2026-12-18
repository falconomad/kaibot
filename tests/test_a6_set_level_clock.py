"""Audit 6, E26-5 (#1537). Written before the fix.

`set_level` reads the broker's clock (the next session). When that read failed, the generic handler marked the
command applied with an `error` in its payload and wrote only a log line: the owner's level change was lost for
good during a 20-second Alpaca blip, and the Health page showed nothing. Now a failed broker read leaves the command
pending (tried again next pass), and any command closed with an error raises a `command_rejected` event (warn, on
the Health page) with `failed`."""

from __future__ import annotations

from test_failsafe_drills import Account
from test_m9_commands import _cmd, _events, _row

from kaibot.broker.protocol import BrokerError


def test_E26_5_a_set_level_whose_clock_read_fails_stays_pending_and_is_applied_later(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 5)
    real = a.broker.clock

    def down():
        raise BrokerError(0, "sim: network down")

    a.broker.clock = down
    _cmd(a, "set_level", {"level": "conservative"}, "lv")
    segs = len(a.store.tables["segment"])
    a.eng.apply_commands()
    a.eng.apply_commands()
    c = _row(a, "lv")
    assert c["applied_at"] is None and "error" not in (c["payload"] or {})  # pending, not "applied with an error"
    assert len(a.store.tables["segment"]) == segs and _events(a, "command_set_level") == []
    a.broker.clock = real  # the blip is over
    a.eng.apply_commands()
    c = _row(a, "lv")
    assert c["applied_at"] is not None and "error" not in c["payload"]
    assert len(a.store.tables["segment"]) == segs + 1 and a.store.tables["segment"][-1]["level"] == "conservative"
    assert len(_events(a, "command_set_level")) == 1 and _events(a, "command_rejected") == []


def test_E26_5_a_command_closed_with_an_error_is_on_the_health_page(tmp_path, monkeypatch):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 5)

    def boom(*_a, **_k):
        raise RuntimeError("sim: the reconcile read failed")

    monkeypatch.setattr(type(a.eng), "_accept_reconcile", boom)
    _cmd(a, "accept_reconcile", {"reason": "checked"}, "ar")
    a.eng.apply_commands()
    c = _row(a, "ar")
    assert c["applied_at"] is not None and "sim: the reconcile read failed" in c["payload"]["error"]
    (e,) = _events(a, "command_rejected")
    assert e["failed"] is True and e["kind"] == "accept_reconcile" and e["command_id"] == c["id"]
    assert "sim: the reconcile read failed" in e["reason"]
