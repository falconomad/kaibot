"""M38 B5 (#1909, decision 31 guardrail 6): the replay of a saved Custom version, on the committed fixture."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from kaibot.engine import daily_report as dr
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import profile_trials as pt
from kaibot.evaluation import rule_tests as rt
from kaibot.evaluation import trials as tm

DEFAULTS = {"level": "balanced", "enter_top_pct": 20, "exit_top_pct": 20, "atr_risk_pct": 0.1, "schedule": "weekly",
            "max_names": 30, "market_filter": True, "trend_exit": True}


class Session:
    def __init__(self, settings, attempt=1):
        self.req = {"id": 5, "attempt": attempt, "profile_id": 7, "kind": "custom", "version": 3, "settings": settings,
                    "effective": {**DEFAULTS, **settings}, "nets_off": []}
        self.done = []

    def rpc(self, fn, args):
        if fn == "kb_helper_profile_trial_next":
            r, self.req = self.req, None
            return r
        assert fn == "kb_helper_profile_trial_finish"
        self.done.append(args)
        return {}


def _run(tmp_path, monkeypatch, settings, **kw):
    m, info = dr.load_fixture(dr.FIXTURE)
    monkeypatch.setattr(rt, "window", lambda gate, hold: tuple(str(x) for x in info["window"]))
    monkeypatch.setattr("kaibot.evaluation.holdout.check", lambda *a, **k: None)
    s = Session(settings, **kw)
    out = pt.run_one(s, data=tmp_path, trials_file=tmp_path / "t.jsonl", loader=lambda *a: (m, info),
                     minutes=lambda dd, end: (None, None, {}), log=lambda *a: None)
    (row,) = [json.loads(x) for x in (tmp_path / "t.jsonl").read_text().splitlines()]
    (fin,) = s.done
    assert fin["p_id"] == 5 and fin["p_state"] == out["status"]
    return out, row, fin


def test_a_saved_version_logs_one_trial_in_family_custom_and_no_verdict(tmp_path, monkeypatch):
    out, row, fin = _run(tmp_path, monkeypatch, {"enter_top_pct": 30, "exit_top_pct": 40, "daily_loss_pct": 2})
    assert fin["p_result"]["outcome"] in ("passed", "did_not_pass") and row["outcome"] == fin["p_result"]["outcome"]
    # engine audit A1-D6: the stored code is "passed"; the words say what it is
    words = pt.OUTCOME_TEXT[row["outcome"]]
    assert row["outcome_text"] == fin["p_result"]["outcome_text"] == words
    assert "Not a test of skill" in words and "pass" not in words and "same amount held in SPY" in words
    assert out == {"status": "done", "id": 5, "trial_id": "custom_profile_7_v3"}
    assert (row["strategy"], row["family"], row["variant"], row["n_trials"]) == (
        "custom_profile_7", "custom", "config_replay", 1)
    assert row["params"]["rule"]["enter_top"] == 0.3 and row["params"]["settings"]["exit_top_pct"] == 40
    assert row["holdout"] is not None and row["metrics"]["trades"] > 0
    assert not tm.verdict_eligible(row)
    r = fin["p_result"]
    assert r["label"] == "Custom paper run: not tested" and "verdict" not in r
    assert r["not_simulated"] == ["daily_loss_pct", "run_end_pct"] and r["window"]["to"] == row["window"][1]
    assert fin["p_trial"]["trial_id"] == "custom_profile_7_v3" and fin["p_trial"]["row"]["family"] == "custom"


def test_the_run_end_and_the_daily_stop_are_named_whenever_they_are_in_force():
    """R12-APP-2: the level's own numbers act on paper without being typed; switched off, nothing is left out."""
    both = ["daily_loss_pct", "run_end_pct"]
    level = {**DEFAULTS, "daily_loss_pct": 2, "run_end_pct": 13}
    assert pt.not_simulated({}, level) == both
    assert pt.not_simulated({"run_end_pct": 13}, level) == both
    assert pt.not_simulated({"run_end_pct": None}, {**level, "run_end_pct": None}) == ["daily_loss_pct"]
    assert pt.not_simulated({"run_end_pct": 100, "daily_loss_pct": None},
                            {**level, "run_end_pct": 100, "daily_loss_pct": None}) == []
    assert pt.not_simulated({}, DEFAULTS) == both  # a list of values without them: the level's own are in force
    assert pt.not_simulated({"net_watchdog": False}, level) == [both[0], "net_watchdog", both[1]]


