"""Audit 6, E26-3 (#1535) and E26-10 (#1591). Written before the fix.

E26-3: the sales of a waiting "Flatten and stop" were tried only from inside the command loop, which reads the
commands from Supabase. While Supabase could not be read (`pending_commands` answers none), after a restart into
that outage, or in a degraded start, the entry block stood but nothing more was sold: a book half sold when Supabase
went down stayed half sold until it came back. Now the sale goes on from the journal (`sell_waiting_flattens`); the
run is ended, and the command marked applied, only by the command itself once it is read again.

E26-10: `before_tick` applied the commands whether or not the lease was proved. Now only with `lease.ok`; otherwise
only the waiting flatten's sales go on."""

from __future__ import annotations

from types import SimpleNamespace

from test_failsafe_drills import daily_account
from test_m9_flatten_stop import _cmd, _refuse_sales, _row

from kaibot.engine import __main__ as engine_main


def _waiting(tmp_path, monkeypatch):
    """B held overnight, the market open; "Flatten and stop" pressed, its first sale refused: the command waits."""
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    venue = _refuse_sales(a.broker, "B")
    _cmd(a.store, "flatten_and_stop", {}, "k9")
    a.eng.apply_commands()
    assert venue["calls"] == 1 and _row(a.store, "k9")["applied_at"] is None and "B" in a.broker.pos
    a.ticks(a.open2, 10, 11)  # the refused sale is closed by the sync
    return a, venue


def test_E26_3_the_waiting_flatten_sells_while_the_commands_cannot_be_read(tmp_path, monkeypatch):
    a, venue = _waiting(tmp_path, monkeypatch)
    real = a.store.pending_commands
    a.store.pending_commands = lambda: []  # Supabase unreachable from here on
    venue["down"] = False
    a.eng.apply_commands()
    assert len(a.sells("B")) == 1  # the sale went out without its command
    a.ticks(a.open2, 11, 13)
    a.eng.apply_commands()
    assert "B" not in a.broker.pos and len(a.sells("B")) == 1  # sold once
    # the run is not ended and the command not marked without the command: the block stands until it is read
    assert a.eng.run is not None and a.eng.run["status"] == "running" and _row(a.store, "k9")["applied_at"] is None
    assert a.eng.entry_block() == "flatten and stop pending"
    a.store.pending_commands = real  # Supabase is back: the command completes
    a.eng.apply_commands()
    assert a.store.tables["run"][0]["status"] == "stopped" and _row(a.store, "k9")["applied_at"] is not None
    assert len(a.sells("B")) == 1


def test_E26_3_after_a_restart_into_the_outage_the_sale_goes_on(tmp_path, monkeypatch):
    a, venue = _waiting(tmp_path, monkeypatch)
    real = a.store.pending_commands
    a.store.pending_commands = lambda: []
    a.restart()
    assert a.eng.entry_block() == "flatten and stop pending"
    venue["down"] = False
    a.eng.apply_commands()
    assert len(a.sells("B")) == 1
    a.ticks(a.open2, 11, 13)
    assert "B" not in a.broker.pos
    a.store.pending_commands = real
    a.eng.apply_commands()
    assert a.store.tables["run"][0]["status"] == "stopped" and _row(a.store, "k9")["applied_at"] is not None


def test_E26_3_a_waiting_new_run_is_left_to_its_command(tmp_path, monkeypatch):
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    venue = _refuse_sales(a.broker, "B")
    _cmd(a.store, "new_run", {"amount_usd": 8000, "level": "balanced"}, "k8")
    a.eng.apply_commands()
    a.ticks(a.open2, 10, 11)
    a.store.pending_commands = lambda: []
    venue["down"] = False
    a.eng.sell_waiting_flattens()
    assert venue["calls"] == 1 and not a.sells("B")


def test_E26_3_no_sale_while_the_market_is_closed(tmp_path, monkeypatch):
    a, venue = _waiting(tmp_path, monkeypatch)
    a.store.pending_commands = lambda: []
    venue["down"] = False
    a.eng._closed_seen = a.eng.now()  # the clock said "closed" a moment ago
    a.eng.sell_waiting_flattens()
    assert not a.sells("B")


class _Lease:
    def __init__(self, ok=True, degraded=None):
        self.ok, self.degraded, self.held, self.renewed = ok, degraded, True, 0

    def renew(self, force=False):
        self.renewed += 1
        return self.ok


class _Eng:
    def __init__(self):
        self.calls: list[str] = []

    def apply_commands(self):
        self.calls.append("commands")

    def sell_waiting_flattens(self):
        self.calls.append("sell")

    def retry_rules(self, force=False):
        return None


def test_E26_10_no_command_is_applied_while_the_lease_is_not_proved():
    eng = _Eng()
    lease = _Lease(ok=False)
    assert engine_main.before_tick(eng, lease) is False
    assert eng.calls == ["sell"] and lease.renewed == 1  # a renewal tried; the waiting flatten still sells
    lease.ok = True
    engine_main.before_tick(eng, lease)
    assert eng.calls == ["sell", "commands"]


def test_E26_3_a_degraded_engine_still_sells_a_waiting_flatten(monkeypatch):
    eng = _Eng()
    lease = _Lease(ok=False, degraded="Supabase unreachable")
    monkeypatch.setattr(engine_main, "confirm_lease", lambda e, lease_, adopt=False: False)
    assert engine_main.before_tick(eng, lease) is False
    assert eng.calls == ["sell"]


def test_E26_3_the_stand_in_without_the_step_is_still_served():
    eng = SimpleNamespace(apply_commands=lambda: None)
    engine_main.sell_waiting_flattens(eng)  # no attribute: nothing happens
