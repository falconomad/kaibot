"""Fourth audit E-2 (#1193), E-9 (#1194): the target loop reads the clock before every order and sends nothing at or
after the send window's end; the pass cap withholds buys beyond it. The probe of the audit
(audit4/E_probe_window.py): 54 buys at 4.9 s each from 15:56:07 sent 44 after 15:57 and 7 after the 16:00 close
(the probe stamps the answer; here the arrival)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from kaibot.broker.protocol import OrderRequest
from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.orders import OrderManager
from kaibot.engine.targets import CAP_REACHED, WINDOW_OVER, PassCap, Target, reconcile_targets
from kaibot.risk import profiles

NY = ZoneInfo("America/New_York")


class J:
    def __init__(self):
        self.rows = []

    def append(self, kind, body):
        self.rows.append((len(self.rows), None, kind, dict(body)))
        return len(self.rows)

    def entries(self, kinds=None):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


class Slow:
    """A venue that answers each submit after `per_s` seconds of the shared clock."""

    def __init__(self, clock, per_s):
        self.clock, self.per_s, self.sent = clock, per_s, []

    def submit(self, o: OrderRequest):
        self.sent.append((self.clock[0], o))  # the moment the order reaches the venue
        self.clock[0] += timedelta(seconds=self.per_s)
        return {"id": f"v-{o.client_order_id}", "client_order_id": o.client_order_id, "status": "accepted",
                "qty": str(o.qty), "filled_qty": "0", "symbol": o.symbol, "side": o.side}


def at(hh, mm, ss=0, day=16):
    return datetime(2026, 12, day, hh, mm, ss, tzinfo=NY).astimezone(UTC)


WINDOW_END = at(15, 57)


def run(n, per_s, start, *, until=WINDOW_END, close="16:00", held=None, side="buy", cap=None, per_order=True):
    clock = [start]
    b = Slow(clock, per_s)
    om = OrderManager(b, J(), lambda: clock[0])
    h, m = map(int, close.split(":"))
    pol = ExecutionPolicy("near_close", close=datetime(2026, 12, 16, h, m).time())
    tg = [Target("trend_momentum", f"S{i:03d}", 0 if side == "sell" else 10, "buy") for i in range(n)]
    res = reconcile_targets(om, pol, tg, held or {}, now=clock[0], session="2026-12-16", run=1, sells_first=False,
                            clock=(lambda: clock[0]) if per_order else None, until=until, cap=cap)
    return res, b


@pytest.mark.parametrize("per_s,n", [(4.9, 54), (20.0, 30)])
def test_a_slow_pass_sends_nothing_after_the_window_and_withholds_the_rest(per_s, n):
    res, b = run(n, per_s, at(15, 56, 7))
    assert b.sent and all(t < at(15, 57) for t, _ in b.sent), "an order left at or after 15:57 ET"
    assert len(res.sent) == len(b.sent) and len(res.sent) + len(res.withheld) == n
    assert res.withheld and all(why.startswith(WINDOW_OVER) and side == "buy" for _, side, why in res.withheld)
    assert not res.skipped  # withheld, not skipped: carried by the caller's rules, no attempt number used


def test_before_the_fix_the_probe_sent_after_the_close():
    """The planted bug: without `until` (the old loop, one `now` for the pass) the same pass sends after 16:00."""
    res, b = run(54, 4.9, at(15, 56, 7), until=None, per_order=False)
    assert len(res.sent) == 54 and sum(t >= at(16, 0) for t, _ in b.sent) == 6


def test_a_pass_on_time_sends_everything():
    res, b = run(54, 1.5, at(15, 50, 7))
    assert len(res.sent) == 54 and not res.withheld


def test_sales_stop_at_the_window_too_and_keep_their_stop():
    released = []

    class Stops:
        def release(self, key, left):
            released.append(key)
            return True

    clock = [at(15, 56, 30)]
    b = Slow(clock, 10.0)
    om = OrderManager(b, J(), lambda: clock[0])
    tg = [Target("r", f"S{i}", 0, "exit") for i in range(6)]
    res = reconcile_targets(om, ExecutionPolicy("near_close"), tg, {("r", f"S{i}"): 5.0 for i in range(6)},
                            now=clock[0], session="2026-12-16", run=1, stops=Stops(), clock=lambda: clock[0],
                            until=at(15, 57))
    assert [t for t, _ in b.sent] == [at(15, 56, 30), at(15, 56, 40), at(15, 56, 50)]
    assert [k[1] for k, side, _ in res.withheld] == ["S3", "S4", "S5"]
    assert {side for _, side, _ in res.withheld} == {"sell"}
    assert released == [("r", "S0"), ("r", "S1"), ("r", "S2")], "a withheld sale's stop was released"


def test_a_slow_stop_release_does_not_let_the_sale_out_late():
    clock = [at(15, 56, 50)]

    class SlowStops:
        def release(self, key, left):
            clock[0] += timedelta(seconds=15)  # the cancel of the stop took 15 s
            return True

    b = Slow(clock, 1.0)
    om = OrderManager(b, J(), lambda: clock[0])
    res = reconcile_targets(om, ExecutionPolicy("near_close"), [Target("r", "X", 0, "exit")], {("r", "X"): 5.0},
                            now=clock[0], session="2026-12-16", run=1, stops=SlowStops(), clock=lambda: clock[0],
                            until=at(15, 57))
    assert not b.sent and [(k[1], s) for k, s, _ in res.withheld] == [("X", "sell")]


def test_an_early_close_window():
    res, b = run(20, 10.0, at(12, 56, 7, day=24), until=at(12, 57, day=24), close="13:00")
    assert len(b.sent) == 6 and all(t < at(12, 57, day=24) for t, _ in b.sent)
    assert len(res.withheld) == 14


def test_a_pass_after_the_window_sends_nothing():
    """A Mac that froze mid-pass and woke after the close: nothing more goes out."""
    res, b = run(5, 1.0, at(16, 30))
    assert not b.sent and len(res.withheld) == 5


def test_the_research_path_is_unchanged_without_a_clock():
    clock = [at(15, 56, 7)]
    b = Slow(clock, 4.9)
    om = OrderManager(b, J(), lambda: clock[0])
    res = reconcile_targets(om, ExecutionPolicy("near_close"), [Target("r", f"S{i}", 1) for i in range(5)], {},
                            now=clock[0], session="2026-12-16", run=1)
    assert len(res.sent) == 5 and not res.withheld


# ---------------------------------------------------------------- E-9 (#1194): the pass cap
def test_the_cap_withholds_buys_beyond_its_order_count():
    cap = PassCap(10, float("inf"))
    res, b = run(15, 0.1, at(15, 50, 7), cap=cap)
    assert len(b.sent) == 10 and cap.sent == 10
    assert len(res.withheld) == 5 and all(w.startswith(CAP_REACHED) for _, _, w in res.withheld)
    assert cap.hit == [f"S{i:03d}" for i in range(10, 15)]


def test_the_cap_withholds_buys_beyond_its_value_and_never_a_sale():
    cap = PassCap(100, 1000.0, lambda s: 30.0)  # 10 shares at $30: $300 an order; 3 fit
    res, b = run(5, 0.1, at(15, 50, 7), cap=cap)
    assert len(b.sent) == 3 and len(res.withheld) == 2
    cap2 = PassCap(1, 1.0, lambda s: 30.0)
    res, b = run(4, 0.1, at(15, 50, 7), side="sell", held={("trend_momentum", f"S{i:03d}"): 10.0 for i in range(4)},
                 cap=cap2)
    assert len(b.sent) == 4 and not res.withheld and cap2.sent == 4


def test_the_cap_counts_an_unknown_price_as_no_value():
    cap = PassCap(100, 1.0, lambda s: None)
    res, b = run(3, 0.1, at(15, 50, 7), cap=cap)
    assert len(b.sent) == 3 and cap.value == 0


def test_the_cap_is_read_from_the_profiles(tmp_path):
    assert profiles.pass_cap() == (120, 1.5)
    p = tmp_path / "p.yaml"
    p.write_text("multi_day: {}\n")
    assert profiles.pass_cap(p) == profiles.PASS_CAP_DEFAULT
    for bad in ("{max_orders: 0}", "{max_turnover: -1}", "{max_orders: 1.5}", "{max_turnover: true}"):
        p.write_text(f"multi_day: {{pass_cap: {bad}}}\n")
        with pytest.raises(ValueError):
            profiles.pass_cap(p)