def test_an_own_rule_is_tested_on_its_addendum(tmp_path, monkeypatch):
    """There is no docs/prereg/own_rule.md (it has no gate family): the committed addendum registers it."""
    out, row, fin = _run(tmp_path, monkeypatch, {"rule": "own_rule", "own_signal": "calm", "own_signal_2": "mom_6_1"})
    assert out["status"] == "done", fin["p_result"]
    assert row["rule"] == "own_rule" and len(row["params"]["addendum_sha256"]) == 64
    assert row["params"]["rule"]["signals"] == ["calm", "mom_6_1"]


@pytest.mark.parametrize("rule,where", [("own_rule", "kaibot.evaluation.prereg.require_addendum"),
                                        ("trend_momentum", "kaibot.evaluation.prereg.require")])
def test_an_unregistered_rule_ends_the_request_never_leaves_it_running(tmp_path, monkeypatch, rule, where):
    from kaibot.evaluation import prereg

    def no(*a, **k):
        raise prereg.PreregError("not committed")

    monkeypatch.setattr(where, no)
    out, row, fin = _run(tmp_path, monkeypatch, {"rule": rule, "own_signal": "calm"})
    assert out["status"] == "could_not_run" and "not committed" in fin["p_result"]["missing"]


def test_an_exit_from_anywhere_ends_the_request(tmp_path, monkeypatch):
    def stop(*a, **k):
        raise SystemExit("no minutes")

    monkeypatch.setattr("kaibot.engine.daily.run_daily", stop)
    out, _, fin = _run(tmp_path, monkeypatch, {})
    assert out["status"] == "could_not_run" and "no minutes" in fin["p_result"]["missing"]


def test_the_family_is_none_of_the_programmes():
    gate = g3.GateV3.load(rt.ROOT)
    assert pt.FAMILY not in gate.families and gate.family_of("custom_profile_7") is None


def test_the_replay_is_the_rule_the_engine_runs(tmp_path, monkeypatch):
    """Nothing set: the same trades and equity as the registered rule on the level's live book."""
    from kaibot.engine.daily import DailyData, run_daily, sessions_window
    from kaibot.engine.live_daily import rules_for
    from kaibot.risk.profiles import load_profiles

    _, row, _ = _run(tmp_path, monkeypatch, {})
    m, info = dr.load_fixture(dr.FIXTURE)
    d, pol = DailyData.from_market(m), load_profiles()["balanced"]
    (r,) = rules_for(("trend_momentum",), pol, "balanced")
    i0, i1 = sessions_window(d, *(str(x) for x in info["window"]))
    run = run_daily(r.strategy, d, pol, max(i0, r.strategy.warmup, 1), i1, builder=r.builder, cost_model="v2")
    assert row["metrics"] == pt._evaluate(run, d, max(i0, r.strategy.warmup, 1), i1)


@pytest.mark.parametrize(("settings", "kw", "words"), [
    ({"universe": "picked"}, {}, "universe_symbols"), ({}, {"attempt": 3}, "not taken again"),
    ({"universe": "sectors", "universe_sectors": ["XLU"]}, {}, "no stock")])
def test_a_version_that_cannot_run_ends_and_says_why(tmp_path, monkeypatch, settings, kw, words):
    out, row, fin = _run(tmp_path, monkeypatch, settings, **kw)
    assert out["status"] == "could_not_run" and row["n_trials"] == 0 and words in fin["p_result"]["missing"]


