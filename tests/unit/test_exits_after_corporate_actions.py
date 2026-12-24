"""The owner's own exits (addenda/price_exits.md, Amendment 3) when the ledger and the evening's prices do not know the
same splits, and after a stock merger."""

from __future__ import annotations

import dataclasses
from dataclasses import replace

import numpy as np
import pytest
from test_live_daily import I0, RID, Harness, SimAccount, reference, venue_fills, venue_orders
from test_live_daily import data as _data
from test_price_exits import DAYS, TREND, builder
from test_side_runs import Server, _any_time_of_day, custom, evening  # noqa: F401  (the autouse fixture too)
from test_side_runs import fx as _fx

from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import DailyData, _venue_actions, price_exits, run_daily, split_basis, split_notes
from kaibot.engine.ledger import Basis, Ledger
from kaibot.evaluation import side_runs as sr

data, fx = _data, _fx
R = "trend_momentum"


class Prices:
    """A stock's raw closes, one a session, with its splits: {row: new shares per old}."""

    def __init__(self, raw, splits=None, atr=2.0, sym="A"):
        r = np.asarray(raw, dtype=float)[:, None]
        self.split = np.ones_like(r)
        for i, x in (splits or {}).items():
            self.split[i, 0] = x
        after = np.array([np.prod(self.split[i + 1:, 0]) for i in range(len(r))])
        self._col, self.dates, self.raw_c, self.px = {sym: 0}, DAYS[:len(r)], r, r
        self.sig_c, self.atr20 = r / after[:, None], np.full_like(r, atr)

    def day(self, i):
        return self.dates[i].astype(object)

    def split_at(self, i, j):
        return float(self.split[i, j])


def day(i):
    return str(DAYS[i])


def fold(*entries):
    return Ledger.fold([("run", {"run_id": 1, "amount": 1e5}), *((k, {"run_id": 1, **b}) for k, b in entries)]).book(1)


def buy(i, qty=10, px=100.0, sym="A"):
    return "fill", {"strategy": R, "symbol": sym, "side": "buy", "qty": qty, "px": px, "session": day(i)}


def part(i, qty, px, sym="A"):
    return "fill", {"strategy": R, "symbol": sym, "side": "sell", "qty": qty, "px": px, "session": day(i),
                    "purpose": "half_stop"}


def split(i, ratio, sym="A"):
    return "split", {"symbol": sym, "ex_date": day(i), "ratio": ratio, "ref": f"split:{sym}:{day(i)}:{ratio:g}"}


def merger(i, ratio, qty, new="B", old="A"):
    return "stock_merger", {"symbol": old, "new_symbol": new, "ex_date": day(i), "ratio": ratio, "qty": qty,
                            "ref": f"m{i}"}


def close(i, px, sym="A"):
    return "mark", {"session": day(i), "prices": {f"{R}|{sym}": px}}


def judge(book, d, **kw):
    return price_exits(replace(TREND, **kw), d, len(d.dates) - 1, book.lots(R))


ANY = {"stop_loss": 0.25, "take_profit": 0.5, "trailing_stop": 0.2, "break_even": 0.05, "stop_swings": 5}


# ------------------------------------------------------------------ a split only one of the two knows


@pytest.mark.parametrize("ratio", [2.0, 0.1, 1.5])
def test_an_unbooked_split_is_no_fall_and_no_rise_and_a_real_one_still_sells(ratio):
    b = fold(buy(1))
    flat = Prices([100, 100, 100 / ratio, 100 / ratio], {2: ratio})
    assert judge(b, flat, **ANY) == {}
    down = Prices([100, 100, 100 / ratio, 74 / ratio], {2: ratio})
    assert judge(b, down, **ANY) == {"A": "stop_loss"}
    booked = fold(buy(1, 20), split(2, ratio))
    for d in (flat, down):
        assert judge(booked, d, **ANY) == judge(b, d, **ANY)  # what it is judged as once the ledger has booked it
    assert split_notes(booked, 0, {}) == {} == split_notes(down, 3, booked.lots(R))
    ok, why = split_notes(down, 3, b.lots(R))["A"]
    assert ok and day(2) in why


