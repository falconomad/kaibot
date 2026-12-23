"""Custom's stop loss and take profit (docs/prereg/price_exits.md): one function for the replay, side runs and the live
path. Off is exactly the run without them; on, a close at the level sells the holding at the next close, any weekday."""

from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from test_live_daily import I0, I1, POL, Harness, reference, venue_fills, venue_orders
from test_live_daily import data as _data
from test_side_runs import Server, custom, evening
from test_side_runs import fx as _fx

from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import has_price_exits, momentum_limits, price_exits, run_daily
from kaibot.evaluation import side_runs as sr
from kaibot.strategies import momentum as mom

data, fx = _data, _fx  # the fixtures of the two parity suites
TREND = mom.VERSIONS["trend_momentum"]
BOTH = replace(TREND, stop_loss=0.05, take_profit=0.08)


def builder(s):
    return ld.live_builder(s, momentum_limits(s, POL, 100.0))


def exits(close, paid=100.0, stop=None, take=None):
    d = SimpleNamespace(_col={"A": 0}, raw_c=np.array([[close]]))
    return price_exits(SimpleNamespace(stop_loss=stop, take_profit=take), d, 0, {"A": paid})


@pytest.mark.parametrize("close,stop,take,want", [
    (92.0, 0.08, None, "stop_loss"), (92.01, 0.08, None, None), (91.0, 0.08, 0.2, "stop_loss"),
    (120.0, 0.08, 0.2, "take_profit"), (119.99, None, 0.2, None), (150.0, 0.08, None, None), (50.0, None, 0.2, None),
    (50.0, None, None, None), (math.nan, 0.08, 0.2, None), (0.0, 0.08, None, None)])
def test_the_level_is_judged_on_the_close(close, stop, take, want):
    assert exits(close, stop=stop, take=take) == ({"A": want} if want else {})


@pytest.mark.parametrize("paid", [33.33, 0.07, 1234.56, 101.1])
@pytest.mark.parametrize("pct", [1, 7, 8.5, 33, 50])
def test_a_close_exactly_at_the_level_counts(paid, pct):
    assert exits(paid * (100 - pct) / 100, paid, stop=pct / 100) == {"A": "stop_loss"}
    assert exits(paid * (100 + pct) / 100, paid, take=pct / 100) == {"A": "take_profit"}


@pytest.mark.parametrize("paid", [0.0, math.nan])
def test_no_price_paid_or_no_column_is_no_sale(paid):
    assert exits(50.0, paid, stop=0.08) == {}
    d = SimpleNamespace(_col={}, raw_c=np.array([[50.0]]))
    assert price_exits(BOTH, d, 0, {"A": 100.0}) == {}


def test_every_registered_rule_has_them_off():
    assert not any(has_price_exits(s) for s in mom.VERSIONS.values())


def expected_exits(data, run, strategy):
    """Recomputed from the venue's own fills and the raw closes: (session of the sale, symbol)."""
    col = {s: j for j, s in enumerate(data.symbols)}
    pos: dict[str, tuple[float, float]] = {}  # symbol -> (shares, what they cost)
    fills, out = venue_fills(run.broker), set()
    for i in range(I0, I1):
        for _, sym, side, qty, price in (f for f in fills if f[0] == str(data.day(i))):
            q, c = pos.get(sym, (0.0, 0.0))
            pos[sym] = (q + qty, c + qty * price) if side == "buy" else (q - qty, c * (q - qty) / q)
        for sym, (q, c) in pos.items():
            px = data.raw_c[i, col[sym]]
            if q > 1e-9 and (px <= c / q * (1 - strategy.stop_loss) or px >= c / q * (1 + strategy.take_profit)):
                out.add((i + 1, sym))
    return out


def test_the_replay_sells_at_the_next_close_on_any_weekday(data):
    ref = reference(data, BOTH, builder(BOTH))
    plain = reference(data, TREND, builder(TREND))
    want = expected_exits(data, ref, BOTH)
    day = {str(data.day(i)): i for i in range(I0, I1 + 1)}
    sold = {(day[d], sym) for d, sym, side, *_ in venue_fills(ref.broker) if side == "sell"}
    assert len(want) > 10 and want <= sold
    assert len({data.day(i).weekday() for i, _ in want} - {2}) >= 3  # not only the rule's own day, the Wednesday
    assert venue_fills(ref.broker) != venue_fills(plain.broker)


def test_off_is_the_run_without_them(data):
    off = replace(TREND, stop_loss=None, take_profit=None)
    assert venue_fills(reference(data, off, builder(off)).broker) == \
        venue_fills(reference(data, TREND, builder(TREND)).broker)
    far = replace(TREND, stop_loss=0.5, take_profit=5.0)  # levels never reached: the same run
    assert venue_fills(reference(data, far, builder(far)).broker) == \
        venue_fills(reference(data, TREND, builder(TREND)).broker)


def test_the_live_path_sells_what_the_replay_sells(data, tmp_path):
    ref = reference(data, BOTH, builder(BOTH))
    h = Harness(data, BOTH, builder(BOTH), tmp_path)
    h.run()
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)
    dec = [b for *_, b in h.journal.entries(kinds=("md_decision",))]
    assert len(dec) == I1 - I0 + 2 and len({b["session"] for b in dec}) == len(dec)  # one record an evening
    rest = [b for b in dec if b.get("note") == "not a decision day"]
    assert rest and all(b["target"] is None for b in rest) and any(b.get("exits") for b in rest)
    said = [b for k, b in h.events if k == "multi_day_price_exit"]
    assert [b["sell"] for b in said] == [b["exits"] for b in dec if b.get("exits")]
    shown = {b["session"] for k, b in h.events if k == "multi_day_decision"}
    assert not shown & {b["session"] for b in rest}  # the dashboard's plan stays the last decision


@pytest.mark.parametrize("where", ["after_decision", "after_send", "before_booking"])
def test_a_restart_sells_once(data, tmp_path, where):
    ref = reference(data, BOTH, builder(BOTH))
    days = {i for i, _ in sorted(expected_exits(data, ref, BOTH))[:4]}
    h = Harness(data, BOTH, builder(BOTH), tmp_path, crash={where: days})
    h.run()
    assert h.restarts == len(days)
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)


def test_a_side_run_sells_what_the_replay_sells(fx, monkeypatch):
    d, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    srv = Server(custom(d, i0, stop_loss_pct=5, take_profit_pct=8))
    for i in range(i0 + 5, i0 + 41, 5):  # several evenings, so the exits cross the saved state
        evening(srv, d, i)
    rule, pol, p = sr.rule_for(srv.runs[1], srv.runs[1]["versions"][0], False)
    assert (rule.strategy.stop_loss, rule.strategy.take_profit) == (0.05, 0.08)
    ref = run_daily(rule.strategy, pr.profile_view(p, d), pol, i0, i0 + 40, equity0=25_000.0, builder=rule.builder,
                    keep_open=True)
    fills = [(x["symbol"], x["side"], x["qty"]) for day in srv.days[1] for x in day["ledger"] if x["kind"] == "fill"]
    assert any(f["side"] == "sell" for f in ref.fills)
    assert fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]
