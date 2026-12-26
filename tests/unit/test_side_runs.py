"""#1910 (M38 B6, decision 31 G2): the side runs' evening job on the committed daily fixture.

A chain of evenings is one continuous run through the engine's daily path; sessions are recorded once, in order, a
missed evening is caught up; each evening sees its own session's rows only; a filter-off run waits for its trial row;
an unknown setting is refused; the run end sells the book; nothing can reach Alpaca; the hold-out guard comes first."""

from __future__ import annotations

import ast
import copy
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, run_daily
from kaibot.evaluation import holdout
from kaibot.evaluation import side_runs as sr
from kaibot.ingest.nyse_sessions import open_utc, sessions
from kaibot.risk.profiles import load_profiles

LEVEL = "balanced"
AROUND_CLOSE = sr.around_close
REAL_CHECK = holdout.check  # conftest stubs it for synthetic bars; the two guard tests below use the real one


@pytest.fixture(autouse=True)
def _any_time_of_day(monkeypatch):
    """The suite may run around a real close: the job's guard has its own tests below."""
    monkeypatch.setattr(sr, "around_close", lambda now: False)


def nyse_only(data):
    """The fixture's synthetic calendar has every weekday; the side runs count NYSE sessions."""
    keep = np.isin(data.dates.astype(object), sessions(data.day(0), data.day(len(data.dates) - 1)))

    def c(a):
        return None if a is None else a[keep]

    return DailyData(dates=c(data.dates), symbols=list(data.symbols), sig_c=c(data.sig_c), sig_h=c(data.sig_h),
                     sig_l=c(data.sig_l), raw_o=c(data.raw_o), raw_c=c(data.raw_c), raw_h=c(data.raw_h),
                     raw_l=c(data.raw_l), v_first=c(data.v_first), v_last=c(data.v_last), raw_v=c(data.raw_v),
                     stocks=data.stocks, spy=data.spy, member=c(data.member), split=c(data.split), div=c(data.div),
                     spy_tr=c(data.spy_tr), sig_unfilled_c=c(data.sig_unfilled_c), sector=dict(data.sector))


@pytest.fixture(scope="module")
def fx():
    m, info = dr.load_fixture(dr.FIXTURE)
    data = nyse_only(DailyData.from_market(m))
    i0 = int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))
    return data, i0


def version(n=1, at="2000-01-01T00:00:00+00:00", **settings):
    eff = {"level": LEVEL, "market_filter": True, **settings}
    return {"version": n, "created_at": at, "settings": settings, "effective": eff,
            "defaults": {"level": LEVEL, "market_filter": True, "rule": "trend_momentum", "daily_loss_pct": None},
            "nets_off": [],
            "market_filter_off": eff["market_filter"] is False}


def side_run(data, i0, rid=1, kind="flexible", versions=None, amount=25_000):
    at = open_utc(data.day(i0)) - timedelta(hours=2)
    return {"id": rid, "profile_id": 7, "kind": kind, "amount_usd": amount, "created_at": at.isoformat(),
            "last_session": None, "state": None, "versions": versions or [version()]}


class Server:
    """0108's helper functions, in memory: once per run and session, in order; everything passes through JSON."""

    def __init__(self, *runs, trial=False):
        self.runs, self.trial = {r["id"]: r for r in runs}, trial
        self.days, self.notes, self.calls = {}, {}, []

    def rpc(self, name, args):
        args = json.loads(json.dumps(args, allow_nan=False))
        self.calls.append(name)
        if name == "kb_helper_side_runs":
            return json.loads(json.dumps({"nofilter_trial": self.trial, "runs": [
                r for r in self.runs.values() if r.get("status", "active") == "active"]}))
        r = self.runs[args["p_id"]]
        if name == "kb_helper_side_run_note":
            self.notes[r["id"]] = args["p_note"]
            return {"noted": True}
        assert name == "kb_helper_side_run_record"
        got, d = self.days.setdefault(r["id"], []), args["p_day"]
        if any(x["day"]["session"] == d["session"] for x in got):
            return {"recorded": False, "already": True}
        assert args["p_prev"] == r["last_session"]
        got.append({"day": d, "ledger": args["p_ledger"]})
        r["last_session"], r["state"] = d["session"], args["p_state"]
        if args["p_end"]:
            r["status"] = "ended"
        return {"recorded": True, "already": False}


def evening(srv, data, i, loader=None, **kw):
    views = []

    def load(day, now):
        views.append(day)
        return ld.as_of(data, data.index_of(day))

    out = sr.evening(srv, through=data.day(i), loader=loader or load, hold=lambda *a, **k: None, log=lambda s: None,
                     **kw)
    return out, views


def whole(data, i0, i1, amount=25_000.0, market_filter=None):
    (rule,) = ld.rules_for(("trend_momentum",), load_profiles()[LEVEL], LEVEL, market_filter=market_filter)
    return run_daily(rule.strategy, data, load_profiles()[LEVEL], i0, i1, equity0=amount, builder=rule.builder,
                     keep_open=True)


