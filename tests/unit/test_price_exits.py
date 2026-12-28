"""Custom's stop loss and take profit (addenda/price_exits.md): one function for the replay, side runs and the live
path. Off is exactly the run without them; on, a close at the level sells the holding at the next close, any weekday."""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from test_live_daily import I0, I1, NY, POL, Harness, _stamped_store, reference, venue_fills, venue_orders
from test_live_daily import data as _data
from test_side_runs import Server, _any_time_of_day, custom, evening  # noqa: F401  (the autouse fixture too)
from test_side_runs import fx as _fx

from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import decide_after_close, has_price_exits, momentum_limits, price_exits, run_daily
from kaibot.evaluation import side_runs as sr
from kaibot.strategies import momentum as mom

data, fx = _data, _fx  # the fixtures of the two parity suites
TREND = mom.VERSIONS["trend_momentum"]
BOTH = replace(TREND, stop_loss=0.05, take_profit=0.08)


def builder(s):
    return ld.live_builder(s, momentum_limits(s, POL, 100.0))


def exits(close, paid=100.0, stop=None, take=None):
    d = SimpleNamespace(_col={"A": 0}, raw_c=np.array([[close]]))
    return price_exits(SimpleNamespace(stop_loss=stop, take_profit=take), d, 0, {"A": (paid, None)})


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
    assert price_exits(BOTH, d, 0, {"A": (100.0, None)}) == {}


# ------------------------------------------------------------------ the exits that look back to the first buy


DAYS = np.arange("2026-01-05", "2026-03-06", dtype="datetime64[D]")
DAYS = DAYS[np.is_busday(DAYS)]


def path(closes, atr=2.0, raw=None):
    """A stock's closes, one a session; bought at the close of session 1 (100) unless the test says otherwise."""
    c = np.asarray(closes, dtype=float)[:, None]
    r = c if raw is None else np.asarray(raw, dtype=float)[:, None]
    return SimpleNamespace(_col={"A": 0}, dates=DAYS[:len(c)], sig_c=c, raw_c=r, px=r, atr20=np.full_like(c, atr))


def last(d, paid=100.0, opened=1, **kw):
    return price_exits(replace(TREND, **kw), d, len(d.dates) - 1, {"A": (paid, str(d.dates[opened]))}).get("A")


def test_the_trailing_stop_follows_the_highest_close_since_the_buy():
    assert last(path([200, 100, 120, 108.1]), trailing_stop=0.10) is None
    assert last(path([200, 100, 120, 108.0]), trailing_stop=0.10) == "trailing_stop"  # 200 was before the buy
    assert last(path([90, 100, 95, 90]), trailing_stop=0.10) == "trailing_stop"  # the buy's own close counts


def test_a_split_is_not_a_fall():
    d = path([50, 50, 60, 58], raw=[100, 100, 120, 58])  # two for one before the last session: paid 50 a share now
    assert last(d, paid=50.0, trailing_stop=0.10) is None and last(d, paid=50.0, stop_loss=0.10) is None
    assert last(path([50, 50, 60, 54], raw=[100, 100, 120, 54]), paid=50.0, trailing_stop=0.10) == "trailing_stop"


def test_no_loss_after_a_gain():
    assert last(path([100, 100, 110, 100.0]), break_even=0.10) == "break_even"
    assert last(path([100, 100, 109.9, 90]), break_even=0.10) is None  # it never was up enough
    assert last(path([100, 100, 110, 100.1]), break_even=0.10) is None


def test_the_stop_by_its_own_swings_is_fixed_at_the_buy():
    d = path([100, 100, 97, 94.0])
    d.atr20[1:] = 50.0  # it got jumpy after the buy: its stop stays three times 2% below
    assert last(d, stop_swings=3) == "stop_swings"
    assert last(path([100, 100, 97, 94.1]), stop_swings=3) is None
    assert last(path([100, 50]), opened=0, stop_swings=3) is None  # no session before the buy: not known, no sale