def test_the_holdout_is_never_opened(tmp_path):
    """The real window and the real guard: the window ends before the hold-out."""
    from kaibot.evaluation import holdout

    gate, hold = g3.GateV3.load(rt.ROOT), holdout.load(rt.ROOT)
    _, end = rt.window(gate, hold)
    assert holdout.check(end, script=pt.SCRIPT, rule="custom_profile_7", data=tmp_path, root=rt.ROOT,
                         holdout=hold) is None


def test_an_empty_queue_does_nothing(tmp_path):
    s = Session({})
    s.req = None
    assert pt.run_one(s, data=tmp_path, trials_file=tmp_path / "t.jsonl", log=lambda *a: None) == {"status": "idle"}
    assert not (tmp_path / "t.jsonl").exists()


# ------------------------------------------------------------------ optional, never blocking (the owner, 22 Dec 2026)


def _numbers(net, exposure, spy, tr=True):
    import numpy as np

    n = len(net)
    run = SimpleNamespace(opened=[], book=SimpleNamespace(daily=[
        {"date": f"2024-01-{k + 1:02d}", "start": 100.0, "close": 100.0, "cost": 0.0, "exposure": e, "ret": r}
        for k, (r, e) in enumerate(zip(net, exposure, strict=True))]))
    data = SimpleNamespace(spy=0, sig_unfilled_c=np.ones((n + 1, 1)), spy_tr=np.array([0.0, *spy]) if tr else None)
    return run, data, n


def test_passed_means_more_than_the_same_amount_in_spy_after_costs(monkeypatch):
    """Half invested, SPY +2% a day: the same amount earns 1%. Beating that passes, though it is less than SPY."""
    monkeypatch.setattr("kaibot.engine.daily.daily_returns", lambda book: [d["ret"] for d in book.daily])
    for r, want in ((0.015, True), (0.005, False)):
        run, data, n = _numbers([0.0, r, r, r], [0.5] * 4, [0.02] * 4)
        got = pt._evaluate(run, data, 1, n)
        assert got["beat_spy"] is want and got["spy_cagr_pct"] > got["spy_same_amount_cagr_pct"] > 0
    run, data, n = _numbers([0.0, 0.01], [0.5, 0.5], [0.02, 0.02], tr=False)
    assert pt._evaluate(run, data, 1, n)["spy_with_dividends"] is False


def test_without_spys_dividends_there_is_no_outcome(tmp_path, monkeypatch):
    m, info = dr.load_fixture(dr.FIXTURE)
    m.spy_tr = None
    monkeypatch.setattr(dr, "load_fixture", lambda p: (m, info))
    out, row, fin = _run(tmp_path, monkeypatch, {})
    assert out["status"] == "could_not_run" and "outcome" not in fin["p_result"]
    assert "dividends" in fin["p_result"]["missing"] and row["n_trials"] == 1


def test_a_replay_that_takes_too_long_ends_as_could_not_run(tmp_path, monkeypatch):
    import time

    s = Session({})
    monkeypatch.setattr("kaibot.evaluation.holdout.check", lambda *a, **k: None)
    out = pt.run_one(s, data=tmp_path, trials_file=tmp_path / "t.jsonl", loader=lambda *a: time.sleep(20),
                     limit=timedelta(seconds=0.5), log=lambda *a: None)
    assert out["status"] == "could_not_run" and "longer than" in s.done[0]["p_result"]["missing"]


def _utc(*a):
    return datetime(*a, tzinfo=UTC)


@pytest.mark.parametrize(("now", "start"), [
    (_utc(2026, 12, 22, 19, 44), None), (_utc(2026, 12, 22, 19, 46), _utc(2026, 12, 22, 21, 30)),
    (_utc(2026, 12, 22, 20, 0), _utc(2026, 12, 22, 21, 30)), (_utc(2026, 12, 22, 21, 29), _utc(2026, 12, 22, 21, 30)),
    (_utc(2026, 12, 22, 21, 30), None), (_utc(2026, 12, 22, 13, 0), None),
    (_utc(2026, 12, 24, 17, 0), _utc(2026, 12, 24, 18, 30)),  # the early close, 18:00 UTC
    (_utc(2026, 12, 25, 20, 30), None), (_utc(2026, 12, 26, 20, 30), None),  # a holiday, a Saturday
    (_utc(2026, 7, 1, 19, 10), _utc(2026, 7, 1, 21, 30)), (_utc(2026, 7, 1, 20, 45), _utc(2026, 7, 1, 21, 30))])
