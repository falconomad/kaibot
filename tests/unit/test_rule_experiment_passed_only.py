"""#1474 (decision 25 s.2 point 6 and s.4, the owner on 14 Dec 2026): the engine never starts a paper experiment for
a rule that did not pass its own test, even when a stored row says `experiment`. The check reads the stored test
result (the same reading as migration 0083's `kaibot.rule_passed_refusal`), never a flag."""

from __future__ import annotations

import pytest

from kaibot.strategies import registry
from kaibot.strategies import rule_experiment as rx

PASSED = {"state": "done", "kind": "test", "result": {"verdict": "passed", "verdict_rules": 2}}


def rule(state: str = "tested", universe_kind: str = "sp500") -> dict:
    return {"id": 7, "state": state, "universe_kind": universe_kind}


def test_a_passed_rule_may_start():
    assert rx.refusal(rule(), PASSED) is None
    assert rx.may_start(rule(), PASSED) is True


@pytest.mark.parametrize("r, req, why", [
    (rule("draft"), None, "draft"),
    (rule("frozen"), {"state": "queued", "kind": "test", "result": None}, "queued"),
    (rule("frozen"), None, "queued"),
    (rule("testing"), {"state": "running", "kind": "test", "result": None}, "testing"),
    (rule(), {"state": "could_not_run", "kind": "test", "result": {"missing": "x"}}, "could_not_run"),
    (rule(), {"state": "done", "kind": "test", "result": {"verdict": "did_not_pass"}}, "did_not_pass"),
    (rule(), {"state": "done", "kind": "test", "result": None}, "no_result"),
    (rule(), {"state": "done", "kind": "test", "result": {}}, "no_result"),
    (rule(), {"state": "done", "kind": "test", "result": "passed"}, "no_result"),
    (rule(), {"state": "done", "kind": "final_check", "result": {"verdict": "passed"}}, "queued"),
    # #1565 (audit 6 S6-1): a list picked with hindsight, and a "passed" of the earlier verdict rules
    (rule(universe_kind="list"), PASSED, "hand_picked"),
    (rule(), {"state": "done", "kind": "test", "result": {"verdict": "passed"}}, "earlier_rules"),
    (rule(), {"state": "done", "kind": "test", "result": {"verdict": "passed", "verdict_rules": 1}}, "earlier_rules"),
    (rule(), {"state": "done", "kind": "test", "result": {"verdict": "passed", "verdict_rules": True}},
     "earlier_rules"),
    (rule("retired"), PASSED, "retired"),
    (None, PASSED, "no_rule"),
])
def test_every_other_rule_is_refused(r, req, why):
    assert rx.refusal(r, req) == why
    assert rx.may_start(r, req) is False


@pytest.mark.parametrize("state", ["experiment", "passed", "running"])
def test_a_hand_written_row_saying_experiment_is_not_enough(state):
    """A row whose state was written by hand ('experiment', 'passed') with no passed test behind it is refused."""
    assert rx.refusal(rule(state), {"state": "done", "kind": "test", "result": {"verdict": "did_not_pass"}}) \
        == "did_not_pass"
    assert rx.may_start(rule(state), None) is False
    assert rx.may_start(rule(state), PASSED) is False  # only `tested` with a passed result counts


def test_a_flag_sent_with_the_rule_is_ignored():
    assert rx.may_start({**rule("draft"), "passed": True, "verdict": "passed"}, None) is False


def test_no_user_rule_can_be_switched_on_by_a_level_today():
    """The engine runs only registry rules; a user rule has no evidence row, so `may_run_on_paper` is false."""
    assert registry.may_run_on_paper("user_rule_7") is False
