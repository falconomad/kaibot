"""`earnings_surprise_drift` (docs/prereg/earnings_surprise_drift.md, Amendment 1): SUE by hand and point in time, the
drift rule, the filter before a report, and the script on the committed fixture."""

from __future__ import annotations

import json
import math
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData, run_daily
from kaibot.evaluation import prereg
from kaibot.evaluation import sue as sm
from kaibot.ingest import nyse_sessions as nyse
from kaibot.risk.profiles import load_profiles
from kaibot.strategies.base import Event, TargetList
from kaibot.strategies.momentum import DailyContext
from kaibot.strategies.surprise_drift import HOLDS, NEIGHBOURS, BeforeReport, Surprise, SurpriseDrift, winsorised

sys.path.insert(0, str(ROOT / "scripts"))
import earnings_surprise_drift as script  # noqa: E402

DILUTED, BASIC = sm.CONCEPTS


@pytest.fixture(scope="module")
def data():
    return DailyData.from_market(dr.load_fixture(dr.FIXTURE)[0])


# ---------------------------------------------------------------- SUE


def ends(q: date, n: int) -> list[date]:
    """n calendar quarter ends, the last one q, newest first."""
    return [p.date() for p in pd.date_range(end=pd.Timestamp(q), periods=n, freq="QE")][::-1]


def test_sue_by_hand():
    """Quarters newest first. Moves on the year before: 3 for q, then 1, 2, 1, 2, 1, 2, 1, 2 (mean 1.5, eight squares of
    0.25 = 2, over 7): sd = sqrt(2 / 7), SUE = 3 / 0.534522 = 5.612486."""
    q = date(2023, 12, 31)
    move = [3, 1, 2, 1, 2, 1, 2, 1, 2]
    e = [0.0] * 13  # e[i]: i quarters before q; the first four of all are 0
    for i in range(8, -1, -1):
        e[i] = e[i + 4] + move[i]
    eps = dict(zip(ends(q, 13), e, strict=True))
    assert sm.sue(eps, q) == pytest.approx(3 / math.sqrt(2 / 7)) == pytest.approx(5.612486)
    few = dict(list(eps.items())[:8])  # moves of q-1, q-2, q-3 only: three, and four are needed
    assert sm.sue(few, q) is None
    few = dict(list(eps.items())[:9])  # and q-4: 1, 2, 1, 2 -> sd = sqrt(1 / 3)
    assert sm.sue(few, q) == pytest.approx(3 / math.sqrt(1 / 3))
    assert sm.sue(eps, q, n=12, least=6) == pytest.approx(3 / math.sqrt(2 / 7))  # `sue_sd12`: eight of the twelve exist
    assert sm.sue({k: v for k, v in eps.items() if k != ends(q, 5)[-1]}, q) is None  # no year-ago quarter
    assert sm.sue(dict.fromkeys(eps, 1.0), q) is None  # sd 0


def ver(start, end, value, filed, concept=DILUTED):
    f = date.fromisoformat(filed)
    return sm.Version(date.fromisoformat(start), date.fromisoformat(end), concept, value, f, f + timedelta(days=1))


def same(a, b):
    return 1.0


def test_only_the_version_known_on_the_day_is_read():
    vs = [ver("2023-01-01", "2023-03-31", 1.0, "2023-05-01"), ver("2023-01-01", "2023-03-31", 0.4, "2023-09-01"),
          ver("2023-01-01", "2023-03-31", 9.0, "2023-10-01", BASIC)]
    q = date(2023, 3, 31)
    assert sm.known(vs, date(2023, 5, 1), same) == {}  # filed that day, available the next
    assert sm.known(vs, date(2023, 5, 2), same) == {q: 1.0}
    assert sm.known(vs, date(2023, 9, 1), same) == {q: 1.0}
    assert sm.known(vs, date(2023, 12, 1), same) == {q: 0.4}  # the restatement; diluted before a later basic
    assert sm.known(vs[2:], date(2023, 12, 1), same) == {q: 9.0}  # basic when there is nothing else