def test_the_longest_time_held_counts_to_the_sale():
    flat = [100] * 12
    got = [last(path(flat[:n]), max_hold=5) for n in range(2, 9)]
    assert got == [None] * 4 + ["max_hold"] * 3  # bought in session 1, sold at the close of session 6
    assert price_exits(replace(TREND, max_hold=2, trailing_stop=0.01, stop_swings=1, break_even=0.01), path(flat), 11,
                       {"A": (100.0, None)}) == {}  # since when is not known: only the price paid can sell


def test_the_first_reason_that_holds_is_named():
    d = path([100, 100, 130, 80])
    every = {"stop_loss": 0.1, "stop_swings": 3, "break_even": 0.1, "trailing_stop": 0.1, "max_hold": 2}
    for name in ("stop_loss", "stop_swings", "break_even", "trailing_stop", "max_hold"):
        assert last(d, **every) == name
        every.pop(name)


def test_min_hold_stops_the_ranking_only(data):
    s = replace(TREND, trend_exit=False, min_hold=10, market_filter=False)
    k = next(k for k in range(I0, I1) if s.decision_day(data.day(k), data.day(k + 1)))
    ctx_day, view = data.day(k + 1), data.view(k)
    order = mom.ranking(*s.signals(view)[:2])
    bad = data.symbols[int(order[-1])]
    out = next(data.symbols[j] for j in range(len(data.symbols)) if j not in set(order.tolist()) and j != data.spy)
    since = lambda n: str(data.day(k + 1 - n))  # noqa: E731  (n sessions held at the close it would be sold at)

    def sells(sym, n, strategy=s):
        tl = decide_after_close(strategy, data, k, ctx_day, {sym: 1.0}, {sym: (100.0, since(n))})
        return tl.features["sell"].get(sym)

    assert sells(bad, 9) is None and sells(bad, 10) == "rank" and sells(bad, 9, TREND)

    def reading(n, strategy=s):  # R54-WEB-1: "met" is the page's "sells at the next close"
        tl = decide_after_close(strategy, data, k, ctx_day, {bad: 1.0}, {bad: (100.0, since(n))})
        return tl.features["sell_when"][bad][0]

    young, old, plain = reading(9), reading(10), reading(9, replace(s, min_hold=None))
    assert young["met"] is False and young["min_hold"] == 10 and young["reading"] == old["reading"] > old["threshold"]
    assert old["met"] is plain["met"] is True and old == plain and "min_hold" not in old
    assert sells(out, 2) == "rank"  # out of the index or the owner's stocks: sold whatever its age
    broken = next((data.symbols[int(j)] for j in order if TREND.signals(view)[2](int(j))), None)
    assert broken is None or sells(broken, 2, replace(s, trend_exit=True)) in ("trend", "gap")


def test_min_hold_keeps_a_stock_without_a_score_today(data, monkeypatch):
    """Still in the universe, but its signal gives none (own_rule's "dip in a rising trend" without a dip)."""
    s = replace(TREND, trend_exit=False, min_hold=10, market_filter=False)
    k = next(k for k in range(I0, I1) if s.decision_day(data.day(k), data.day(k + 1)))
    score, ok, sell_if = s.signals(data.view(k))
    j = int(mom.ranking(score, ok)[0])
    score = np.where(np.arange(len(score)) == j, np.nan, score)
    monkeypatch.setattr(type(s), "signals", lambda self, v: (score, ok, sell_if))
    for n, want in ((9, None), (10, "rank")):
        lot = {data.symbols[j]: (100.0, str(data.day(k + 1 - n)))}
        tl = decide_after_close(s, data, k, data.day(k + 1), {data.symbols[j]: 1.0}, lot)
        assert tl.features["sell"].get(data.symbols[j]) == want


