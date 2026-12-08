"""#1126, soak of 8 Dec 2026 (dst run 48047601739, main da57be2; seed 797728575, thanksgiving, book loop): 12c.

The daily path's buy of B filled at 12:51 on 27 Nov (an early close: send window 12:50-12:57 ET) and the venue's
order status said so, but its account activity was dropped for three minutes. The drift check (`Engine._check_drift`)
compared the ledger (no B) with the venue (23 B), read the engine's own fill as someone else's trade, and at the
second minute halted entries for drift for the rest of the session. The buy of D that the lease's fence had refused
at 12:52 (a failed renewal, audit 2 5.8) was skipped as "entries blocked: halted: drift" at every pass left, and the
window closed without it. An older engine fault: every commit of 8 Dec down to f5833ed fails the seed.

Now the shares of the path's finished orders that the venue filled and the ledger has not booked yet
(`LiveDaily.unbooked_shares`) count on the engine's side; a difference beyond them is still drift.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from kaibot.engine.core import Engine
from kaibot.engine.live_daily import LiveDaily

NOW = datetime(2026, 11, 27, 17, 53, 7, tzinfo=UTC)


def rec(symbol, side, cum, booked=0.0, waived=0.0):
    return SimpleNamespace(symbol=symbol, side=side, cum=cum, booked=booked, waived=waived)


def daily(*settling):
    d = SimpleNamespace(om=SimpleNamespace(settling={f"c{i}": r for i, r in enumerate(settling)}))
    d.unbooked_shares = lambda: LiveDaily.unbooked_shares(d)
    d.working_symbols = lambda: set()
    return d


def engine(broker_pos, sleeves, d):
    halts = []
    eng = SimpleNamespace(
        broker=SimpleNamespace(positions=lambda: broker_pos), pos={}, _md_exits={}, daily=d,
        _md_sleeves=lambda: {("trend_momentum", s): SimpleNamespace(qty=q) for s, q in sleeves.items()},
        _drift_seen={}, _positions_unread=None, now=lambda: NOW, CONTAIN_DRIFT_READ=True,
        _halt_entries=lambda kind, reason, detail=None: halts.append((kind, detail)))
    return eng, halts


def two_minutes(eng):
    Engine._check_drift(eng)
    Engine._check_drift(eng)  # only a difference seen on two minutes in a row is drift


def test_unbooked_shares_are_signed_per_symbol():
    d = daily(rec("B", "buy", 23), rec("C", "sell", 10, booked=4), rec("D", "buy", 5, booked=5),
              rec("E", "buy", 8, waived=8), rec("B", "buy", 2, booked=1))
    assert LiveDaily.unbooked_shares(d) == {"B": 24.0, "C": -6.0}
    assert LiveDaily.unbooked_shares(SimpleNamespace(om=None)) == {}


def test_an_own_fill_whose_activity_lags_is_not_drift():
    eng, halts = engine({"B": {"qty": "23"}}, {}, daily(rec("B", "buy", 23)))
    two_minutes(eng)
    assert halts == []


def test_an_own_sale_whose_activity_lags_is_not_drift():
    eng, halts = engine({"C": {"qty": "4"}}, {"C": 10.0}, daily(rec("C", "sell", 6)))
    two_minutes(eng)
    assert halts == []


def test_a_difference_beyond_the_unbooked_shares_is_still_drift():
    eng, halts = engine({"B": {"qty": "30"}}, {}, daily(rec("B", "buy", 23)))  # 7 shares nobody of ours bought
    two_minutes(eng)
    assert halts == [("drift", {"diffs": {"B": {"engine": 23.0, "broker": 30.0}}})]


def test_without_the_unbooked_shares_the_lagging_fill_halts_entries():
    """The teeth: the check as before (the path's unbooked shares not counted) halts entries for drift."""
    d = daily(rec("B", "buy", 23))
    d.unbooked_shares = lambda: {}
    eng, halts = engine({"B": {"qty": "23"}}, {}, d)
    two_minutes(eng)
    assert halts == [("drift", {"diffs": {"B": {"engine": 0, "broker": 23}}})]