def test_a_split_that_is_never_booked_leaves_the_stop_in_force_and_says_so_every_evening():
    b = fold(buy(1))
    raw = [100, 100, *[50.0] * 20]
    for n in range(3, 22):
        d = Prices(raw[:n], {2: 2.0})
        assert judge(b, d, **ANY) == {} and split_notes(d, n - 1, b.lots(R))
    assert judge(b, Prices([*raw, 37.0], {2: 2.0}), **ANY) == {"A": "stop_loss"}


def case(ratio, listed, booked, moved, end, then=1.0):
    """Bought at 100, flat; `end`: the ex-date's close (one basis), `then` times that on the next two."""
    step = ratio if moved else 1.0
    raw = [100, 100, 100, *[100 * end / step], *[100 * end * then / step] * 2]
    return fold(buy(1), *([split(3, ratio)] if booked else [])), Prices(raw, {3: ratio} if listed else {})


@pytest.mark.parametrize("ratio", [2.0, 0.1, 1.5, 1.05])
@pytest.mark.parametrize("listed", [True, False])
@pytest.mark.parametrize("booked", [True, False])
@pytest.mark.parametrize("moved", [True, False])
def test_the_table_of_cases(ratio, listed, booked, moved):
    kw = {"stop_loss": 0.25, "take_profit": 0.4, "trailing_stop": 0.3, "break_even": 0.3}
    if not moved and booked and abs(np.log(ratio)) > np.log(1.2):
        for then in (1.0, 0.6):  # the prices are plainly in the old shares: skipped, and said
            b, d = case(ratio, listed, booked, moved, 1.0, then)
            assert judge(b, d, **kw) == {} and split_notes(d, 5, b.lots(R))["A"][0] is False
        return
    if moved and not booked and not listed and ratio != 1.05:
        return  # nobody knows the split (a known limit)
    b, d = case(ratio, listed, booked, moved, 1.0)
    assert judge(b, d, **kw) == {}
    for end, then in ((1.0, 0.6), (0.6, 1.0)):  # a real fall of 40%, after that day or on it
        if not moved and listed and ratio in (2.0, 1.5) and end < 1:
            continue  # the test below
        b, d = case(ratio, listed, booked, moved, end, then)
        assert judge(b, d, **kw) == {"A": "stop_loss"}, (end, then)
        assert judge(b, d, trailing_stop=0.3) == {"A": "trailing_stop"}
    b, d = case(ratio, listed, booked, moved, 1.0, 1.6)
    assert judge(b, d, **kw) == {"A": "take_profit"}


def test_a_listed_split_and_a_step_that_fits_neither_is_not_judged():
    one = fold(buy(1))
    d = Prices([100, 100, 70, 70, 60], {2: 2.0})  # a split and +40%, or no split and -30%
    assert judge(one, d, **ANY) == {} and split_notes(d, 4, one.lots(R))["A"][0] is False
    assert judge(fold(buy(1), split(2, 2.0)), d, take_profit=0.15) == {"A": "take_profit"}  # booked: 50 paid
    for raw in ([100, 100, 100, 40], [100, 100, 85, 70]):  # no split that day, a fall the day after or both days
        assert judge(one, Prices(raw, {2: 2.0}), **ANY) == {"A": "stop_loss"}


@pytest.mark.parametrize("on,ratio,row", [(2, 1.98, 2), (2, 2.0, 7), (4, 2.0, 2), (2, 2.0, None)])
def test_the_two_records_need_not_be_exactly_the_same(on, ratio, row):
    """A ratio 1% off, a date some sessions apart, or no list at all: 35 evenings later a fall of 60% still sells."""
    b = fold(buy(1), split(on, ratio))
    step = on if row is None else row
    raw = [100.0] * step + [50.0] * 35
    d = Prices(raw, {row: 2.0} if row else {})
    assert judge(b, d, **ANY) == {} and split_notes(d, len(raw) - 1, b.lots(R)) == {}
    assert judge(b, Prices([*raw, 20.0], {row: 2.0} if row else {}), **ANY) == {"A": "stop_loss"}