def test_the_evenings_are_the_engines_own_continuous_run(fx, monkeypatch):
    data, i0 = fx
    i1 = i0 + 45
    monkeypatch.setattr(sr, "MAX_SESSIONS", 100)
    srv = Server(side_run(data, i0))
    out, views = evening(srv, data, i1)
    assert out["waiting"] == {} and out["played"] == i1 - i0 + 1 == len(srv.days[1])
    assert views == [data.day(i) for i in range(i0, i1 + 1)]
    ref = whole(data, i0, i1)
    assert ref.opened
    for a, b in zip(ref.book.daily, srv.days[1], strict=True):
        assert str(a["date"]) == b["day"]["session"] and a["positions"] == len(b["day"]["positions"])
        assert b["day"]["close_equity"] == pytest.approx(a["end"], abs=1e-4)
        assert b["day"]["start_equity"] == pytest.approx(a["start"], abs=1e-4)
    fills = [(x["symbol"], x["side"], x["qty"]) for d in srv.days[1] for x in d["ledger"] if x["kind"] == "fill"]
    assert fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]
    cash = 25_000 + sum(x.get("amount_usd") or 0 for d in srv.days[1] for x in d["ledger"])
    assert cash == pytest.approx(srv.days[1][-1]["day"]["cash"], abs=0.01)  # the ledger explains the cash


def test_a_missed_evening_is_caught_up_in_order_and_a_repeat_changes_nothing(fx):
    data, i0 = fx
    a, b = Server(side_run(data, i0)), Server(side_run(data, i0))
    for i in range(i0, i0 + 9):
        evening(a, data, i)
    evening(b, data, i0 + 2)
    evening(b, data, i0 + 8)  # five evenings missed
    assert a.days == b.days and a.runs[1]["state"] == b.runs[1]["state"]
    out, views = evening(b, data, i0 + 8)
    assert out["played"] == 0 and views == [] and a.days == b.days


def test_a_long_gap_is_played_over_several_evenings(fx, monkeypatch):
    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 3)
    srv = Server(side_run(data, i0))
    assert evening(srv, data, i0 + 4)[0]["played"] == 3 and evening(srv, data, i0 + 4)[0]["played"] == 2


def test_a_run_that_waits_every_evening_leaves_the_others_their_sessions(fx, monkeypatch):
    """R12-APP-1: a waiting run records nothing, so its sessions stay due; after ten of them the job played nobody."""
    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 3)
    waits = side_run(data, i0, rid=1, versions=[version(market_filter=False)])  # no trial row: refused every evening
    srv = Server(waits, side_run(data, i0, rid=2), trial=False)
    for i in range(i0, i0 + 8):
        out, views = evening(srv, data, i)
        assert out["played"] == 1 and list(out["waiting"]) == [1] and len(views) <= 2
    assert [d["day"]["session"] for d in srv.days[2]] == [str(data.day(i)) for i in range(i0, i0 + 8)]
    assert 1 not in srv.days and srv.notes[1]
    # the limit still holds for what is played, and the next evening goes on from there
    assert [evening(srv, data, i0 + 12)[0]["played"] for _ in range(3)] == [3, 2, 0]


def test_an_old_day_that_cannot_be_read_holds_only_the_runs_that_need_it(fx):
    """R12-APP-1, the second person's case: run 1 still needs a day whose prices are not ready; run 2 began later."""
    data, i0 = fx

    def load(day, now):
        if day == data.day(i0):
            raise ld.DataNotReady("the day is damaged")
        return ld.as_of(data, data.index_of(day))

    srv = Server(side_run(data, i0, rid=1), side_run(data, i0 + 2, rid=2))
    for i in range(i0 + 2, i0 + 6):
        out, _ = evening(srv, data, i, loader=load)
        assert out["played"] == 1 and out["failed"] == [1]
    assert [d["day"]["session"] for d in srv.days[2]] == [str(data.day(i)) for i in range(i0 + 2, i0 + 6)]
    assert 1 not in srv.days and "are not ready" in srv.notes[1]


def test_it_never_starts_before_the_run_was_started(fx):
    data, i0 = fx
    r = side_run(data, i0)
    r["created_at"] = (open_utc(data.day(i0)) + timedelta(minutes=1)).isoformat()  # after the open: the next session
    assert sr.due(r, data.day(i0 + 2)) == sessions(data.day(i0 + 1), data.day(i0 + 2))
    assert sr.due(r, data.day(i0)) == []


def test_prices_not_ready_stop_every_later_session(fx):
    data, i0 = fx

    def load(day, now):
        if day == data.day(i0 + 1):
            raise ld.DataNotReady("the fetch has not finished")
        return ld.as_of(data, data.index_of(day))

    srv = Server(side_run(data, i0))
    out, _ = evening(srv, data, i0 + 3, loader=load)
    assert out["played"] == 1 and out["failed"] == [1] and "not ready" in srv.notes[1]
    assert srv.runs[1]["last_session"] == str(data.day(i0))


def test_a_view_past_the_session_is_refused(fx):
    data, i0 = fx
    with pytest.raises(ValueError, match="nothing after the session"):
        sr.play(side_run(data, i0), data.day(i0), data.day(i0 + 1), data, False)


# ------------------------------------------------------------------ the profile


@pytest.mark.parametrize("trial", [False, None, "true", 1])
def test_no_filter_off_session_before_its_trial_row(fx, trial):
    data, i0 = fx
    srv = Server(side_run(data, i0, versions=[version(market_filter=False)]), side_run(data, i0, rid=2), trial=trial)
    out, _ = evening(srv, data, i0 + 1)
    assert 1 not in srv.days and "trend_momentum~nofilter" in srv.notes[1] and out["failed"] == []
    assert len(srv.days[2]) == 2  # the other run plays


