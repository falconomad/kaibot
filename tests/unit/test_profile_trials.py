"""M38 B5 (#1909, decision 31 guardrail 6): the replay of a saved Custom version, on the committed fixture."""

from __future__ import annotations

import json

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
    ({"universe": "picked"}, {}, "not available"), ({}, {"attempt": 3}, "not taken again"),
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