def test_nothing_starts_that_could_reach_the_quiet_time(now, start):
    assert pt.next_start(now) == (start or now)


def test_the_job_starts_nothing_in_the_quiet_time(monkeypatch, capsys):
    monkeypatch.setattr(pt, "next_start", lambda now: now + timedelta(hours=1))
    s = Session({})
    assert pt.main([], lambda: s) == 75  # O8-7: it waits; 0 would mark the job done without a look at the queue
    assert s.req is not None and s.done == [] and "nothing starts" in capsys.readouterr().out


def test_without_its_migration_the_job_waits_and_any_other_error_still_fails(monkeypatch, capsys):
    """Audit 8 O8-7 (#2039)."""
    from kaibot.common.helper_session import HelperError

    monkeypatch.setattr(pt, "next_start", lambda now: now)

    class Missing:
        err = HelperError(404, "Could not find the function public.kb_helper_profile_trial_next in the schema cache")

        def rpc(self, *a):
            raise self.err

    assert pt.main([], Missing) == 75 and "migration 0107" in capsys.readouterr().out
    Missing.err = HelperError(503, "down")
    with pytest.raises(HelperError):
        pt.main([], Missing)


@pytest.mark.parametrize("on", [True, False])
def test_the_setting_changes_nothing_in_trading(on):
    from kaibot.engine import profile_rules as pr
    from kaibot.engine import run_profile as rp
    from kaibot.risk.profiles import load_profiles

    pol = load_profiles()["balanced"]

    def rules(settings):
        p = rp.parse({"run_id": 1, "profile_id": 7, "kind": "custom", "version": 1, "settings": settings,
                      "effective": {**DEFAULTS, **settings}, "nets_off": []}, 1)
        assert p.nets_in_force() == () and p.not_read() == ()
        return pr.profile_rules(p, ("trend_momentum",), pol, "balanced", paper=True)

    for base in ({}, {"max_names": 9}):
        assert rules({**base, "test_on_past_prices": on}) == rules(base)


def test_no_trading_code_ever_looks_at_the_test():
    """Start, session, decision, orders, watchdog, side runs: none names the test, its table or its functions."""
    src = rt.ROOT / "src" / "kaibot"
    names = ("run_profile_trial", "kb_profile_trials", "kb_profile_test_now", "test_on_past_prices", "profile_trials")
    hits = {str(f.relative_to(src)) for f in src.rglob("*.py") if any(n in f.read_text() for n in names)}
    said = {"evaluation/profile_trials.py", "engine/run_profile.py", "engine/profile_rules.py"}  # the job; docstrings
    assert hits - {"evaluation/side_runs.py"} <= said
    code = (src / "engine" / "run_profile.py").read_text().split("NOT_TRADING", 1)[1]
    assert code.count("NOT_TRADING") == 0  # declared for the pages and the side runs, used by nothing here


def test_a_hand_picked_list_is_played_and_called_exploratory(tmp_path, monkeypatch):
    m, _ = dr.load_fixture(dr.FIXTURE)
    mine = [m.raw.symbols[int(j)] for j in m.stocks][:12]
    out, row, fin = _run(tmp_path, monkeypatch, {"universe": "list", "universe_list_id": 3, "universe_symbols": mine,
                                                 "enter_top_pct": 50, "exit_top_pct": 60, "size_by": "same"})
    r = fin["p_result"]
    assert out["status"] == "done" and row["metrics"]["trades"] > 0
    assert r["hand_picked"] == row["hand_picked"] == 12 and r["exploratory"] == row["exploratory"] == pt.EXPLORATORY
    assert r["label"] == "Custom paper run: not tested" and row["params"]["rule"]["size_by"] == "same"
    assert "hand_picked" not in _run(tmp_path / "x", monkeypatch, {})[2]["p_result"]


