"""M38 B4 (#1908, decision 31 G5), engine part: per-run switches for the safety nets, Custom on paper only.

Written before the code (CLAUDE.md: the order path and the gate's halts). Properties:
- Only a Custom profile's nets count (the server lets no other kind save one off; a stray answer is ignored).
- `pass_cap` off: that run's send pass has no order or value cap; on (or no profile): the configured cap, unchanged.
- `net_auto_halts` off: the automatic halts that are risk preferences (the kill switch's trip after loop errors,
  the stale event calendar) are still recorded (a `halt` row and event, saying entries were not stopped) but do not
  stop buys; the daily-data checks' block does not stop buys. Integrity halts stay ON whatever the switch:
  reconciliation drift, the account check, the lease, the clock-skew hold, the LLM budget (money).
- Every switch ON = today's behaviour (no profile: the same objects and numbers).
- The owner's Stop and sell (flatten_and_stop) sells everything with every net off.
"""

from __future__ import annotations

import math

import pytest
from test_engine_reads_run_profile import _account, _answer, _ev, _halts

from kaibot.engine import live_daily as ld
from kaibot.engine import run_profile as rp
from kaibot.risk.profiles import load_profiles

POL = load_profiles()["balanced"]
ALL_OFF = {"pass_cap": False, "net_auto_halts": False, "net_failsafe_stops": False}


def _custom(rid, off=("pass_cap", "net_auto_halts"), kind="custom", version=1):
    s = {k: False for k in off}
    return _answer(rid, kind=kind, version=version, settings=s, nets_off=off)


# ------------------------------------------------------------------ the profile


def test_only_custom_nets_count():
    assert rp.parse(_custom(1), 1).engine_nets_off() == frozenset({"pass_cap", "net_auto_halts"})
    assert rp.parse(_custom(1, kind="flexible"), 1).engine_nets_off() == frozenset()
    assert rp.parse(_custom(1, off=()), 1).engine_nets_off() == frozenset()


def test_the_switches_are_engine_read():
    assert {"pass_cap", "net_auto_halts"} <= rp.ENGINE_READS


# ------------------------------------------------------------------ the pass cap


def test_rules_carry_their_nets_off_and_none_by_default():
    (r,) = ld.rules_for(("trend_momentum",), POL, "balanced")
    assert r.nets_off == frozenset()
    (r2,) = ld.rules_for(("trend_momentum",), POL, "balanced", nets_off=frozenset({"pass_cap"}))
    assert r2.nets_off == frozenset({"pass_cap"}) and r2.builder.limits == r.builder.limits


class _Acct:
    def equity(self):
        return 100_000.0


def _cap(nets_off):
    ld_ = ld.LiveDaily.__new__(ld.LiveDaily)
    ld_.pass_cap, ld_.account = (120, 1.5), _Acct()
    (r,) = ld.rules_for(("trend_momentum",), POL, "balanced", nets_off=nets_off)
    return ld.LiveDaily._pass_cap(ld_, r, None)


def test_the_pass_cap_on_is_the_configured_cap():
    c = _cap(frozenset())
    assert c.max_orders == 120 and c.max_value == pytest.approx(150_000.0)


def test_the_pass_cap_off_has_no_cap():
    c = _cap(frozenset({"pass_cap"}))
    assert c.max_orders >= 10**9 and math.isinf(c.max_value)


# ------------------------------------------------------------------ the automatic halts


def test_auto_halts_off_records_the_kill_switch_trip_but_does_not_stop_buys(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    a.eng._halt_entries("engine_errors", "5 loop errors in a row")
    assert a.eng.kill is None
    (h,) = [h for h in a.store.tables["halt"] if h["kind"] == "engine_errors"]
    (ev,) = [e for e in _ev(a, "halt") if e["kind"] == "engine_errors"]
    assert ev["net_off"] == "net_auto_halts" and ev["entries"] == "not stopped"
    r = a.eng.entry_reason()
    assert r is None or r[0] != "halted"


@pytest.mark.parametrize("kind", ["drift", "llm_budget"])
def test_integrity_halts_stop_buys_whatever_the_switch(tmp_path, monkeypatch, kind):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    a.eng._halt_entries(kind, "integrity")
    assert a.eng.kill == kind


def test_auto_halts_on_stops_buys_as_today(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid, off=("pass_cap",))
    a.ticks(a.open1, 0, 2)
    a.eng._halt_entries("engine_errors", "5 loop errors in a row")
    assert a.eng.kill == "engine_errors"
    assert a.eng.entry_reason()[0] == "halted"


def test_auto_halts_off_lets_the_data_check_not_stop_buys(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    a.eng.daily.entry_checks = object()
    a.eng.daily.data_block = lambda: "data check spy_late: SPY's bar is late"
    r = a.eng.entry_reason()
    assert r is None or r[0] != "data_check"
    a.answer = _custom(a.rid, off=("pass_cap",), version=2)  # on again from the next open
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 2)
    assert a.eng.entry_reason()[0] == "data_check"


def test_no_profile_keeps_every_net(tmp_path, monkeypatch):
    from test_m10_book_loop import LiveAccount

    a = LiveAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 2)
    assert a.eng.profile_nets_off() == frozenset()
    a.eng._halt_entries("engine_errors", "x")
    assert a.eng.kill == "engine_errors"


def test_session_start_names_the_switches_off(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    (start,) = _ev(a, "session_start")
    assert set(start["nets_off"]) == {"pass_cap", "net_auto_halts"} and not _halts(a)


# ------------------------------------------------------------------ Stop and sell is always on


def test_stop_and_sell_sells_everything_with_every_net_off(tmp_path, monkeypatch):
    from test_failsafe_drills import MD, daily_account

    a = daily_account(tmp_path, monkeypatch)
    a.eng.run["profile_id"] = 7
    real = a.store.rpc
    off = ("pass_cap", "net_auto_halts", "net_failsafe_stops", "net_watchdog", "net_deadman", "max_name_pct",
           "run_end_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct")
    ans = _answer(a.rid, settings={k: (False if k.startswith(("net_", "pass")) else None) for k in off},
                  nets_off=off)
    a.store.rpc = lambda fn, args: ans if fn == "kb_engine_run_profile" else real(fn, args)
    a.day1()
    a.ticks(a.open2, 0, 10)
    assert a.eng.profile_nets_off() >= {"pass_cap", "net_auto_halts"}
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9",
                               "applied_at": None})
    a.eng.apply_commands()
    a.ticks(a.open2, 10, 13)
    a.eng.apply_commands()
    assert a.store.tables["run"][0]["status"] == "stopped"
    assert "B" not in a.broker.pos
    assert (MD, "B") not in a.eng.ledger.book(a.rid).sleeves