def test_filter_off_with_its_trial_row_plays_the_nofilter_rule(fx, monkeypatch):
    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 30)
    srv = Server(side_run(data, i0, versions=[version(market_filter=False)]), trial=True)
    evening(srv, data, i0 + 20)
    ref = whole(data, i0, i0 + 20, market_filter=False)
    assert srv.days[1][-1]["day"]["close_equity"] == pytest.approx(ref.book.daily[-1]["end"], abs=1e-4)


def test_the_version_in_force_at_the_open_counts(fx):
    data, i0 = fx
    d1 = open_utc(data.day(i0 + 1))
    vs = [version(1), version(2, at=(d1 + timedelta(minutes=5)).isoformat(), max_names=3)]
    srv = Server(side_run(data, i0, kind="custom", versions=vs))
    evening(srv, data, i0 + 2)
    assert [d["day"]["profile_version"] for d in srv.days[1]] == [1, 1, 2]
    rule, *_ = sr.rule_for(srv.runs[1], vs[1], False)
    assert rule.builder.limits.max_names == 3


@pytest.mark.parametrize(("settings", "ok"), [
    ({"rule": "mom_12_1_band"}, True), ({"rule": "trend_momentum"}, True), ({"schedule": "monthly"}, True),
    ({"daily_loss_pct": 2}, True), ({"daily_loss_pct": 50}, False), ({"daily_loss_pct": None}, True),
    ({"pass_cap": False}, True), ({"test_on_past_prices": False}, True), ({"test_on_past_prices": True}, True),
    ({"max_name_pct": None}, True), ({"universe": "picked", "universe_symbols": ["AAPL"]}, False),
    ({"universe": "list", "universe_list_id": 3}, False), ({"enter_top_pct": 40, "exit_top_pct": 30}, False)])
def test_a_setting_it_does_not_simulate_is_refused_never_ignored(fx, settings, ok):
    data, i0 = fx
    r = side_run(data, i0, kind="custom", versions=[version(**settings)])
    if ok:
        sr.rule_for(r, r["versions"][0], False)
    else:
        with pytest.raises(sr.Refused, match="|".join(settings)):
            sr.rule_for(r, r["versions"][0], False)


def custom(data, i0, **settings):
    return side_run(data, i0, kind="custom", versions=[version(**settings)])


def before_open(data, i):
    return (open_utc(data.day(i)) - timedelta(hours=1)).isoformat()


def test_every_setting_the_engine_reads_is_simulated_or_named_as_not():
    """A setting a later story makes live lands in neither set: this fails until a side run knows it."""
    from kaibot.engine.run_profile import ENGINE_READS

    assert not ENGINE_READS - sr.SIMULATED - sr.NO_VENUE
    assert not sr.SIMULATED & sr.NO_VENUE


def test_custom_evenings_are_the_engines_continuous_run_with_the_same_rule_and_stocks(fx, monkeypatch):
    from kaibot.engine import profile_rules as pr

    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    never = [data.symbols[int(j)] for j in data.stocks[:3]]
    srv = Server(custom(data, i0, enter_top_pct=50, exit_top_pct=80, max_names=6, atr_risk_pct=0.2, trend_exit=False,
                        universe_exclude=never))
    out, _ = evening(srv, data, i0 + 30)
    assert out["waiting"] == {}
    rule, pol, p = sr.rule_for(srv.runs[1], srv.runs[1]["versions"][0], False)
    assert (rule.strategy.enter_top, rule.strategy.max_names, rule.strategy.trend_exit) == (0.5, 6, False)
    ref = run_daily(rule.strategy, pr.profile_view(p, data), pol, i0, i0 + 30, equity0=25_000.0, builder=rule.builder,
                    keep_open=True)
    fills = [(x["symbol"], x["side"], x["qty"]) for d in srv.days[1] for x in d["ledger"] if x["kind"] == "fill"]
    assert fills and fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]
    assert not {s for s, *_ in fills} & set(never)
    assert srv.days[1][-1]["day"]["close_equity"] == pytest.approx(ref.book.daily[-1]["end"], abs=1e-4)


def test_a_held_stock_put_on_the_never_hold_list_is_sold_at_the_next_decision(fx, monkeypatch):
    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    srv, i = Server(custom(data, i0)), i0
    while not (srv.runs[1]["state"] or {}).get("positions"):
        evening(srv, data, i)
        i += 1
    sym = srv.runs[1]["state"]["positions"][0]["symbol"]
    srv.runs[1]["versions"].append(version(2, at=before_open(data, i), universe_exclude=[sym]))
    evening(srv, data, i + 10)
    assert sym not in [p["symbol"] for p in srv.runs[1]["state"]["positions"]]
    assert [x["side"] for d in srv.days[1] for x in d["ledger"] if x["symbol"] == sym][-1] == "sell"


def test_no_stock_left_is_refused_and_plays_nothing(fx):
    data, i0 = fx
    srv = Server(custom(data, i0, universe_exclude=list(data.symbols)))
    out, _ = evening(srv, data, i0)
    assert out["played"] == 0 and "no stock" in srv.notes[1] and out["failed"] == []