# ------------------------------------------------------------------ how the test is run (0120, Amendment 9)

FULL = {"test_years": "all", "test_costs": "normal", "test_pot": 100_000, "test_nearby": False}


def _runs(tmp_path, monkeypatch, settings, **kw):
    """(the result, every trial row of the file, what the server got)."""
    m, info = dr.load_fixture(dr.FIXTURE)
    monkeypatch.setattr(rt, "window", lambda gate, hold: tuple(str(x) for x in info["window"]))
    monkeypatch.setattr("kaibot.evaluation.holdout.check", lambda *a, **k: None)
    s = Session(settings)
    tmp_path.mkdir(exist_ok=True)
    pt.run_one(s, data=tmp_path, trials_file=tmp_path / "t.jsonl", loader=lambda *a: (m, info),
               minutes=lambda dd, end: (None, None, {}), log=lambda *a: None, **kw)
    rows = [json.loads(x) for x in (tmp_path / "t.jsonl").read_text().splitlines()]
    return s.done[0]["p_result"], rows, s.done[0]


def _profile(settings):
    from kaibot.engine import run_profile as rp

    return rp.parse({"run_id": 1, "profile_id": 7, "kind": "custom", "version": 1, "settings": settings,
                     "effective": {**DEFAULTS, **FULL, **settings}, "nets_off": []}, 1)


def test_the_defaults_are_the_test_as_it_was(tmp_path, monkeypatch):
    a, rows_a, _ = _runs(tmp_path / "a", monkeypatch, {})
    b, rows_b, _ = _runs(tmp_path / "b", monkeypatch, FULL)
    assert len(rows_a) == len(rows_b) == 1 and rows_a[0]["metrics"] == rows_b[0]["metrics"]
    assert a == b and a["options"] == {"years": "all", "costs": "normal", "pot": 100_000} and "nearby" not in a


def test_the_options_change_the_test_and_are_in_the_row_and_the_result(tmp_path, monkeypatch):
    got = {c: _runs(tmp_path / c, monkeypatch, {"test_costs": c}) for c in ("low", "normal", "high")}
    assert got["low"][0]["cagr_pct"] > got["normal"][0]["cagr_pct"] > got["high"][0]["cagr_pct"]
    for c, (r, (row,), _) in got.items():
        assert r["options"]["costs"] == row["params"]["options"]["costs"] == c and row["n_trials"] == 1
    r, (row,), _ = _runs(tmp_path / "pot", monkeypatch, {"test_pot": 5000})
    assert r["options"]["pot"] == row["params"]["options"]["pot"] == 5000
    assert row["metrics"] != got["normal"][1][0]["metrics"]


def test_half_costs_charge_half_the_spread_and_impact():
    from kaibot.engine.daily import DailyData, run_daily, sessions_window
    from kaibot.engine.live_daily import rules_for
    from kaibot.risk.profiles import load_profiles

    m, info = dr.load_fixture(dr.FIXTURE)
    d, pol = DailyData.from_market(m), load_profiles()["balanced"]
    (r,) = rules_for(("trend_momentum",), pol, "balanced")
    i0, i1 = sessions_window(d, *(str(x) for x in info["window"]))
    i0 = max(i0, r.strategy.warmup, 1)

    def first(c):
        run = run_daily(r.strategy, d, pol, i0, i1, builder=r.builder, cost_model="v2", cost=pt.COSTS[c])
        assert run.refused == []  # the venue and the ledger price alike
        return next(row for row in run.book.daily if row["cost"] > 0)["cost"]

    assert first("low") / first("normal") == pytest.approx(0.5, abs=0.01)
    assert first("high") / first("normal") == pytest.approx(2, abs=0.02)