def test_the_fourth_quarter_comes_from_the_year_only_with_all_three_others():
    q = [ver("2023-01-01", "2023-03-31", 1.0, "2023-05-01"), ver("2023-04-01", "2023-06-30", 1.5, "2023-08-01"),
         ver("2023-07-01", "2023-09-30", 2.0, "2023-11-01")]
    year = ver("2023-01-01", "2023-12-31", 7.0, "2024-02-10")
    on, q4 = date(2024, 3, 1), date(2023, 12, 31)
    assert sm.known([*q, year], on, same)[q4] == pytest.approx(2.5)  # 7 - 1 - 1.5 - 2
    assert q4 not in sm.known([*q[:2], year], on, same)
    assert q4 not in sm.known([*q, year], date(2024, 2, 10), same)
    half = ver("2023-01-01", "2023-06-30", 2.5, "2023-08-01")  # six months: neither a quarter nor a year
    assert sm.known([half], on, same) == {}


def test_a_value_filed_before_a_split_is_rescaled():
    vs = [ver("2023-01-01", "2023-03-31", 6.0, "2023-05-01"), ver("2023-04-01", "2023-06-30", 2.0, "2023-08-01")]

    def split(a, b):  # three for one on 1 July 2023
        return 3.0 if a < date(2023, 7, 1) <= b else 1.0

    assert sm.known(vs, date(2023, 6, 30), split) == {date(2023, 3, 31): 6.0}
    assert sm.known(vs, date(2023, 9, 1), split) == {date(2023, 3, 31): 2.0, date(2023, 6, 30): 2.0}


def test_the_split_ratios_are_those_after_a_up_to_b():
    days = np.array(["2023-01-02", "2023-01-03", "2023-01-04"], dtype="datetime64[D]")
    ratio = {1: 2.0, 2: 5.0}
    d = SimpleNamespace(dates=days, split=True, _col={"A": 0}, split_at=lambda i, j: ratio.get(i, 1.0))
    f = sm.split_between(d)
    assert f("A", date(2023, 1, 2), date(2023, 1, 4)) == 10.0
    assert f("A", date(2023, 1, 3), date(2023, 1, 4)) == 5.0  # filed on the split day: already on the new basis
    assert f("A", date(2023, 1, 2), date(2023, 1, 3)) == 2.0
    assert f("B", date(2023, 1, 2), date(2023, 1, 4)) == 1.0


def facts(lag_days: int = 40, last_lag: int | None = None, concept: str = DILUTED) -> pd.DataFrame:
    """Thirteen quarters to 31 Dec 2023 with the EPS of `test_sue_by_hand`, each filed `lag_days` after its end."""
    q, move = ends(date(2023, 12, 31), 13), [3, 1, 2, 1, 2, 1, 2, 1, 2]
    e = [0.0] * 13
    for i in range(8, -1, -1):
        e[i] = e[i + 4] + move[i]
    rows = []
    for n, (end, x) in enumerate(zip(q, e, strict=True)):
        filed = end + timedelta(days=lag_days if n or last_lag is None else last_lag)
        rows.append({"cik": "1", "concept": concept, "unit": "USD/shares", "period_start": end - timedelta(days=89),
                     "period_end": end, "value": x, "filed": filed, "available_date": filed + timedelta(days=1),
                     "accn": str(n)})
    return pd.DataFrame(rows)


def report(when: str = "2024-01-25 21:05", session: str = "2024-01-26") -> pd.DataFrame:
    return pd.DataFrame([{"company": "C", "cik": "1", "accepted_ts": pd.Timestamp(when, tz="UTC"),
                          "session": date.fromisoformat(session), "report": True}])


SESSIONS = nyse.sessions(date(2023, 1, 3), date(2024, 12, 31))


def one(fact: pd.DataFrame, rep: pd.DataFrame | None = None):
    return sm.surprises(report() if rep is None else rep, fact, {"C": "CC"}, SESSIONS, lambda k, a, b: 1.0)


def test_a_report_is_tradable_only_once_its_eps_is_in_the_store():
    # filed 9 Feb 2024 (Friday), available on the 10th: the first session is Monday the 12th, not the report's own
    got, cover = one(facts())
    assert len(got) == 1 and SESSIONS[got[0].session] == date(2024, 2, 12)
    assert got[0].symbol == "CC" and got[0].value == pytest.approx(5.612486)
    assert cover["eps_at_first_open"] == 0 and cover["median_lag_sessions"] == 11
    # in the store before the 8-K: the first session after the acceptance
    got, cover = one(facts(last_lag=10))
    assert SESSIONS[got[0].session] == date(2024, 1, 26) and cover["eps_at_first_open"] == 1