@pytest.mark.parametrize("ratio,jump", [(1.25, 1.17), (1.5, 1.4), (2.0, 1.7), (0.5, 0.62)])
@pytest.mark.parametrize("listed", [True, False])
def test_a_step_hidden_by_the_days_own_move_keeps_the_stop_off_for_ten_days_at_most(ratio, jump, listed):
    b = fold(buy(1), split(2, ratio))
    px = 100 / ratio * jump
    raw, splits = [100.0, 100.0, *[px] * 25], {2: ratio} if listed else {}
    first = Prices(raw[:4], splits)
    assert judge(b, first, stop_loss=0.25) == {} and split_notes(first, 3, b.lots(R))["A"][0] is False
    late = Prices(raw, splits)
    assert split_notes(late, len(raw) - 1, b.lots(R)) == {}
    fell = {"A": "trailing_stop"} if jump < 0.7 else {}  # the reverse split's day hid a real fall of 38%
    assert judge(b, late, trailing_stop=0.3) == fell and judge(b, late, take_profit=1.0) == {}
    fallen = Prices([*raw, 30 / ratio], splits)
    assert judge(b, fallen, stop_loss=0.45) == {"A": "stop_loss"} == judge(b, fallen, stop_loss=0.45, take_profit=1.0)


def test_a_list_a_day_early_and_a_halt_on_the_ex_date():
    one = fold(buy(1))
    early = [100, 100, 100, 50, 50]
    for n in (3, 4, 5):
        assert judge(one, Prices(early[:n], {2: 2.0}), **ANY) == {}
    assert judge(one, Prices([*early, 34], {2: 2.0}), trailing_stop=0.3) == {"A": "trailing_stop"}
    d = Prices([100, 100, np.nan, 50, 50], {2: 2.0})
    d.px = np.array([100, 100, 100, 50, 50], float)[:, None]
    assert judge(one, d, **ANY) == {} and split_notes(d, 4, one.lots(R))["A"][0]


def test_after_a_stop_sold_half_a_split_the_list_lacks_divides_that_close_too():
    b = fold(buy(1, 20), part(2, 10, 74), split(3, 2.0))
    assert judge(b, Prices([100, 100, 74, 37]), stop_loss=0.25, trailing_stop=0.25) == {}
    assert judge(b, Prices([100, 100, 74, 27]), stop_loss=0.25) == {"A": "stop_loss"}


def test_shares_added_after_a_split_that_is_not_booked_yet():
    b = fold(buy(1), buy(2, 20, 50.0))  # 10 at 100, then 20 at 50 on the ex-date: 50 a new share
    booked = fold(buy(1), buy(2, 20, 50.0), split(2, 2.0))
    assert booked.lots(R)["A"][0] == pytest.approx(50.0)
    for px, want in ((50, {}), (68, {}), (71, {"A": "take_profit"}), (39, {}), (37, {"A": "stop_loss"})):
        d = Prices([100, 100, 50, px], {2: 2.0})
        assert judge(b, d, take_profit=0.4, stop_loss=0.25) == want == judge(booked, d, take_profit=0.4, stop_loss=0.25)


def test_shares_sold_after_a_split_that_is_not_booked_yet():
    sold = ("fill", {**buy(3)[1], "side": "sell", "qty": 5, "px": 50.0})
    for entries in ([buy(1)], [buy(1), buy(2, 20, 50.0)]):  # still 50 a new share
        b = fold(*entries, sold)
        for px, want in ((68, {}), (71, {"A": "take_profit"}), (39, {}), (37, {"A": "stop_loss"})):
            assert judge(b, Prices([100, 100, 50, px], {2: 2.0}), take_profit=0.4, stop_loss=0.25) == want


def test_a_booked_split_of_a_later_day():
    b = fold(buy(1), split(3, 2.0))  # the decision after session 2, taken once the split of session 3 is booked
    d = Prices([100, 100, 100])
    assert judge(b, d, **ANY) == {} and split_notes(d, 2, b.lots(R)) == {}
    assert judge(b, Prices([100, 100, 75.0]), **ANY) == {"A": "stop_loss"}
    old = Prices([100, 100, 100, 100])  # the ex-date is past and the prices are still in the old shares
    assert judge(b, old, **ANY) == {} and judge(b, old, max_hold=4, **ANY) == {}
    assert judge(b, old, max_hold=3, **ANY) == {"A": "max_hold"}  # goes by no price