def test_the_rule_never_changes_while_stocks_are_held(fx):
    """Audit 8, round 7: a refused version stops the buys only. The book plays on with the version before it: its stop
    still sells, nothing is bought, and the page says so."""
    data, i0 = fx
    srv, i = Server(custom(data, i0, stop_loss_pct=1)), i0
    while len((srv.runs[1]["state"] or {}).get("positions") or []) < 3:
        evening(srv, data, i)
        i += 1
    first = {p["symbol"]: p["qty"] for p in srv.runs[1]["state"]["positions"]}
    srv.runs[1]["state"].pop("version")  # a book recorded before the version stood in it
    srv.runs[1]["versions"].append(version(2, at=before_open(data, i), rule="mom_12_1_band"))
    n = len(srv.days[1])
    out, _ = evening(srv, data, i)
    assert out["played"] == 1 and "start a new side run" in srv.notes[1] and "nothing is bought" in srv.notes[1]
    assert srv.runs[1]["state"]["rule"] == "trend_momentum" and srv.runs[1]["state"]["version"] == 1
    assert srv.days[1][-1]["day"]["profile_version"] == 2  # 0108 takes only the version in force at the open
    while srv.runs[1]["state"]["positions"] and i < i0 + 80:
        i += 1
        evening(srv, data, i)
    fills = [x for d in srv.days[1][n:] for x in d["ledger"] if x["kind"] == "fill"]
    assert fills and {x["side"] for x in fills} == {"sell"} and {x["symbol"] for x in fills} <= set(first)
    assert "stop_loss" in {x["reason"] for x in fills}
    evening(srv, data, i + 1)  # sold out: the new rule takes over
    assert srv.runs[1]["state"]["positions"] or srv.runs[1]["state"]["rule"] == "mom_12_1_band"


def test_with_an_empty_book_the_rule_changes_and_the_old_rules_targets_are_not_bought(fx):
    data, i0 = fx
    srv, i = Server(custom(data, i0)), i0
    evening(srv, data, i)
    while not (srv.runs[1]["state"].get("target") or {}).get("weights"):
        i += 1
        evening(srv, data, i)
    assert srv.runs[1]["state"]["positions"] == []
    srv.runs[1]["versions"].append(version(2, at=before_open(data, i + 1), rule="mom_12_1_band"))
    evening(srv, data, i + 1)
    assert srv.days[1][-1]["ledger"] == [] and srv.runs[1]["state"]["rule"] == "mom_12_1_band"


@pytest.mark.parametrize("rule", ["trend_momentum", "mom_12_1_band"])
@pytest.mark.parametrize("tested", [True, False])
def test_a_custom_run_never_waits_for_a_test_on_past_prices(fx, rule, tested):
    """The owner, 22 Dec 2026: a missing, failed or skipped test never blocks a Custom paper run. Flexible still waits
    (test_no_filter_off_session_before_its_trial_row)."""
    data, i0 = fx
    srv = Server(custom(data, i0, rule=rule, market_filter=False, test_on_past_prices=tested), trial=False)
    assert evening(srv, data, i0 + 1)[0]["played"] == 2 and srv.notes == {}
    r, *_ = sr.rule_for(srv.runs[1], srv.runs[1]["versions"][0], False)
    assert r.name == rule and r.strategy.market_filter is False


# ------------------------------------------------------------------ the book


def test_the_run_end_sells_everything_at_the_next_close_and_ends(fx, monkeypatch):
    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 100)
    srv = Server(side_run(data, i0))
    i = i0
    while not (srv.runs[1]["state"] or {}).get("positions"):
        evening(srv, data, i)
        i += 1
    srv.runs[1]["state"]["peak"] = 1e6  # far above: the fall from the peak passes any line
    evening(srv, data, i)
    assert srv.runs[1]["state"]["ending"] and srv.runs[1]["state"]["target"] is None
    evening(srv, data, i + 1)
    last = srv.days[1][-1]
    assert srv.runs[1]["status"] == "ended" and last["day"]["positions"] == []
    assert {x["side"] for x in last["ledger"] if x["kind"] == "fill"} == {"sell"}
    assert {x["reason"] for x in last["ledger"] if x["kind"] == "fill"} == {"run_end"}
    assert evening(srv, data, i + 5)[0]["played"] == 0


def _held(fx):
    data, i0 = fx
    srv, i = Server(side_run(data, i0)), i0
    while not (srv.runs[1]["state"] or {}).get("positions"):
        evening(srv, data, i)
        i += 1
    return data, srv, i, srv.runs[1]["state"]["positions"][0]["symbol"]


def _without(data, sym, new=None):
    """The view without `sym`'s column (or with it under the name `new`)."""
    v = ld.as_of(data, len(data.dates) - 1)
    v.symbols = [(new or f"{sym}@GONE") if s == sym else s for s in v.symbols]
    v._col = {s: j for j, s in enumerate(v.symbols)}
    if new is None:
        v.ok[:, v.col(f"{sym}@GONE")] = False
    return v


def test_a_holding_whose_bars_stop_is_closed_at_its_last_mark(fx):
    data, srv, i, sym = _held(fx)
    mark = next(p["mark"] for p in srv.runs[1]["state"]["positions"] if p["symbol"] == sym)
    gone = _without(data, sym)
    for n in range(sr.FILL_SESSIONS):
        out, _ = evening(srv, data, i + n, loader=lambda d, now: ld.as_of(gone, data.index_of(d)))
        assert out["waiting"] == {}
    (row,) = [x for d in srv.days[1] for x in d["ledger"] if x.get("reason") == "delisted"]
    assert row["symbol"] == sym and row["price"] == pytest.approx(mark)
    assert sym not in [p["symbol"] for p in srv.runs[1]["state"]["positions"]]