def test_late_xbrl_and_an_unmatched_quarter_give_no_signal():
    # told on 25 Jan 2024; 60 days later is 25 Mar. Filed 84 days after 31 Dec = 24 Mar: available on the last day
    assert len(one(facts(last_lag=84))[0]) == 1
    got, cover = one(facts(last_lag=85))
    assert got == [] and cover["with_quarter"] == 1 and cover["eps_in_time"] == 0
    # a report 101 days after the newest quarter's end belongs to none
    assert one(facts(), report("2024-04-10 12:00", "2024-04-10"))[1]["with_quarter"] == 0
    assert one(facts(), report("2024-04-09 12:00", "2024-04-09"))[1]["with_quarter"] == 1


def test_a_store_without_eps_is_refused():
    with pytest.raises(sm.NoEPS, match="not testable"):
        sm.eps_rows(facts(concept="NetIncomeLoss"))


# ---------------------------------------------------------------- the drift rule


def view(k: int, n: int = 10, ok=None, spy_up: bool = True):
    names = [f"S{j}" for j in range(n)] + ["SPY"]
    c = np.full((200, n + 1), 100.0)
    c[-1, n] = 110.0 if spy_up else 90.0
    ok = np.array([True] * n + [False]) if ok is None else ok
    return SimpleNamespace(k=k, symbols=names, spy=n, d=SimpleNamespace(_col={s: j for j, s in enumerate(names)}),
                           ok=lambda: ok, close=lambda m: c[-m:])


def ctx(v, held=(), day=date(2024, 3, 1), fill=date(2024, 3, 4), event=Event.AFTER_CLOSE):
    return DailyContext(event, day, fill, v, dict.fromkeys(held, 10.0))


def test_a_report_counts_for_five_sessions_and_never_before_its_own():
    s = SurpriseDrift((Surprise("S0", 100, 1.0),), 20)
    assert [k for k in range(90, 115) if s.signal(view(k))] == [100, 101, 102, 103, 104]
    s3 = s.with_params(**NEIGHBOURS["sue_n3"])
    assert [k for k in range(90, 115) if s3.signal(view(k))] == [100, 101, 102]
    assert list(s.pool(view(101))) == [0] and list(s.pool(view(105))) == []
    out = view(101, ok=np.array([False] + [True] * 10))
    assert s.signal(out) == {}  # no longer in the universe


def test_it_buys_the_top_fifth_best_first():
    ev = tuple(Surprise(f"S{j}", 100, float(x)) for j, x in enumerate([1, 9, 3, 7, 5, 2, 4, 6]))
    s = SurpriseDrift(ev, 20, winsor=None)
    got = s.on_event(ctx(view(100)))
    assert list(got.weights) == ["S1", "S3"] and set(got.weights.values()) == {1.0}  # ceil(0.2 x 8) = 2
    assert len(s.with_params(**NEIGHBOURS["sue_tercile"]).on_event(ctx(view(100))).weights) == 3  # ceil(8 / 3)
    got = s.on_event(ctx(view(100), held=("S1", "S9")))  # a held stock uses its place; no holding is sold
    assert list(got.weights) == ["S1", "S9", "S3"] and got.features["buy"] == ["S3"] and not got.features["sell"]
    assert s.on_event(ctx(view(100, spy_up=False))) is None
    assert s.on_event(ctx(view(106))) is None
    score, ok, own = s.signals(view(100))
    assert score[1] == 9.0 and np.isnan(score[8]) and ok[0] and own(1) is None


def test_ties_keep_the_order_of_the_universe():
    ev = tuple(Surprise(f"S{j}", 100, 5.0) for j in (7, 2, 4))
    assert list(SurpriseDrift(ev, 20).on_event(ctx(view(100))).weights) == ["S2"]


def test_winsorisation_reads_only_what_is_already_out():
    seen = np.arange(101.0)
    np.testing.assert_allclose(winsorised(np.array([0.0, 50, 100]), seen, .01), [1, 50, 99])
    np.testing.assert_array_equal(winsorised(np.array([0.0, 100]), seen, None), [0, 100])
    past = tuple(Surprise("X", 10, float(x)) for x in range(100))
    now = Surprise("S0", 100, 1000.0)
    a = SurpriseDrift((*past, now), 20).signal(view(100))
    b = SurpriseDrift((*past, now, Surprise("S1", 101, 1e9)), 20).signal(view(100))
    assert a == b and a[0] < 1000.0