def test_which_splits_a_holding_knows():
    first = split(2, 2.0)
    assert fold(buy(1), first, buy(3)).lots(R)["A"][3] == Basis(day(1), ((day(2), 2.0),), None, ((day(3), 1 / 3),))
    assert fold(buy(1), first, ("fill", {**buy(3)[1], "side": "sell", "qty": 20}), buy(4)).lots(R)["A"][3].splits == ()
    assert fold(buy(2), first).lots(R)["A"][3].splits == ()  # bought on the ex-date: new shares already
    late = fold(buy(1, sym="C"), buy(1), ("split", {**first[1]}))
    assert late.lots(R)["C"][3].splits == ()
    # a book taken over from the record is in the shares of its last close
    b = Ledger.fold([("run", {"run_id": 1, "amount": 1e5, "closes": [{"session": day(5)}]}),
                     ("position", {"run_id": 1, "strategy": R, "symbol": "A", "qty": 20, "px": 50.0,
                                   "session": day(1)})]).book(1)
    d = Prices([100, 100, 50, 50, 50, 50, 50], {2: 2.0})
    assert judge(b, d, **ANY) == {} and split_notes(d, 6, b.lots(R)) == {}
    assert split_basis(d, 6, 0, Basis()).rate == 1.0
    assert fold(buy(1), buy(2, 30)).lots(R)["A"][3].trades == ((day(2), 0.75),)


# ------------------------------------------------------------------ the whole path


STOP = replace(TREND, stop_loss=0.25, trailing_stop=0.3)
AT = I0 + 21  # the ex-date


def with_split(d, sym, i, ratio, listed=True):
    kw = {f.name: getattr(d, f.name) for f in dataclasses.fields(d)}
    j = d.col(sym)
    for k in ("raw_o", "raw_c", "raw_h", "raw_l", "raw_v", "v_first", "v_last"):
        kw[k] = np.array(kw[k], float)
        kw[k][i:, j] *= ratio if "v" in k else 1 / ratio
    kw["split"] = np.ones(d.raw_c.shape)
    if listed:
        kw["split"][i, j] = ratio
    return DailyData(**kw)


class Late(Harness):
    """The venue splits the shares at the ex-date's open; the ledger books it `lag` sessions later. `blind`: the
    evening's prices of the ex-date do not list the split yet."""

    sym, lag, blind, ratio = "", 0, None, 2.0

    def build(self):
        super().build()
        if self.blind is not None:
            load = self.live.load
            self.live.load = lambda k, now: ld.as_of(self.blind, self.blind.index_of(k)) \
                if k == self.d.day(AT) else load(k, now)

    def maybe(self, where, i):
        if where == "after_decision" and i == AT + self.lag:
            q, last = self.account.held(self.strategy.name)[self.sym]
            _venue_actions(self.broker, self.sym, split=self.ratio)
            b = {"run_id": RID, "symbol": self.sym, "ex_date": str(self.d.day(AT)), "ratio": self.ratio,
                 "price": last / self.ratio, "ref": f"split:{self.sym}:{self.d.day(AT)}:{self.ratio:g}"}
            self.journal.append("split", b)
            self.account.ledger.apply("split", b)
        super().maybe(where, i)


@pytest.fixture(scope="module")
def held(data):
    """A stock held over the ex-date that the rule leaves alone around it."""
    ref = reference(data, STOP, builder(STOP))
    q, busy = {}, set()
    for f in ref.fills:
        if f["i"] < AT:
            q[f["symbol"]] = q.get(f["symbol"], 0) + (f["qty"] if f["side"] == "buy" else -f["qty"])
        elif f["i"] <= AT + 5:
            busy.add(f["symbol"])
    return next(s for s, n in q.items() if n > 1 and s not in busy)


@pytest.fixture(autouse=True)
def session_splits(monkeypatch):
    monkeypatch.setattr(SimAccount, "splits", lambda self, d: {
        b["symbol"]: b["ratio"] for *_, b in self.journal.entries(kinds=("split",)) if b["ex_date"] == str(d)})