@pytest.mark.parametrize("n", [50, 200])
def test_the_trend_exit_uses_the_chosen_average(data, n):
    s = replace(TREND, trend_days=n)
    v = data.view(I1)
    c = data.sig_c[I1 - n + 1:I1 + 1]
    broken = s.signals(v)[2]
    for j in np.flatnonzero(data.ok[I1])[:40]:
        if broken(int(j)) != "gap":
            assert (broken(int(j)) == "trend") == (not c[-1, j] >= c[:, j].mean())
    sym = next(data.symbols[int(j)] for j in np.flatnonzero(data.ok[I1]))
    assert s.readings(v, data.col(sym), "x")[0]["window_days"] == n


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


MANY = replace(TREND, trailing_stop=0.05, break_even=0.03, stop_swings=3, max_hold=30, min_hold=8, trend_days=50)


def test_the_live_path_and_the_replay_agree_on_every_exit(data, tmp_path):
    ref = reference(data, MANY, builder(MANY))
    h = Harness(data, MANY, builder(MANY), tmp_path)
    h.run()
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)
    why = {w for *_, b in h.journal.entries(kinds=("md_decision",)) for w in (b.get("exits") or {}).values()}
    assert why >= {"trailing_stop", "break_even", "max_hold"}, why


@pytest.mark.parametrize("where", ["after_decision", "after_send", "before_booking"])
def test_a_restart_sells_once(data, tmp_path, where):
    ref = reference(data, BOTH, builder(BOTH))
    days = {i for i, _ in sorted(expected_exits(data, ref, BOTH))[:4]}
    h = Harness(data, BOTH, builder(BOTH), tmp_path, crash={where: days})
    h.run()
    assert h.restarts == len(days)
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)


class Down(Harness):
    """The engine is down in the sending window of these sessions."""
    days: frozenset = frozenset()

    def build(self):
        super().build()
        send = self.live.send
        self.live.send = lambda day: None if self.d.index_of(day) in self.days else send(day)


def test_a_missed_window_never_cancels_a_stop(data, tmp_path):
    decided = [b for b in _decisions(data, BOTH, tmp_path / "a", frozenset()) if b.get("exits")]
    fills = [data.index_of(np.datetime64(b["fill_session"]).astype(object)) for b in decided]
    days = frozenset(i for i in fills if i < I1)
    assert len(days) > 5
    recovered = 0
    for i in sorted(days)[:6]:
        (tmp_path / f"m{i}").mkdir()
        h = Down(data, BOTH, builder(BOTH), tmp_path / f"m{i}")
        h.days = frozenset({i})
        h.run()
        dec = {b["fill_session"]: b for *_, b in h.journal.entries(kinds=("md_decision",))}
        due = dec[str(data.day(i))]["exits"]
        recovered += sum(s not in (dec[str(data.day(i + 1))].get("exits") or {}) for s in due)
        sold = {f[1] for f in venue_fills(h.broker) if f[0] == str(data.day(i + 1)) and f[2] == "sell"}
        assert due and set(due) <= sold
    assert recovered  # the case of the review: the next close is back above the level


def _decisions(data, s, path, days):
    path.mkdir()
    h = Down(data, s, builder(s), path)
    h.days = days
    h.run()
    return [b for *_, b in h.journal.entries(kinds=("md_decision",))]


