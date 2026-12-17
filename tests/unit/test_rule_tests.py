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

    def __init__(self, queue: list[dict], db_rows: list[dict] | None = None, refuse: str | None = None):
        self.queue = list(queue)
        self.finished: list[dict] = []
        self.calls: list[str] = []
        self.db_rows = db_rows  # kaibot.trial_registry as 0087's reader answers it; None: the reader fails
        self.refuse = refuse  # a message: _finish refuses a 'done' result once, as Postgres would (22023)

    def rpc(self, fn: str, args: dict):
        self.calls.append(fn)
        if fn == "kb_helper_rule_test_next":
            return self.queue.pop(0) if self.queue else None
        if fn == rt.HELPER_TRIALS:
            if self.db_rows is None:
                raise RuntimeError("could not find the function public.kb_helper_trial_rows")
            if args["p_table"] != "trial_registry":
                return []
            rows = [{"id": i + 1, "trial_id": r["trial_id"], "strategy": r["strategy"], "n_trials": r["n_trials"],
                     "row": r} for i, r in enumerate(self.db_rows)]
            return rows[args["p_offset"]:args["p_offset"] + args["p_limit"]]
        if fn == "kb_helper_rule_test_finish":
            if self.refuse and args["p_state"] == "done":
                self.refuse, msg = None, self.refuse
                from kaibot.common.helper_session import HelperError

                raise HelperError(400, msg)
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


def no_minutes(dd, end):
    return None, None, {"symbols_with_minutes": 0}


def fixture_minutes(dd, end):
    """15:50 prices for every session: the closing print itself (the fixture has no minute history)."""
    import numpy as np

    return np.array(dd.raw_c, dtype=float), np.full(dd.raw_c.shape, 1e6), {"symbols_with_minutes": len(dd.symbols)}


@pytest.fixture
def run(tmp_path):
    def go(queue, loader=fixture_loader, db_rows=(), minutes=fixture_minutes, control_runs=20, floor=None,
           refuse=None):
        session = FakeHelper(queue, None if db_rows is None else list(db_rows), refuse).load(queue)
        out = rt.run_one(session, data=tmp_path, trials_file=tmp_path / "trials.jsonl", loader=loader,
                         log=lambda *a: None, minutes=minutes, control_runs=control_runs, floor=floor)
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
    # the verdict is the gate's marks S1 to S5 and final_requires (#1565), never a sort of variants
    assert set(res["marks"]) == set(rt.MARKS) and res["verdict_rules"] == 2
    assert res["verdict"] == ("passed" if res["can_pass"] and all(m is True for m in res["marks"].values())
                              else "did_not_pass")
    assert res["fill"].startswith("at the 15:50 price") and res["benchmark"].startswith("SPY total return")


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
    assert res["family"] == {"name": f"user_rules_{OWNER}", "configurations": 2, "rules": 2}  # this user's two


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


# ---------------------------------------------------------------- audit 6: the verdict is the full gate (#1565)

ALL_MET = {k: {"met": True, "why": ""} for k in rt.MARKS}


def test_s6_1_passed_needs_every_mark_every_requirement_and_the_point_in_time_universe():
    assert rt.decide(ALL_MET, [], "sp500") == ("passed", [])
    for k in rt.MARKS:
        for state in (False, None):
            v, why = rt.decide({**ALL_MET, k: {"met": state, "why": "x"}}, [], "sp500")
            assert v == "did_not_pass", (k, state)
            assert (state is None) == bool(why), (k, state)  # an unknown mark is a reason it cannot pass


def test_s6_1_a_hand_picked_list_never_passes_whatever_its_marks():
    v, why = rt.decide(ALL_MET, [], "list")
    assert v == "did_not_pass" and why[0]["code"] == "hand_picked" and "hindsight" in why[0]["words"]


@pytest.mark.parametrize("unmet, words", [("benchmark", "price alone"), ("fill", "closing print")])
def test_s6_1_price_only_spy_or_closing_print_fills_cannot_pass(unmet, words):
    v, why = rt.decide(ALL_MET, [unmet], "sp500")
    assert v == "did_not_pass" and why[0]["code"] == f"requires_{unmet}" and words in why[0]["words"]


def list_item(symbols=("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")) -> dict:
    lst = item()
    lst["rule"] = {**frozen_row(rule_id=7, universe_kind="list", universe_symbols=list(symbols), signals=["mom_12_1"],
                                hold_top=5, keep_rank=10, cadence="monthly"), "state": "testing"}
    lst["request"]["prereg_sha256"] = lst["rule"]["prereg_sha256"]
    return lst


def test_s6_1_a_test_on_a_hand_picked_list_is_exploratory_only_and_says_so(run):
    def any_loader(rule, start, end):
        from kaibot.engine import daily_report as dr

        return dr.load_fixture(dr.FIXTURE)

    s, out, rows = run([list_item()], loader=any_loader)
    res = s.finished[0]["p_result"]
    assert s.finished[0]["p_state"] == "done"
    assert res["verdict"] == "did_not_pass" and res["can_pass"] is False and res["exploratory_only"] is True
    assert res["cannot_pass_because"][0]["code"] == "hand_picked"
    assert res["sentence"].startswith("Exploratory only: your list was picked today, with hindsight")
    assert "cannot pass" in res["sentence"] and "exploratory only" in res["universe"]
    assert res["marks"]["s5_point_in_time"] is False and res["chance_control"]["runs"] == 0