@pytest.mark.parametrize(("years", "start"), [("all", "2017-05-01"), ("5", "2020-01-01"), ("2", "2023-01-01")])
def test_how_far_back_moves_the_start_only(years, start):
    assert pt.start_of("2017-05-01", "2024-12-31", years) == start
    assert pt.start_of("2024-03-01", "2024-12-31", years) == "2024-03-01"  # never before the window


def test_fewer_years_ask_for_fewer_prices(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("kaibot.evaluation.holdout.check", lambda *a, **k: None)

    def loader(rule, a, b):
        seen.append((a, b))
        raise SystemExit("none")

    for y in ("all", "2"):
        pt.run_one(Session({"test_years": y}), data=tmp_path, trials_file=tmp_path / "t.jsonl", loader=loader,
                   log=lambda *a: None)
    (a0, a1), (b0, b1) = seen
    assert a1 == b1 and b0 > a0 and int(b0[:4]) == int(b1[:4]) + 1 - 2 - rt.HISTORY_YEARS


@pytest.mark.parametrize("bad", [{"test_years": "3"}, {"test_years": 2}, {"test_costs": "none"}, {"test_pot": 500},
                                 {"test_pot": 2_000_000}, {"test_pot": True}, {"test_nearby": 1}])
def test_a_wrong_option_is_refused_never_clamped(tmp_path, monkeypatch, bad):
    r, (row,), fin = _runs(tmp_path, monkeypatch, bad)
    assert fin["p_state"] == "could_not_run" and next(iter(bad)) in r["missing"] and row["n_trials"] == 0


def test_nearby_logs_a_row_each_and_gives_the_range_not_the_best(tmp_path, monkeypatch):
    r, rows, fin = _runs(tmp_path, monkeypatch, {"test_nearby": True, "max_names": 10})
    tid = "custom_profile_7_v3"
    assert [x["trial_id"] for x in rows] == [tid, *(f"{tid}_near{k}" for k in (1, 2, 3, 4))]
    assert {(x["strategy"], x["family"], x["variant"], x["n_trials"]) for x in rows} == {
        ("custom_profile_7", "custom", "config_replay", 1)}
    assert [x["params"]["nearby"] for x in rows[1:]] == [
        {"setting": "max_names", "value": 8}, {"setting": "max_names", "value": 12},
        {"setting": "enter_top_pct", "value": 16}, {"setting": "enter_top_pct", "value": 25}]
    assert [x["params"]["rule"]["max_names"] for x in rows] == [10, 8, 12, 10, 10]
    assert [(x["params"]["rule"]["enter_top"], x["params"]["rule"]["exit_top"]) for x in rows[3:]] == [
        (0.16, 0.2), (0.25, 0.25)]
    assert [x["trial_id"] for x in fin["p_trial"]["more"]] == [x["trial_id"] for x in rows[1:]]
    n = r["nearby"]
    cagr = [x["metrics"]["cagr_pct"] for x in rows[1:]]
    assert n["ran"] == 4 and n["cagr_pct"] == {"lowest": min(cagr), "highest": max(cagr)} and len(set(cagr)) > 1
    assert n["beat_spy"] == sum(x["outcome"] == "passed" for x in rows[1:])
    assert set(n) == {"tried", "ran", "beat_spy", "cagr_pct", "max_drawdown_pct"}
    assert all(set(x) == {"setting", "value"} for x in n["tried"])  # no number of its own next to a setting
    alone, (row,), _ = _runs(tmp_path / "alone", monkeypatch, {"max_names": 10})
    assert row["metrics"] == rows[0]["metrics"] and {**r, "nearby": 0} == {**alone, "nearby": 0}


def test_nearby_leaves_out_what_is_outside_its_range():
    from kaibot.engine import profile_rules as pr
    from kaibot.risk.profiles import load_profiles

    pol = load_profiles()["balanced"]

    def tried(settings):
        p = _profile(settings)
        (rule,) = pr.profile_rules(p, (pr.BOOK_RULE,), pol, "balanced", paper=True)
        got = pt.nearby(p, rule)
        for _, _, q in got:
            assert pr.profile_rules(q, (pr.BOOK_RULE,), pol, "balanced", paper=True)  # each of them can run
        return [(k, v) for k, v, _ in got]

    assert tried({"max_names": 1, "enter_top_pct": 5}) == [("max_names", 2), ("enter_top_pct", 6.25)]
    assert tried({"max_names": 50, "enter_top_pct": 50, "exit_top_pct": 60}) == [
        ("max_names", 40), ("enter_top_pct", 40)]
    assert tried({"rule": "own_rule", "own_signal": "trend_90"}) == [
        ("max_names", 24), ("max_names", 38), ("enter_top_pct", 16), ("enter_top_pct", 25)]
    assert tried({"rule": "mom_12_1_band", "max_names": 2})[:2] == [("max_names", 1), ("max_names", 3)]


def test_a_nearby_run_that_fails_or_is_late_never_costs_the_result(tmp_path, monkeypatch):
    import time

    from kaibot.engine import daily

    real, calls = daily.run_daily, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("boom")
        if len(calls) == 3:
            time.sleep(30)
        return real(*a, **k)

    monkeypatch.setattr(daily, "run_daily", flaky)
    r, rows, fin = _runs(tmp_path, monkeypatch, {"test_nearby": True}, limit=timedelta(seconds=12))
    assert fin["p_state"] == "done" and r["outcome"] == rows[0]["outcome"]
    assert [x["outcome"] for x in rows[1:]] == ["could_not_run", "could_not_run"] and "boom" in rows[1]["missing"]
    assert r["nearby"]["ran"] == 0 and r["nearby"]["cagr_pct"] is None and "time" in r["nearby"]["missing"]
    assert len(r["nearby"]["tried"]) == 4 and [x["n_trials"] for x in rows] == [1, 1, 1]


def test_the_result_carries_a_monthly_curve_the_fall_and_the_trades(tmp_path, monkeypatch):
    r, (row,), _ = _runs(tmp_path, monkeypatch, {})
    c = r["curve"]
    assert (c[0]["rule"], c[0]["spy_same_amount"]) == (100, 100) and c[-1]["date"] == r["window"]["to"]
    months = [x["date"][:7] for x in c[1:]]
    assert months == sorted(set(months)) and all(set(x) == {"date", "rule", "spy_same_amount"} for x in c)
    assert (c[-1]["rule"] > c[-1]["spy_same_amount"]) == (r["outcome"] == "passed")
    assert r["max_drawdown_pct"] >= 0 and r["spy_same_amount_max_drawdown_pct"] >= 0 and r["trades"] > 0
    assert "curve" not in row and "curve" not in row["metrics"]
    assert len(json.dumps(r)) < 65536 / 4  # the server takes 64 kB; the real window has about 92 months


@pytest.mark.parametrize("on", [{"test_years": "2", "test_costs": "high", "test_pot": 5000, "test_nearby": True},
                                {"notify_trades": True}])
def test_the_new_settings_change_nothing_in_trading(on):
    from kaibot.engine import profile_rules as pr
    from kaibot.evaluation import side_runs as sr
    from kaibot.risk.profiles import load_profiles

    pol = load_profiles()["balanced"]
    for base in ({}, {"max_names": 9}):
        p, q = _profile(base), _profile({**base, **on})
        assert pr.profile_rules(q, (pr.BOOK_RULE,), pol, "balanced", paper=True) == pr.profile_rules(
            p, (pr.BOOK_RULE,), pol, "balanced", paper=True)
        assert q.nets_in_force() == () and q.not_read() == ()
    assert set(on) <= sr.NOT_TRADING


def test_no_other_code_reads_the_new_settings():
    src = rt.ROOT / "src" / "kaibot"
    names = ("test_years", "test_costs", "test_pot", "test_nearby", "notify_trades")
    hits = {str(f.relative_to(src)) for f in src.rglob("*.py") if any(f'"{n}"' in f.read_text() for n in names)}
    assert hits == {"evaluation/profile_trials.py", "engine/run_profile.py"}