def test_the_view_reaches_back_to_the_buy(monkeypatch):
    k = date(2028, 12, 1)
    assert ld.view_since(k, []) is None and ld.view_since(k, [None, "2027-12-01"]) is None
    assert ld.view_since(k, ["2028-01-03", "2026-12-30"]) == date(2026, 10, 31)
    asked = []

    class Load:
        view_from = None

        def __call__(self, day, now):
            asked.append(self.view_from)
            return SimpleNamespace(stocks=[])

    lots = {"A": (100.0, "2028-11-01", None)}
    live = object.__new__(ld.LiveDaily)
    live.load, live._data, live._since, live._narrowed = Load(), {}, None, (None, None, None)
    live.account = SimpleNamespace(lots=lambda name: lots)
    live.view_key, live.profile_view = (lambda: 1), (lambda d: d)
    live.active = lambda: [SimpleNamespace(name="x", strategy=TREND)]
    live._view(k, None)
    lots["A"] = (100.0, "2026-12-30", None)
    live._view(k, None)  # no exit of the owner's own: the view as it was
    live.active = lambda: [SimpleNamespace(name="x", strategy=BOTH)]
    live._view(k, None)
    live._view(k, None)
    assert asked == [None, date(2026, 10, 31)]


def test_a_side_run_sells_what_the_replay_sells(fx, monkeypatch):
    d, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    srv = Server(custom(d, i0, stop_loss_pct=5, take_profit_pct=8, trailing_stop_pct=6, max_hold_days=20,
                        min_hold_days=8, break_even_pct=4, stop_swings=2.5, trend_exit_days="50"))
    for i in range(i0 + 5, i0 + 41, 5):  # several evenings, so the exits cross the saved state
        evening(srv, d, i)
    rule, pol, p = sr.rule_for(srv.runs[1], srv.runs[1]["versions"][0], False)
    s = rule.strategy
    assert (s.stop_loss, s.take_profit, s.trailing_stop, s.max_hold, s.min_hold, s.break_even, s.stop_swings,
            s.trend_days) == (0.05, 0.08, 0.06, 20, 8, 0.04, 2.5, 50)
    ref = run_daily(rule.strategy, pr.profile_view(p, d), pol, i0, i0 + 40, equity0=25_000.0, builder=rule.builder,
                    keep_open=True)
    fills = [(x["symbol"], x["side"], x["qty"]) for day in srv.days[1] for x in day["ledger"] if x["kind"] == "fill"]
    assert any(f["side"] == "sell" for f in ref.fills)
    assert fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]


def test_a_side_run_asks_for_a_view_back_to_its_oldest_buy(fx, monkeypatch):
    d, i0 = fx
    monkeypatch.setattr(ld.StoreLoader, "LOOKBACK_DAYS", 5)

    class Load:
        view_from = "unset"

        def __call__(self, day, now):
            asked.append(self.view_from)
            return ld.as_of(d, d.index_of(day))

    for kw, wants in (({"stop_loss_pct": 40}, True), ({}, False)):
        asked: list = []
        srv = Server(custom(d, i0, **kw))
        evening(srv, d, i0 + 6, loader=Load())  # buys on the way
        first = min(p["entry"] for p in srv.runs[1]["state"]["positions"])
        asked.clear()
        evening(srv, d, i0 + 7, loader=Load())
        assert asked == [date.fromisoformat(first) - timedelta(days=60) if wants else None]


def test_a_longer_view_is_judged_over_the_usual_days_only(tmp_path, monkeypatch, caplog):
    """One old bad bar of SPY or of a held stock must not stop every decision, nor take that stock's stops away."""
    monkeypatch.setattr(ld.StoreLoader, "LOOKBACK_DAYS", 300)

    def edit(sym, df):
        if sym in ("SPY", "P24"):
            df.loc[20, "h"] = df.loc[20, "l"] / 2  # impossible: the high below the low
        return df

    uni, d = _stamped_store(tmp_path, edit=edit)
    k = d.day(len(d.dates) - 1)
    now = datetime.combine(k, time(20, 30), NY).astimezone(UTC)
    load = ld.StoreLoader(tmp_path, uni, mode="today")
    usual = load(k, now)
    assert "read for a stock held that long" not in caplog.text
    load.view_from = d.day(2)
    longer = load(k, now)
    assert longer.dates[0] == d.dates[2] < usual.dates[0] and "P24" in longer._col and not longer.dropped
    assert "read for a stock held that long" in caplog.text and "SPY" in caplog.text