def run_late(d, sym, path, **kw):
    path.mkdir()
    h = Late(d, STOP, builder(STOP), path, crash=kw.pop("crash", None))
    for k, v in {"sym": sym, **kw}.items():
        setattr(h, k, v)
    h.build()
    h.run()
    return h


def sales(h, sym):
    return [f for f in venue_fills(h.broker) if f[1] == sym and f[2] == "sell"]


def test_live_and_replay_agree_over_a_split_booked_in_time_or_late(data, held, tmp_path):
    d = with_split(data, held, AT, 2.0)
    ref = reference(d, STOP, builder(STOP))
    h = run_late(d, held, tmp_path / "a")
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)
    late = run_late(d, held, tmp_path / "b", lag=1)
    assert sales(late, held) == sales(h, held)  # the fault: all of it sold as a stop loss the day after
    dec = {b["session"]: b for *_, b in late.journal.entries(kinds=("md_decision",))}
    assert held in dec[str(d.day(AT))]["splits_differ"]
    assert sum("splits_differ" in b for b in dec.values()) == 1


@pytest.mark.parametrize("crash", [None, {"after_decision": {AT + 1}}])
def test_a_stop_judged_before_the_split_was_booked_is_not_sent(data, held, tmp_path, crash):
    d = with_split(data, held, AT, 2.0)
    h = run_late(d, held, tmp_path / "a", lag=1, blind=with_split(data, held, AT, 2.0, listed=False), crash=crash)
    dec = {b["session"]: b for *_, b in h.journal.entries(kinds=("md_decision",))}
    assert dec[str(d.day(AT))]["exits"] == {held: "stop_loss"}  # neither knew the split that evening
    assert held not in (dec[str(d.day(AT + 1))].get("exits") or {})
    assert not [f for f in sales(h, held) if f[0] == str(d.day(AT + 1))]
    assert [b["kept"] for k, b in h.events if k == "multi_day_held_kept"][0].keys() == {held}


def with_fall(d, sym, i, by):
    kw = {f.name: getattr(d, f.name) for f in dataclasses.fields(d)}
    for k in ("raw_o", "raw_c", "raw_h", "raw_l", "sig_c", "sig_h", "sig_l", "sig_unfilled_c"):
        kw[k] = np.array(kw[k], float)
        kw[k][i:, d.col(sym)] *= by
    return DailyData(**kw)


def test_a_split_the_price_list_never_gets_leaves_the_stop_on(data, held, tmp_path):
    d = with_split(data, held, AT, 2.0, listed=False)
    h = run_late(with_fall(d, held, AT + 2, 0.4), held, tmp_path / "a")
    dec = {b["session"]: b.get("exits") or {} for *_, b in h.journal.entries(kinds=("md_decision",))}
    assert held not in dec[str(d.day(AT))] and held not in dec[str(d.day(AT + 1))]
    assert dec[str(d.day(AT + 2))][held] == "stop_loss"
    assert any(f[0] == str(d.day(AT + 3)) for f in sales(h, held))
    assert not [k for k, _ in h.events if k == "stop_not_judged"]


def test_a_stop_that_cannot_be_judged_two_evenings_in_a_row_is_an_alarm_once(data, held, tmp_path):
    d = with_split(data, held, AT, 2.0)  # the prices as they are, and a split only the ledger has
    for k in ("raw_o", "raw_c", "raw_h", "raw_l"):
        getattr(d, k)[AT:, d.col(held)] *= 2.0
    d = DailyData(**{**{f.name: getattr(d, f.name) for f in dataclasses.fields(d)}, "split": np.ones(d.raw_c.shape)})
    h = run_late(d, held, tmp_path / "a")
    said = [b for k, b in h.events if k == "multi_day_held_kept" and held in b["kept"]]
    assert len(said) > 2 and len({b["session"] for b in said}) == len(said)
    (alarm,) = [b for k, b in h.events if k == "stop_not_judged"]
    assert held in alarm["stocks"] and alarm["session"] == str(d.day(AT + 1))