def test_the_settings_are_the_registered_ones():
    pre = prereg.load("earnings_surprise_drift")
    assert set(NEIGHBOURS) == set(pre.neighbours) and HOLDS == (20, 40, 60)
    s = SurpriseDrift((), 60)
    assert (s.fresh, s.top, s.winsor, s.max_names, s.size_by, s.market_filter) == (5, .2, .01, 30, "same", True)


def test_the_engine_sells_twenty_sessions_after_the_fill(data):
    k = 300
    v = data.view(k)
    spy = data.sig_c[k - 199:k + 1, data.spy]
    assert spy[-1] > spy.mean()  # the market filter is on
    name = data.symbols[int(np.flatnonzero(v.ok())[0])]
    s = SurpriseDrift((Surprise(name, k, 1.0),), 20)
    r = run_daily(s, data, load_profiles()["balanced"], k - 10, k + 40, cost_model="v2")
    f = [(x["i"], x["side"]) for x in r.fills if x["symbol"] == name]
    assert f[0] == (k + 1, "buy") and f[-1] == (k + 21, "sell")
    assert {i for i, side in f if side == "sell"} == {k + 21}


# ---------------------------------------------------------------- the filter before a report


class Base:
    name, schedule, max_names = "base", (), 30

    def on_event(self, c):
        return TargetList("base", c.fill_session, {"HELD": 1.0, "A": 1.0, "B": 1.0}, sizing="atr_risk",
                          features={"buy": ["A", "B"]})


@pytest.mark.parametrize("fill, blocked", [("2024-03-04", False), ("2024-03-05", True), ("2024-03-06", True),
                                           ("2024-03-07", True), ("2024-03-08", False), ("2024-03-11", False)])
def test_no_buy_in_the_three_sessions_before_the_report(fill, blocked):
    """Expected on Friday 8 March 2024: the three sessions before it are Tuesday to Thursday."""
    f = BeforeReport(Base(), lambda s, k, day: date(2024, 3, 8), nyse.sessions)
    assert f.blocked("A", 5, date(2024, 3, 1), date.fromisoformat(fill)) is blocked


@pytest.mark.parametrize("fill, blocked", [("2024-03-26", True), ("2024-03-28", True), ("2024-03-25", False)])
def test_an_expected_day_without_a_session_means_the_next_one(fill, blocked):
    """Expected on Good Friday, 29 March 2024: the report session is Monday 1 April; before it 26, 27 and 28 March."""
    f = BeforeReport(Base(), lambda s, k, day: date(2024, 3, 29), nyse.sessions)
    assert f.blocked("A", 5, date(2024, 3, 22), date.fromisoformat(fill)) is blocked


def test_the_filter_touches_new_buys_only():
    due = {"A": date(2024, 3, 6), "HELD": date(2024, 3, 6)}
    f = BeforeReport(Base(), lambda s, k, day: due.get(s), nyse.sessions, name="x")
    got = f.on_event(ctx(view(5), held=("HELD",)))
    assert dict(got.weights) == {"HELD": 1.0, "B": 1.0} and got.strategy == "x" and got.sizing == "atr_risk"
    assert f.stopped == [(date(2024, 3, 4), "A")] and got.features["before_report"] == ["A"]
    assert f.max_names == 30  # the rest is the base rule's
    with pytest.raises(AttributeError):
        _ = f.nothing


def test_the_estimate_never_reads_a_later_report():
    days = nyse.sessions(date(2023, 1, 3), date(2024, 12, 31))
    a, b = days.index(date(2023, 11, 1)), days.index(date(2024, 1, 24))
    day = date(2024, 1, 23)
    k = days.index(day)
    known = script.expected_from({"A": [a, b]}, days)("A", k, day)
    assert known == date(2023, 11, 1) + timedelta(days=91)  # the one of the 24th is not known on the 23rd
    assert script.expected_from({"A": [a, b]}, days)("A", b, days[b]) == date(2024, 1, 24) + timedelta(days=91)
    assert script.exact_from({"A": [a, b]}, days)("A", k, day) == date(2024, 1, 24)  # the bound does look ahead
    assert script.expected_from({}, days)("A", k, day) is None


# ---------------------------------------------------------------- the script


