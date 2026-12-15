"""#1392 (decision 25): the rule test runner, `queued` -> `done` / `could_not_run`, written before the runner.

A fake helper session stands in for migration 0082's two functions (tests/test_rule_test_runner_sql.py proves the
SQL side). The run is the engine's daily path with SimBroker on the committed fixture (decision 15: no second
simulator). What is proved:
- one request per call, the oldest the database hands out; an empty queue does nothing;
- every test logs exactly one trial row (user, user_rule_<id>, the frozen hash, n_trials 1, never primary), and the
  request's `trial_id` is that row's; a test that could not run logs one too (n_trials 0) and says what was missing;
- the result is in the gate's language and only that: after costs and at doubled costs against SPY at the rule's
  own exposure, the chance interval, the power line, the idea counts and the pass mark, the window, the hold-out
  line and a chart of the rule beside SPY; no variant table, no sort by return, no curve without the benchmark;
- the window ends before the hold-out, and nothing in the result is dated in it;
- a frozen text whose hash does not match, or a row that is not the request's, is refused before any bar is read.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from test_user_rule import frozen_row

from kaibot.evaluation import rule_tests as rt
from kaibot.evaluation import trials as trials_mod

OWNER = "00000000-0000-0000-0000-000000000001"


class FakeHelper:
    """kb_helper_rule_test_next / _finish as migration 0082 answers them (the checks of _finish included)."""

    def __init__(self, queue: list[dict]):
        self.queue = list(queue)
        self.finished: list[dict] = []
        self.calls: list[str] = []

    def rpc(self, fn: str, args: dict):
        self.calls.append(fn)
        if fn == "kb_helper_rule_test_next":
            return self.queue.pop(0) if self.queue else None
        if fn == "kb_helper_rule_test_finish":
            req = next(r for r in self.taken if r["request"]["id"] == args["p_id"])["request"]
            tr = args["p_trial"]
            assert tr["strategy"] == tr["row"]["strategy"] == f"user_rule_{req['rule_id']}"
            assert tr["row"]["prereg_sha256"] == req["prereg_sha256"] and tr["row"]["owner"] == req["owner"]
            assert tr["row"]["primary"] is False and tr["n_trials"] == tr["row"]["n_trials"]
            json.dumps(args["p_result"], allow_nan=False)  # what Postgres accepts
            self.finished.append(args)
            return {"request_id": args["p_id"], "state": args["p_state"], "trial_id": tr["trial_id"]}
        raise AssertionError(fn)

    @property
    def taken(self):
        return self._taken

    def load(self, items):
        self._taken = list(items)
        return self


def item(req_id: int = 11, **kw) -> dict:
    row = {**frozen_row(rule_id=7, signals=["mom_12_1"], hold_top=5, keep_rank=10, cadence="monthly"), **kw}
    row["state"] = "testing"
    return {"request": {"id": req_id, "rule_id": 7, "owner": OWNER, "kind": "test", "idea_no": 2, "month": "2026-12",
                        "prereg_sha256": row["prereg_sha256"], "taken_again": False}, "rule": row}


def fixture_loader(rule, start, end):
    from kaibot.engine import daily_report as dr

    assert rule.universe_kind == "sp500" and end <= "2024-12-31"
    return dr.load_fixture(dr.FIXTURE)


@pytest.fixture
def run(tmp_path):
    def go(queue, loader=fixture_loader):
        session = FakeHelper(queue).load(queue)
        out = rt.run_one(session, data=tmp_path, trials_file=tmp_path / "trials.jsonl", loader=loader,
                         log=lambda *a: None)
        return session, out, trials_mod.read_jsonl(tmp_path / "trials.jsonl")[0]

    return go


def test_an_empty_queue_does_nothing(run, tmp_path):
    s, out, rows = run([])
    assert out["status"] == "idle" and s.calls == ["kb_helper_rule_test_next"] and rows == []


def test_a_test_runs_through_the_engine_and_logs_one_trial(run):
    s, out, rows = run([item(), item(12)])
    assert out["status"] == "done" and len(s.finished) == 1 and len(s.queue) == 1  # one request per call
    assert len(rows) == 1
    t = rows[0]
    assert t["strategy"] == "user_rule_7" and t["owner"] == OWNER and t["n_trials"] == 1 and t["primary"] is False
    assert t["prereg_sha256"] == item()["request"]["prereg_sha256"] and t["variant"] == "engine_simbroker_user_rule"
    assert t["request_id"] == 11 and t["idea_no_user"] == 2
    assert trials_mod.registration(t) == "prereg"
    assert "daily_active_sharpe_ann" in t["metrics"]
    fin = s.finished[0]
    assert fin["p_id"] == 11 and fin["p_state"] == "done" and fin["p_trial"]["trial_id"] == t["trial_id"]
    assert fin["p_trial"]["n_trials"] == 1


def test_the_result_is_in_the_gates_language_and_never_in_the_hold_out(run):
    s, out, rows = run([item()])
    res = s.finished[0]["p_result"]
    assert set(res) == rt.RESULT_KEYS
    assert res["verdict"] in ("passed", "did_not_pass") and isinstance(res["sentence"], str) and res["sentence"]
    for k in ("after_costs_vs_spy", "doubled_costs_vs_spy", "exposure_pct", "deepest_fall", "spy_deepest_fall",
              "trades_week"):
        assert isinstance(res[k], float), k
    assert res["doubled_costs_vs_spy"] <= res["after_costs_vs_spy"]
    lo, hi = res["luck_range"]
    assert lo <= hi
    assert set(res["power_line"]) == {"could_detect_pts", "shows_pts", "words"}
    assert res["power_line"]["shows_pts"] == res["after_costs_vs_spy"]
    assert res["idea_no_user"] == 2 and res["idea_no_programme"] == 1  # this test is the registry's only trial
    assert isinstance(res["pass_mark_now"], str) and "a year" in res["pass_mark_now"]
    assert res["holdout"] == {"kept_unseen_from": "2025-01-01", "final_check_used": False}
    assert res["window"]["to"] < res["holdout"]["kept_unseen_from"]
    assert res["universe"] == "S&P 500 as it was on each day (point in time)"
    chart = res["chart"]
    assert len(chart) > 5 and chart[0]["rule"] == chart[0]["spy_same_exposure"] == 100.0
    assert all(set(p) == {"date", "rule", "spy_same_exposure"} for p in chart)  # never a curve without SPY
    assert [p["date"] for p in chart] == sorted(p["date"] for p in chart)
    assert chart[0]["date"] >= res["window"]["from"] and chart[-1]["date"] <= res["window"]["to"]
    # the verdict is the gate's three marks: S1, S2 and S4 (the user's family), never a sort of variants
    assert res["verdict"] == ("passed" if all(m is True for m in res["marks"].values()) else "did_not_pass")
    assert set(res["marks"]) == {"s1_after_costs", "s2_doubled_costs", "s4_luck"}


def test_the_users_ideas_are_one_family_and_each_test_raises_the_pass_mark(run, tmp_path):
    # an earlier test of the same user, and one of another user (not in this family)
    earlier = {"ts": "2026-12-01T00:00:00Z", "trial_id": "user_rule_3_test_4", "strategy": "user_rule_3",
               "owner": OWNER, "prereg_sha256": "a" * 64, "n_trials": 1, "primary": False,
               "metrics": {"daily_active_sharpe_ann": 0.4}}
    other = {**earlier, "trial_id": "user_rule_5_test_6", "strategy": "user_rule_5",
             "owner": "00000000-0000-0000-0000-000000000009"}
    for r in (earlier, other):
        trials_mod.append(tmp_path / "trials.jsonl", r)
    s, out, rows = run([item()])
    res = s.finished[0]["p_result"]
    assert res["idea_no_programme"] == 3  # every configuration of the programme
    assert res["family"] == {"name": f"user_rules_{OWNER}", "configurations": 2}  # this user's two tests


def test_a_text_whose_hash_does_not_match_is_refused_before_any_bar_is_read(run):
    bad = item()
    bad["rule"]["prereg_text"] += "\nedited after the freeze\n"

    def never(*a):
        raise AssertionError("a bar was read")

    s, out, rows = run([bad], loader=never)
    fin = s.finished[0]
    assert out["status"] == fin["p_state"] == "could_not_run"
    assert "sha256" in fin["p_result"]["missing"]
    assert rows[0]["n_trials"] == 0 and rows[0]["outcome"] == "could_not_run"  # logged, nothing seen


def test_a_rule_that_is_not_the_requests_is_refused(run):
    bad = item()
    bad["request"]["prereg_sha256"] = hashlib.sha256(b"another text").hexdigest()

    def never(*a):
        raise AssertionError("a bar was read")

    s, out, _ = run([bad], loader=never)
    assert s.finished[0]["p_state"] == "could_not_run"
    # the trial row carries the request's hash, so the database's check can hold
    assert s.finished[0]["p_trial"]["row"]["prereg_sha256"] == bad["request"]["prereg_sha256"]


def test_missing_data_is_said_in_words_and_still_counts(run):
    def no_history(rule, start, end):
        raise SystemExit("no history in the daily store data/daily for ZZZ: ask for it on the dashboard")

    lst = item(universe_kind="list", universe_symbols=["AAA", "BBB", "CCC", "DDD", "ZZZ"])
    lst["rule"] = {**frozen_row(rule_id=7, universe_kind="list", universe_symbols=["AAA", "BBB", "CCC", "DDD", "ZZZ"],
                                signals=["mom_12_1"], hold_top=5, keep_rank=10, cadence="monthly"),
                   "state": "testing"}
    lst["request"]["prereg_sha256"] = lst["rule"]["prereg_sha256"]
    s, out, rows = run([lst], loader=no_history)
    fin = s.finished[0]
    assert fin["p_state"] == "could_not_run" and "ZZZ" in fin["p_result"]["missing"]
    assert len(rows) == 1 and rows[0]["n_trials"] == 0


def test_the_window_is_the_gates_research_window_and_ends_before_the_hold_out():
    from kaibot.evaluation import gate_v3 as g3
    from kaibot.evaluation import holdout

    w = rt.window(g3.GateV3.load(), holdout.load())
    assert w == ("2017-05-01", "2024-12-31")
    assert not holdout.load().holds(holdout._day(w[1], "end"))


def test_the_runner_is_not_in_the_engine_and_needs_no_service_key():
    """Research-runner job, never the live loop: the module lives outside src/kaibot/engine/, the engine never
    imports it, and it signs in as the helper (helper.env), never with a service key."""
    src = Path(rt.__file__).read_text()
    assert "/engine/" not in rt.__file__.replace("\\", "/")
    assert "SERVICE" not in src and "service_role" not in src
    engine = Path(rt.__file__).resolve().parents[1] / "engine"
    assert not any("rule_tests" in p.read_text() for p in engine.glob("*.py"))
    assert "kaibot.evaluation.rule_tests" in src  # its own command line


# ---------------------------------------------------------------- the pre-registration's database variant


def test_require_frozen_accepts_the_frozen_text_and_refuses_anything_else():
    from kaibot.evaluation import prereg

    row = frozen_row()
    text, sha = row["prereg_text"], row["prereg_sha256"]
    assert prereg.require_frozen("user_rule_7", text, sha) == sha
    bad = {
        "not a user rule": ("trend_momentum", text, sha),
        "sha256": ("user_rule_7", text + " ", sha),
        "another rule": ("user_rule_8", text, sha),
        "never a family's primary": ("user_rule_7", text.replace("hypothesis:** false", "hypothesis:** true"), None),
        "unfinished": ("user_rule_7", text.replace("Winners keep winning.", "(not written yet)"), None),
        "lacks": ("user_rule_7", text.replace("## Hypothesis", "## Idea"), None),
        "no frozen": ("user_rule_7", "", None),
    }
    for words, (rule, t, s) in bad.items():
        s = s or hashlib.sha256(t.encode()).hexdigest()
        with pytest.raises(prereg.PreregError, match=words):
            prereg.require_frozen(rule, t, s)
