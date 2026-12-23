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
    assert out == {"status": "done", "id": 5, "trial_id": "custom_profile_7_v3"}
    assert (row["strategy"], row["family"], row["variant"], row["n_trials"]) == (
        "custom_profile_7", "custom", "config_replay", 1)
    assert row["params"]["rule"]["enter_top"] == 0.3 and row["params"]["settings"]["exit_top_pct"] == 40
    assert row["holdout"] is not None and row["metrics"]["trades"] > 0
    assert not tm.verdict_eligible(row)
    r = fin["p_result"]
    assert r["label"] == "Custom paper run: not tested" and "verdict" not in r
    assert r["not_simulated"] == ["daily_loss_pct"] and r["window"]["to"] == row["window"][1]
    assert fin["p_trial"]["trial_id"] == "custom_profile_7_v3" and fin["p_trial"]["row"]["family"] == "custom"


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