@pytest.mark.parametrize("ratio", [1.5, 0.1, 2.0])
def test_the_entries_add_up_to_the_cash_through_a_split(fx, monkeypatch, ratio):
    """Audit 8 round 4: the cash for a split's fraction was in the day's cash and in no entry."""
    data, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 100)
    ref = Server(side_run(data, i0))
    evening(ref, data, i0 + 12)
    held = {p["symbol"]: p["qty"] for p in ref.days[1][-1]["day"]["positions"]}
    sym = next(s for s, q in held.items() if ratio == 2.0 or (q * ratio) % 1)
    d, i = copy.copy(data), i0 + 13
    d.split = np.array(d.split, copy=True)
    d.split[i, d.col(sym)] = ratio
    for a in ("raw_o", "raw_c", "raw_h", "raw_l"):
        x = np.array(getattr(d, a), copy=True)
        x[i:, d.col(sym)] /= ratio
        setattr(d, a, x)
    srv = Server(side_run(d, i0))
    evening(srv, d, i0 + 14)
    (row,) = [x for x in srv.days[1][13]["ledger"] if x["kind"] == "split"]
    assert row["symbol"] == sym and (row["amount_usd"] is None) == (ratio == 2.0)
    cash = 25_000.0
    for z in srv.days[1]:
        cash += sum(x.get("amount_usd") or 0.0 for x in z["ledger"])
        assert cash == pytest.approx(z["day"]["cash"], abs=0.01), z["day"]["session"]


def test_a_ticker_change_keeps_the_holding(fx):
    data, srv, i, sym = _held(fx)
    srv.runs[1]["state"]["keys"][sym] = "KEY@2026-11-05"
    new = _without(data, sym, "NEWT")

    def load(d, now):
        v = ld.as_of(new, data.index_of(d))
        v.notes["ticker_key"] = {"NEWT": "KEY@2026-11-05"}
        return v

    out, _ = evening(srv, data, i, loader=load)
    assert out["waiting"] == {}
    assert {"kind": "symbol_change", "symbol": "NEWT", "reason": f"was {sym}"} in srv.days[1][-1]["ledger"]
    assert "NEWT" in [p["symbol"] for p in srv.runs[1]["state"]["positions"]]


@pytest.mark.parametrize("known", [True, False])
def test_a_ticker_another_company_takes_over_never_joins_two_holdings(fx, known):
    """Audit 8, round 7: A takes B's ticker overnight, B gets a new one. The store's keys say who is who; if B's key
    is missing tonight the evening waits, before the two holdings became one."""
    data, srv, i, a = _held(fx)
    b = srv.runs[1]["state"]["positions"][1]["symbol"]
    srv.runs[1]["state"]["keys"].update({a: "A@1", b: "B@1"})
    held = {p["symbol"]: p["qty"] for p in srv.runs[1]["state"]["positions"]}
    new = _without(_without(data, b, "NEWT"), a, b)

    def load(d, now):
        v = ld.as_of(new, data.index_of(d))
        v.notes["ticker_key"] = {b: "A@1", **({"NEWT": "B@1"} if known else {})}
        return v

    out, _ = evening(srv, data, i, loader=load)
    if known:
        moves = {(x["symbol"], x["reason"]) for x in srv.days[1][-1]["ledger"] if x["kind"] == "symbol_change"}
        assert moves == {(b, f"was {a}"), ("NEWT", f"was {b}")}
        assert len(srv.runs[1]["state"]["positions"]) == len(held)
    else:
        assert {p["symbol"]: p["qty"] for p in srv.runs[1]["state"]["positions"]} == held  # nothing was played


def test_a_ticker_change_keeps_what_a_part_sale_left_as_it_is():
    """Audit 8, round 7: between the decision and its fill the rest of a part sale got a new ticker, `runs_on` kept the
    old one, and the sizing topped the holding up again (sell_parts_limits.md: no resize adds to it or trims it)."""
    from kaibot.strategies.base import TargetList

    tl = TargetList(strategy="r", session=date(2023, 2, 28), weights={"OLD": 0.5, "B": 0.5}, sizing="equal",
                    features={"runs_on": ["OLD", "B"], "keep": ["OLD"], "buy": ["B"], "sell": {"OLD": "x"}})
    st = sr.DayState(1.0, 1.0, (), tl, {}, None, part_sales={"OLD": (1, 2)})
    got = sr.renamed(st, {"OLD": "NEW"})
    assert got.target.features == {"runs_on": ["NEW", "B"], "keep": ["NEW"], "buy": ["B"], "sell": {"NEW": "x"}}
    assert got.target.weights == {"NEW": 0.5, "B": 0.5} and got.part_sales == {"NEW": (1, 2)}
    sold = replace(st, past=sr.Past(1.0, (), (("2023-02-27", "OLD", 5.0),)))  # the wait before buying it back
    assert sr.renamed(sold, {"OLD": "NEW"}).past.sales == (("2023-02-27", "NEW", 5.0),)
    assert "runs_on" not in sr.renamed(sr.DayState(1.0, 1.0, (), replace(tl, features={}), {}, None),
                                       {"OLD": "NEW"}).target.features