def test_s6_1_the_matched_control_runs_and_s3_is_judged_with_the_runs_gate_v3_asks(run):
    s, out, rows = run([item()], control_runs=20)
    res = s.finished[0]["p_result"]
    cc = res["chance_control"]
    assert cc["runs"] == 20 and cc["needed"] == 500  # a user's first rule: a family of one, 500 runs
    assert res["marks"]["s3_chance"] is None and "500 needed" in cc["words"]
    assert res["verdict"] == "did_not_pass" and not res["can_pass"]
    assert any(r["code"] == "s3_chance_not_judged" for r in res["cannot_pass_because"])
    assert "It cannot pass as it stands" in res["sentence"]
    assert rows[0]["control_runs"] == 20 and rows[0]["verdict_rules"] == 2


def test_s6_1_without_1550_prices_the_fill_is_named_and_the_test_cannot_pass(run):
    s, out, rows = run([item()], minutes=no_minutes)
    res = s.finished[0]["p_result"]
    assert res["fill"].startswith("at the closing print") and "closing print" in res["engine"]
    assert any(r["code"] == "requires_fill" for r in res["cannot_pass_because"]) and res["verdict"] != "passed"
    assert rows[0]["fill"] == "at_close"


# ---------------------------------------------------------------- S6-7: the database copy and the floor (#1571)

def earlier_test(n: int, owner: str = OWNER) -> dict:
    return {"ts": f"2026-12-0{n}T00:00:00Z", "trial_id": f"user_rule_{n}_test_{n}", "strategy": f"user_rule_{n}",
            "owner": owner, "prereg_sha256": "a" * 64, "n_trials": 1, "primary": False,
            "metrics": {"daily_active_sharpe_ann": 0.1 * n}}


def test_s6_7_the_users_earlier_tests_are_counted_from_the_database_too(run, tmp_path):
    """The local file lost its rows (as on 10 Dec); the database copy still counts the user's three earlier tests."""
    s, out, rows = run([item()], db_rows=[earlier_test(n) for n in (1, 2, 3)])
    res = s.finished[0]["p_result"]
    assert res["family"]["configurations"] == 4 and res["family"]["rules"] == 4
    assert res["registry"]["database_read"] is True
    assert res["chance_control"]["needed"] == 2000  # a family of several rules (decision 16 s.15)


def test_s6_7_an_unreadable_database_copy_leaves_s4_unjudged(run):
    s, out, rows = run([item()], db_rows=None)
    res = s.finished[0]["p_result"]
    assert res["marks"]["s4_luck"] is None and res["registry"]["database_read"] is False
    assert any(r["code"] == "s4_luck_not_judged" for r in res["cannot_pass_because"])
    assert res["verdict"] == "did_not_pass"


def test_s6_7_a_registry_below_the_committed_floor_counts_the_lost_rows(run):
    s, out, rows = run([item()], floor=50)
    res = s.finished[0]["p_result"]
    assert res["registry"]["short_by"] == 50  # nothing read before this test, 50 rows committed
    assert res["family"]["configurations"] == 51  # this test, and every lost row may have been this user's (#1441)


# ---------------------------------------------------------------- S6-14: a test never stays running (#1596)

def test_s6_14_any_error_ends_the_test_as_could_not_run_with_a_trial_row(run):
    def broken(rule, start, end):
        raise KeyError("SPY")

    s, out, rows = run([item()], loader=broken)
    fin = s.finished[0]
    assert out["status"] == fin["p_state"] == "could_not_run"
    assert "KeyError" in fin["p_result"]["missing"] and "SPY" in fin["p_result"]["missing"]
    assert len(rows) == 1 and rows[0]["n_trials"] == 0 and rows[0]["read_prices"] is True


def test_s6_14_a_test_taken_a_third_time_ends_without_reading_a_bar(run):
    third = item()
    third["request"].update(attempt=3, taken_again=True)

    def never(*a):
        raise AssertionError("a bar was read")

    s, out, rows = run([third], loader=never)
    assert s.finished[0]["p_state"] == "could_not_run" and "2 times without an answer" in \
        s.finished[0]["p_result"]["missing"]
    assert rows[0]["n_trials"] == 0


def test_s6_14_a_result_the_server_refuses_ends_the_test_instead_of_leaving_it_running(run):
    s, out, rows = run([item()], refuse="p_result.verdict: passed or did_not_pass")
    fin = s.finished[-1]
    assert out["status"] == fin["p_state"] == "could_not_run"
    assert "refused" in fin["p_result"]["missing"] and fin["p_trial"]["n_trials"] == 1  # the result was seen