def test_a_holding_the_evenings_prices_do_not_have_is_said_and_an_alarm_the_second_evening(data, held, tmp_path):
    """Audit 8 r9: a new ticker or a merger into a company outside the list left the owner's stop off in silence. (On a
    decision day such a holding is sold.)"""
    class Unseen(Late):
        def build(self):
            super().build()
            load = self.live.load

            def without(k, now):
                d = load(k, now)
                if self.d.day(AT + 1) <= k <= self.d.day(AT + 3):
                    d = replace(d)
                    object.__setattr__(d, "_col", {s: j for s, j in d._col.items() if s != held})
                return d
            self.live.load = without

    (tmp_path / "a").mkdir()
    h = Unseen(data, STOP, builder(STOP), tmp_path / "a")
    h.sym, h.lag = held, 10**6
    h.build()
    h.run()
    decided = {b["session"]: b for *_, b in h.journal.entries(kinds=("md_decision",))}
    seen = [i for i in range(AT, AT + 6) if held in (decided[str(data.day(i))].get("not_judged") or {})]
    assert seen == [AT + 1, AT + 2, AT + 3]
    (alarm,) = [b for k, b in h.events if k == "stop_not_judged"]
    assert "not in the evening's prices" in alarm["stocks"][held] and alarm["session"] == str(data.day(AT + 2))


def test_a_side_run_and_the_replay_agree_over_a_split(fx, monkeypatch):
    d, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    kw = {"stop_loss_pct": 10, "trailing_stop_pct": 12}
    rule, pol, p = sr.rule_for({**custom(d, i0, **kw)}, custom(d, i0, **kw)["versions"][0], False)

    def play(x):
        return run_daily(rule.strategy, pr.profile_view(p, x), pol, i0, i0 + 30, equity0=25_000.0,
                         builder=rule.builder, keep_open=True)

    first = next(f for f in play(d).fills if f["side"] == "buy" and f["qty"] > 2)
    d = with_split(d, first["symbol"], first["i"] + 2, 2.0)
    srv = Server(custom(d, i0, **kw))
    for i in range(i0 + 5, i0 + 31, 5):
        evening(srv, d, i)
    ref = play(d)
    fills = [(x["symbol"], x["side"], x["qty"]) for s in srv.days[1] for x in s["ledger"] if x["kind"] == "fill"]
    assert fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]
    assert any(k == "split" for k, _ in ref.ledger.entries)


# ------------------------------------------------------------------ a stock merger


def test_after_a_merger_the_peak_is_what_the_owner_held():
    old = [buy(1, 20, 50.0), close(1, 50.0), close(2, 55.0), close(3, 52.0)]
    b = fold(*old, merger(4, 0.5, 10))  # two A for one B: 100 paid, a peak of 110
    assert b.lots(R)["B"][:2] == (100.0, day(1))  # the waits still count from the first buy
    # B stood at 200 before it was held
    assert judge(b, Prices([200, 200, 200, 104, 103], sym="B"), trailing_stop=0.1) == {}
    assert judge(b, Prices([200, 200, 200, 104, 99], sym="B"), trailing_stop=0.1) == {"B": "trailing_stop"}  # 110
    assert judge(b, Prices([200, 200, 200, 104, 120, 108], sym="B"), trailing_stop=0.1) == {"B": "trailing_stop"}
    assert judge(b, Prices([200, 200, 200, 104, 99], sym="B"), break_even=0.2) == {}
    assert judge(b, Prices([200, 200, 200, 104, 99], sym="B"), break_even=0.1) == {"B": "break_even"}
    assert judge(b, Prices([200, 200, 200, 104, 103], sym="B"), max_hold=4) == {"B": "max_hold"}


def test_after_a_merger_the_swing_is_the_new_stocks_own_before_that_day():
    b = fold(buy(1, 20, 50.0), merger(4, 0.5, 10))
    d = Prices([10, 10, 10, 100, 89], atr=2.0, sym="B")  # 20% a day before the first buy, 2% before the merger
    assert judge(b, d, stop_swings=5) == {"B": "stop_swings"}
    assert judge(b, d, stop_swings=6) == {}