def test_one_runs_failure_does_not_stop_the_others(fx):
    data, i0 = fx
    bad = side_run(data, i0)
    bad["state"] = {"v": sr.STATE_VERSION}  # a book that cannot be read
    srv = Server(bad, side_run(data, i0, rid=2))
    out, _ = evening(srv, data, i0 + 1)
    assert out["failed"] == [1] and len(srv.days[2]) == 2


# ------------------------------------------------------------------ never Alpaca, never an unlogged hold-out read


def test_a_side_run_can_never_send_an_order_to_alpaca(fx, monkeypatch):
    """Every adapter of a real venue and every connection explodes; the evening still plays and trades."""
    import socket

    from kaibot.broker import alpaca
    from kaibot.broker.sim import SimBroker

    def boom(*a, **k):
        raise AssertionError("a side run reached for the network or a real broker")

    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    for c in vars(alpaca).values():
        if isinstance(c, type) and c.__module__ == alpaca.__name__ and not issubclass(c, BaseException):
            monkeypatch.setattr(c, "__init__", boom)
    venues = []
    real = sr.run_daily
    monkeypatch.setattr(sr, "run_daily", lambda *a, **k: venues.append(real(*a, **k)) or venues[-1])
    data, i0 = fx
    srv = Server(side_run(data, i0))
    evening(srv, data, i0 + 9)
    assert len(venues) == 10 and all(type(v.broker) is SimBroker for v in venues)
    assert any(x["kind"] == "fill" for d in srv.days[1] for x in d["ledger"])
    assert set(srv.calls) <= {"kb_helper_side_runs", "kb_helper_side_run_record", "kb_helper_side_run_note"}


def test_the_module_names_no_broker_no_key_and_no_engine_process():
    tree = ast.parse((sr.ROOT / "src" / "kaibot" / "evaluation" / "side_runs.py").read_text())
    mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in mods if m.startswith("kaibot.broker") or m in (
        "kaibot.engine.alpaca", "kaibot.engine.core", "kaibot.engine.runner", "kaibot.engine.lease",
        "kaibot.engine.__main__", "kaibot.engine.store")]
    engine = [p for p in (sr.ROOT / "src" / "kaibot" / "engine").glob("*.py") if "side_runs" in p.read_text()]
    assert not engine  # the engine never imports it


def test_without_products_opening_nothing_is_read(fx, tmp_path, monkeypatch):
    monkeypatch.setattr(holdout, "check", REAL_CHECK)
    data, i0 = fx
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "holdout.yaml").write_text(
        "version: 1\nholdout_from: 2000-01-01\nresearch_window_end: 1999-12-31\nopenings: []\n")
    srv = Server(side_run(data, i0))

    def load(day, now):
        raise AssertionError("a price was read")

    with pytest.raises(holdout.HoldoutError, match="opening"):
        sr.evening(srv, root=tmp_path, through=data.day(i0), loader=load, log=lambda s: None)
    assert srv.days == {}


def test_with_the_opening_each_job_is_one_logged_read(fx, tmp_path, monkeypatch):
    monkeypatch.setattr(holdout, "check", REAL_CHECK)
    data, i0 = fx
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "holdout.yaml").write_text(
        "version: 1\nholdout_from: 2000-01-01\nresearch_window_end: 1999-12-31\nopenings:\n"
        f"  - {{id: {sr.OPENING}, rule: side_runs, purpose: side_run, scripts: [{sr.SCRIPT}], max_runs: 1,\n"
        "     decided_by: test, decided_on: 2026-12-22, reason: test}\n")
    srv = Server(side_run(data, i0))
    kw = {"root": tmp_path, "loader": lambda d, now: ld.as_of(data, data.index_of(d)), "log": lambda s: None}
    sr.evening(srv, through=data.day(i0), **kw)
    sr.evening(srv, through=data.day(i0), **kw)  # nothing due: no read spent
    assert len(srv.days[1]) == 1 and len(holdout.read_log(tmp_path / "data")) == 1
    with pytest.raises(holdout.HoldoutError):
        sr.evening(srv, through=data.day(i0 + 1), **kw)


def test_dry_run_records_nothing(fx):
    data, i0 = fx
    srv = Server(side_run(data, i0))
    assert evening(srv, data, i0 + 1, dry_run=True)[0]["played"] == 2
    assert srv.days == {} and srv.calls == ["kb_helper_side_runs"]


def test_now_is_an_argument_the_loader_gets(fx):
    data, i0 = fx
    seen, at = [], datetime(2026, 12, 22, tzinfo=UTC)
    srv = Server(side_run(data, i0))
    evening(srv, data, i0, loader=lambda d, now: seen.append(now) or ld.as_of(data, data.index_of(d)), now=at)
    assert seen == [at]


# ------------------------------------------------------------------ the opening's conditions (Product, 22 Dec 2026)


@pytest.mark.parametrize("after_open", [timedelta(0), timedelta(minutes=1), timedelta(days=30)])
def test_a_session_that_opened_before_the_start_is_never_played(fx, monkeypatch, after_open):
    data, i0 = fx
    r = side_run(data, i0)
    r["created_at"] = (open_utc(data.day(i0)) + after_open).isoformat()
    monkeypatch.setattr(sr, "run_daily", lambda *a, **k: pytest.fail("it was played"))
    with pytest.raises(ValueError, match="never played"):
        sr.play(r, data.day(i0), data.day(i0 + 1), ld.as_of(data, i0), False)