def test_the_filter_run_logs_one_trial_and_acts(tmp_path, monkeypatch):
    order = []
    log, marks = script.sr.log_trials, script.filter_marks
    monkeypatch.setattr(script.sr, "log_trials", lambda *a, **k: (order.append("log"), log(*a, **k))[1])
    monkeypatch.setattr(script, "filter_marks", lambda *a, **k: (order.append("judge"), marks(*a, **k))[1])
    out = script.main(["--variant", "no_buy_before_report", "--fixture", "--data", str(tmp_path), "--out",
                       str(tmp_path / "r"), "--trials", str(tmp_path / "t.jsonl")])
    assert order == ["log", "judge"]
    rows = [json.loads(x) for x in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert len(rows) == 17 and [r["label"] for r in rows if r["n_trials"]] == ["engine filter|1x"]
    assert {r["strategy"] for r in rows if "book" in r["label"]} == {"trend_momentum"}
    c = out["coverage"]
    assert c["taken_off_the_list"] > 0 and 0 <= c["buys_stopped"] <= c["taken_off_the_list"]
    assert [r["label"] for r in rows if "daily_active_sharpe_ann" in r["metrics"]] == ["engine filter|1x"]
    m = out["filter_marks"]
    assert set(m) == {"b2_1x", "b2_2x", "drawdown_1x", "drawdown_2x", "b7"} and m["b7"]["offsets"] == [0, 5, 10, 15, 20]
    assert m["b2_1x"]["met"] is (m["b2_1x"]["filter"] >= m["b2_1x"]["book"])
    assert m["drawdown_1x"]["met"] is (m["drawdown_1x"]["filter"] <= m["drawdown_1x"]["book"])


def test_a_sue_run_logs_six_trials(tmp_path):
    out = script.main(["--variant", "sue_sec_h20", "--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "r"),
                       "--trials", str(tmp_path / "t.jsonl"), "--control-runs", "3"])
    rows = [json.loads(x) for x in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert sum(r["n_trials"] for r in rows) == 6 and {r["strategy"] for r in rows} == {"earnings_surprise_drift"}
    assert set(out["rejected_because"]) <= {"s1", "s2", "s6"}


def test_sue_is_refused_before_a_price_is_read_and_nothing_is_logged(tmp_path, monkeypatch):
    import kaibot.data.fundamentals as fu

    monkeypatch.setattr(fu, "Fundamentals", lambda *a, **k: SimpleNamespace(facts=facts(concept="NetIncomeLoss")))
    monkeypatch.setattr(script.sr, "load", lambda *a, **k: pytest.fail("prices were read"))
    with pytest.raises(SystemExit, match="not testable"):
        script.main(["--variant", "sue_sec_h60", "--data", str(tmp_path)])
    assert not (tmp_path / "trials.jsonl").exists()


@pytest.mark.parametrize("name, more", [("earnings_surprise_drift", ["--variant", "no_buy_before_report"]),
                                        ("low_beta_sleeve", [])])
def test_no_registry_on_the_real_store_is_refused(name, more, tmp_path, monkeypatch):
    mod = __import__(name)
    monkeypatch.setattr(mod.sr, "load", lambda *a, **k: pytest.fail("prices were read"))
    with pytest.raises(SystemExit, match="fixture only"):
        mod.main(["--data", str(tmp_path), "--trials", "", *more])


def test_orders_fill_at_the_1550_price_when_there_is_one(tmp_path, monkeypatch):
    from kaibot.evaluation import sleeve_run as sr
    from kaibot.strategies.momentum import VERSIONS

    def minutes(store, data, *a, **k):
        price = np.where(np.isfinite(data.raw_c), data.raw_c * 0.99, np.nan)
        return price, np.full(price.shape, 1e6), {"symbols_with_minutes": len(data.symbols)}

    monkeypatch.setattr(sr.m1550, "arrays", minutes)
    s = sr.load(tmp_path, tmp_path / "u", fixture=True, start="2016-01-04", end="2024-12-31")
    assert s.source["fill"] == "at_1550" and s.execution == "at_1550" and s.source["cost_model"] == "v2"
    r = sr.play(s, "x", VERSIONS["trend_momentum"], cost=0.0)
    assert s.runs["x"][1]["share_filled_at_1550"] == 1.0
    buy = next(f for f in r.fills if f["side"] == "buy")
    raw = s.data.raw_c[buy["i"], s.data.col(buy["symbol"])]
    assert buy["px"] == pytest.approx(.99 * raw, rel=1e-3)