def test_a_merger_where_the_old_closes_are_not_known_starts_at_its_day():
    b = fold(buy(1, 20, 50.0), merger(4, 0.5, 10))
    assert b.lots(R)["B"][3].moved == {"on": day(4), "peak": None, "base": None}
    d = Prices([200, 200, 200, 104, 103, 95], sym="B")
    assert judge(b, d, trailing_stop=0.1) == {}
    new = {"B": (100.0, day(4), None)}  # as a holding bought that day
    for pct in (0.05, 0.07, 0.08):
        assert judge(b, d, trailing_stop=pct) == price_exits(replace(TREND, trailing_stop=pct), d, 5, new)


def test_a_merger_after_a_stop_sold_half():
    b = fold(buy(1, 40, 50.0), close(1, 50.0), close(2, 60.0), part(3, 20, 40.0), close(3, 40.0), close(4, 41.0),
             merger(5, 0.5, 10))
    d = Prices([300, 300, 300, 300, 300, 82, 73], sym="B")  # half sold at 80 in B's, then 82
    assert judge(b, d, stop_loss=0.1) == {}
    assert judge(b, d, stop_loss=0.08) == {"B": "stop_loss"}
    assert judge(b, d, trailing_stop=0.12) == {} and judge(b, d, trailing_stop=0.1) == {"B": "trailing_stop"}


def test_splits_tickers_and_a_second_merger_on_the_way():
    b = fold(buy(1, 20, 50.0), close(1, 50.0), close(2, 60.0), split(3, 2.0), close(3, 26.0),
             ("symbol_change", {"symbol": "A", "new_symbol": "AA", "ex_date": day(4), "ref": "c"}),
             close(4, 27.0, "AA"), merger(5, 0.25, 10, "B", "AA"), split(6, 2.0, "B"))
    lot = b.lots(R)["B"]
    assert lot[0] == pytest.approx(50.0) and lot[3].moved == {"on": day(5), "peak": 60.0, "base": None}
    d = Prices([400, 400, 400, 400, 400, 110, 55, 54], {6: 2.0}, sym="B")
    assert judge(b, d, trailing_stop=0.11) == {} and judge(b, d, trailing_stop=0.1) == {"B": "trailing_stop"}
    b.closes.clear()
    more = Ledger()
    more.books[1] = b
    more.apply("stock_merger", {"run_id": 1, **merger(8, 2.0, 40, "C", "B")[1]})
    assert b.lots(R)["C"][3].moved == {"on": day(8), "peak": 30.0, "base": None}


def test_a_plain_ticker_change_changes_nothing():
    entries = [buy(1), close(1, 100.0), split(2, 2.0)]
    a = fold(*entries)
    b = fold(*entries, ("symbol_change", {"symbol": "A", "new_symbol": "Z", "ex_date": day(3), "ref": "c"}))
    assert a.lots(R)["A"] == b.lots(R)["Z"]
    raw = [100, 100, 60, 53]
    for kw in ({"trailing_stop": 0.1}, {"break_even": 0.1}, {"stop_swings": 1}, {"stop_loss": 0.1}):
        assert set(judge(a, Prices(raw, {2: 2.0}), **kw).values()) == \
            set(judge(b, Prices(raw, {2: 2.0}, sym="Z"), **kw).values())


def test_a_spin_off_as_the_text_has_it():
    """The parent's fall of the ex-date counts in the trailing stop; the price paid moves with the ledger's cost."""
    b = fold(buy(1), close(1, 100.0), ("spinoff", {"symbol": "A", "new_symbol": "S", "ex_date": day(2), "qty": 5,
                                                   "cost": 200.0, "ref": "s"}))
    d = Prices([100, 100, 80])
    assert judge(b, d, stop_loss=0.05) == {} and judge(b, d, trailing_stop=0.2) == {"A": "trailing_stop"}


def test_a_lot_without_a_basis_is_judged_as_before():  # replays, side runs and states recorded before
    d = Prices([100, 100, 90])
    assert price_exits(replace(TREND, stop_loss=0.1), d, 2, {"A": (100.0, day(1), None)}) == {"A": "stop_loss"}