def test_the_committed_opening_covers_this_job_and_only_this_job(tmp_path):
    h = holdout.load()
    o = h.opening(sr.OPENING)
    assert (o.rule, o.purpose, o.scripts) == ("side_runs", "side_run", (sr.SCRIPT,)) and sr.LABEL in o.reason
    kw = {"data": tmp_path, "opening": sr.OPENING, "holdout": h}
    assert REAL_CHECK("2026-12-23", script=sr.SCRIPT, rule="side_runs", **kw)["read"] == 1
    for script, rule in (("momentum_core.py", "side_runs"), (sr.SCRIPT, "trend_momentum")):
        with pytest.raises(holdout.HoldoutError):
            REAL_CHECK("2026-12-23", script=script, rule=rule, **kw)


def test_no_verdict_or_registry_code_reads_a_side_run_and_the_job_writes_no_trial():
    src = sr.ROOT / "src" / "kaibot"
    readers = [p.relative_to(sr.ROOT).as_posix() for d in (src, sr.ROOT / "scripts") for p in d.rglob("*.py")
               if p.name != "side_runs.py" and ("side_run_day" in p.read_text() or "side_runs" in p.read_text())]
    assert readers == ["src/kaibot/evaluation/holdout.py"]  # its comment on the purpose
    tree = ast.parse((src / "evaluation" / "side_runs.py").read_text())
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom) for a in n.names}
    assert not [n for n in names if "trials" in n or "gate_v" in n]


# ------------------------------------------------------------------ never around the close (Product, 22 Dec 2026)


@pytest.mark.parametrize(("at", "quiet"), [
    ("2026-12-23T19:59:00", False), ("2026-12-23T20:00:00", True), ("2026-12-23T21:29:00", True),
    ("2026-12-23T21:30:00", False), ("2026-12-23T05:00:00", False),
    ("2026-12-24T17:00:00", True), ("2026-12-24T18:29:00", True), ("2026-12-24T20:30:00", False),  # closes 13:00 ET
    ("2026-12-25T20:30:00", False), ("2026-12-26T20:30:00", False),  # no session
    ("2026-07-15T19:00:00", True), ("2026-07-15T20:30:00", False)])  # summer time: the close is 20:00 UTC
def test_nothing_starts_around_a_close(at, quiet):
    assert AROUND_CLOSE(datetime.fromisoformat(at).replace(tzinfo=UTC)) is quiet


def test_a_job_started_around_the_close_asks_and_plays_nothing(monkeypatch, capsys):
    monkeypatch.setattr(sr, "around_close", lambda now: True)
    assert sr.main([], helper_factory=lambda: pytest.fail("it signed in")) == 75
    assert "the job waits" in capsys.readouterr().out  # O8-7: 0 would mark the job done with nothing played


def test_without_its_migration_the_job_waits_and_any_other_error_still_fails(monkeypatch, capsys):
    """Audit 8 O8-7 (#2039): on 22 Dec this ended in a traceback, and the day's job was spent."""
    from kaibot.common.helper_session import HelperError

    class Missing:
        err = HelperError(404, "Could not find the function public.kb_helper_side_runs without parameters")

        def rpc(self, *a):
            raise self.err

    assert sr.main([], helper_factory=Missing) == 75
    assert "migration 0108" in capsys.readouterr().out
    for other in (HelperError(404, "no such replay"), HelperError(500, "Could not find the function"),
                  HelperError(0, "URLError")):
        Missing.err = other
        with pytest.raises(HelperError):
            sr.main([], helper_factory=Missing)


def test_no_session_starts_once_the_window_is_reached(fx, monkeypatch):
    """A long catch-up stops before the window; the next evening goes on from there."""
    data, i0 = fx
    srv, answers = Server(side_run(data, i0)), iter([False, False, True])
    monkeypatch.setattr(sr, "around_close", lambda now: next(answers))
    out, views = evening(srv, data, i0 + 5)
    assert out["played"] == 2 == len(views) and out["waiting"] == {} and out["failed"] == []


# ------------------------------------------------------------------ the daily loss cap (Product, 22 Dec 2026)


@pytest.mark.parametrize(("kind", "settings", "cap"), [
    ("guided", {}, 1.5), ("flexible", {}, 1.5), ("custom", {}, 1.5),  # the level's own stop, as on the main run
    ("guided", {"level": "aggressive"}, 3.0), ("custom", {"level": "conservative"}, 0.75),
    ("custom", {"daily_loss_pct": 1.5}, 1.5), ("custom", {"daily_loss_pct": 5}, 5.0),
    ("custom", {"daily_loss_pct": None}, None)])
def test_every_profile_has_the_cap_the_main_run_has(kind, settings, cap):
    v = version(**settings)
    _, pol, p = sr.rule_for({"id": 1, "profile_id": 7, "kind": kind}, v, False)
    assert sr.loss_cap(p, pol) == cap


def _buy_day(fx, **settings):
    """A Custom side run one session before it buys while it holds stocks: (server, data, the buy session's index)."""
    data, i0 = fx
    ref = whole(data, i0, i0 + 120)
    held = {str(r["date"]): r["positions"] for r in ref.book.daily}
    i = next(f["i"] for f in ref.fills if f["side"] == "buy" and held[str(data.dates[f["i"] - 1])] >= 5)
    srv = Server(custom(data, i0, **settings))
    while srv.runs[1]["last_session"] != str(data.day(i - 1)):
        evening(srv, data, i - 1)
    return srv, data, i


def _shift(data, i, *, opens=None, closes=None):
    import copy

    v = copy.copy(ld.as_of(data, i))
    if opens is not None:
        v.raw_o = v.raw_o.copy()
        v.raw_o[i] = v.raw_c[i - 1] * opens
    if closes is not None:
        v.raw_c = v.raw_c.copy()
        v.raw_c[i] = v.raw_c[i - 1] * closes
    return v


def _buys(srv):
    return [x for x in srv.days[1][-1]["ledger"] if x["side"] == "buy"]


def test_a_custom_run_with_the_cap_on_plays_and_a_bad_open_stops_its_buys(fx):
    srv, data, i = _buy_day(fx, daily_loss_pct=1.5)
    v = _shift(data, i, opens=0.9)
    out, _ = evening(srv, data, i, loader=lambda d, now: v)
    assert out["waiting"] == {} and out["played"] == 1 and _buys(srv) == []
    assert "daily loss cap" in srv.notes[1] and str(data.day(i)) in srv.notes[1]


def test_buys_on_a_day_the_cap_was_passed_later_say_what_the_main_run_may_have_done(fx):
    srv, data, i = _buy_day(fx, daily_loss_pct=1.5)
    v = _shift(data, i, opens=1.0, closes=0.9)
    evening(srv, data, i, loader=lambda d, now: v)
    assert _buys(srv) and {x["reason"] for x in _buys(srv)} == {sr.MAYBE_STOPPED}
    assert "main run" in sr.MAYBE_STOPPED and len(sr.MAYBE_STOPPED) <= 200


def test_with_the_cap_off_or_a_calm_day_a_buy_is_a_buy(fx):
    for settings, closes in (({"daily_loss_pct": None}, 0.9), ({"daily_loss_pct": 1.5}, 1.0)):
        srv, data, i = _buy_day(fx, **settings)
        v = _shift(data, i, opens=1.0, closes=closes)
        evening(srv, data, i, loader=lambda d, now, v=v: v)
        assert _buys(srv) and {x["reason"] for x in _buys(srv)} == {"buy"} and 1 not in srv.notes


def _doubted(data, sym, how, fall_from=None):
    """The evenings' loader with `sym` kept out of the ranking: its split is in dispute (`in_doubt`), or it failed the
    price check (`dropped`). `fall_from`: its closes are 10% lower from this row on."""
    def load(day, now):
        v = copy.copy(ld.as_of(data, data.index_of(day)))
        v.notes, v.dropped, v.ok = dict(v.notes), dict(v.dropped), v.ok.copy()
        j = v.col(sym)
        if fall_from is not None:
            v.raw_c, v.px, v.sig_c = v.raw_c.copy(), v.px.copy(), v.sig_c.copy()
            for a in (v.raw_c, v.px, v.sig_c):
                a[fall_from:, j] *= 0.9
        if how is not None:
            v.ok[-1, j] = False
            (v.notes.setdefault("in_doubt", {}) if how == "in_doubt" else v.dropped)[sym] = f"{sym}: a doubt"
        return v

    return load


@pytest.mark.parametrize("how", ["in_doubt", "dropped"])
def test_a_holding_in_doubt_is_kept_as_it_is_as_the_main_run_does(fx, how):
    """NO-2 (R2-QUANT-1): the side run sold it as out of the ranking; the main run keeps it, and never resizes it."""
    data = fx[0]
    trades = {}
    for mode in (None, how):
        _, srv, i, sym = _held(fx)
        p = next(p for p in srv.runs[1]["state"]["positions"] if p["symbol"] == sym)
        for k in ("qty", "cost"):  # three times the size the rule would give it
            p[k] *= 3
        n = len(srv.days[1])
        for x in range(i, i + 26):  # a resize week is in here
            out, _ = evening(srv, data, x, loader=_doubted(data, sym, mode))
            assert out["waiting"] == {}
        trades[mode] = [x["side"] for d in srv.days[1][n:] for x in d["ledger"]
                        if x["symbol"] == sym and x["kind"] == "fill"]
        if mode:
            assert [q["qty"] for q in srv.runs[1]["state"]["positions"] if q["symbol"] == sym] == [p["qty"]]
    assert trades[None] and trades[how] == []


def test_the_owners_stop_still_sells_a_side_runs_holding_in_doubt(fx):
    data, i0 = fx
    srv, i = Server(custom(data, i0, stop_loss_pct=2)), i0
    while not (srv.runs[1]["state"] or {}).get("positions"):
        evening(srv, data, i)
        i += 1
    sym = srv.runs[1]["state"]["positions"][0]["symbol"]
    for x in (i, i + 1):
        evening(srv, data, x, loader=_doubted(data, sym, "in_doubt", fall_from=i))
    assert [x["reason"] for d in srv.days[1] for x in d["ledger"]
            if x["symbol"] == sym and x["side"] == "sell"] == ["stop_loss"]
