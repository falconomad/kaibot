"""#1966: an alarm when the same runner job fails twice in a row for the same reason.

For about a week every job that signs in as the helper failed with "no helper.env" and nobody saw it. Per script (a
weekly run's id changes every week) the runner keeps how often in a row it failed and why; the second failure with
the same reason turns the runner's check red, and it stays red until that script succeeds."""

from __future__ import annotations

import json

import pytest
from test_research_runner import (  # noqa: F401  (autouse fixtures)
    FakePopen,
    FakeRun,
    _engine_elsewhere,
    _gh_on_path,
    _outside_the_quiet_window,
    _runner_token,
    job,
    rr,
    tick,
)

SCRIPT = "scripts/index_core.py"
NO_HELPER = "no helper.env (docs/ops/helper_role.md): the rule tests sign in as the helper\n"


class Pinger:
    def __init__(self):
        self.sent = []

    def send(self, kind, body=""):
        self.sent.append((kind, body))

    def wait(self, timeout=0):
        pass


@pytest.fixture(autouse=True)
def _mirror(monkeypatch):
    """The registry mirror answers `match` unless a test says otherwise."""
    box = {"status": "match", "file_trials": 1, "added": 0}
    monkeypatch.setattr(rr, "mirror_registry", lambda *a, **k: dict(box))
    return box


def step(tmp_path, jid, output="ok\n", rc=0, **kw):
    """One tick with one job; what the runner's check is told after it."""
    res, run, _ = tick(tmp_path, [job(jid, **kw)], popen=FakePopen(output, rc))
    ping = Pinger()
    rr.report(ping, rr.add_failing_alarm(res, tmp_path / "state"), None)
    return ping.sent[-1], run


def comments(tmp_path):
    return {p.stem: p.read_text() for p in (tmp_path / "state" / "out").glob("*.md")}


def test_the_second_failure_in_a_row_for_the_same_reason_is_an_alarm(tmp_path):
    (kind, _), _ = step(tmp_path, "rules-2026-w51", NO_HELPER, 1)
    assert kind == "success"  # once may be chance: the comment says it, as before
    (kind, body), _ = step(tmp_path, "rules-2026-w52", NO_HELPER, 1)  # a weekly job: another id, the same script
    assert kind == "fail" and SCRIPT in body and "no helper.env" in body and "2 times in a row" in body
    assert "since 20" in body


def test_it_stays_red_on_every_tick_until_the_script_succeeds(tmp_path):
    for i in (1, 2):
        step(tmp_path, f"a{i}", NO_HELPER, 1)
    for i in range(3):  # ticks with nothing to do for it, or another script that works
        (kind, _), _ = step(tmp_path, f"other{i}", script="scripts/shadow_results.py", args=())
        assert kind == "fail"
    (kind, _), _ = step(tmp_path, "a3")
    assert kind == "success" and rr.failing(tmp_path / "state") == []


def test_two_different_reasons_are_no_alarm(tmp_path):
    step(tmp_path, "a1", NO_HELPER, 1)
    (kind, _), _ = step(tmp_path, "a2", "ValueError: the store has no SPY bar\n", 1)
    assert kind == "success"
    (kind, _), _ = step(tmp_path, "a3", "ValueError: the store has no SPY bar\n", 1)
    assert kind == "fail"


def test_the_third_failure_in_a_row_is_an_alarm_whatever_the_reasons(tmp_path):
    """QA-Ops on #1967: failures that alternate between two reasons never reached two of the same."""
    kinds = [step(tmp_path, f"a{i}", why, 1)[0][0] for i, why in
             enumerate([NO_HELPER, "helper 503: unavailable\n", NO_HELPER, "helper 503: unavailable\n"])]
    assert kinds == ["success", "success", "fail", "fail"]
    assert [k for k, v in sorted(comments(tmp_path).items()) if "Alarm" in v] == ["a2"]  # said once
    assert step(tmp_path, "a9")[0][0] == "success"


def test_once_red_another_reason_does_not_turn_it_green(tmp_path):
    for i in (1, 2):
        step(tmp_path, f"a{i}", NO_HELPER, 1)
    (kind, body), _ = step(tmp_path, "a3", "ValueError: something new\n", 1)
    assert kind == "fail" and "something new" in body and "3 times in a row" in body


def test_a_success_in_between_starts_over(tmp_path):
    step(tmp_path, "a1", NO_HELPER, 1)
    step(tmp_path, "a2")
    assert step(tmp_path, "a3", NO_HELPER, 1)[0][0] == "success"


def test_a_deferred_job_neither_counts_nor_clears(tmp_path, monkeypatch):
    step(tmp_path, "a1", NO_HELPER, 1)
    before = (tmp_path / "state" / rr.FAILURES).read_text()
    with monkeypatch.context() as m:
        m.setattr(rr, "in_quiet", lambda at: (at, at))
        res, *_ = tick(tmp_path, [job("a2")])
        assert res == {"a2": "deferred"}
    assert (tmp_path / "state" / rr.FAILURES).read_text() == before
    assert step(tmp_path, "a2", NO_HELPER, 1)[0][0] == "fail"


def test_a_job_stopped_at_its_time_limit_twice_is_an_alarm(tmp_path):
    for jid in ("a1", "a2"):
        res, *_ = tick(tmp_path, [job(jid)], popen=FakePopen("working\n", hang=True))
        assert res[jid] == "timeout"
    assert "time limit" in rr.failing(tmp_path / "state")[0]


def test_one_line_on_the_issue_per_streak(tmp_path):
    for i in range(1, 5):
        step(tmp_path, f"a{i}", NO_HELPER, 1)
    said = {k: "Alarm" in v for k, v in comments(tmp_path).items()}
    assert said == {"a1": False, "a2": True, "a3": False, "a4": False}


@pytest.mark.parametrize(("a", "b", "same"), [
    ("Traceback\nOSError: [Errno 2] No such file: '/Users/x/data/a.parquet'",
     "Traceback\nOSError: [Errno 2] No such file: '/Users/x/data/b.parquet'", True),
    ("2026-12-21T05:00:01Z job 4711 failed after 12.4 s", "2026-12-22T05:15:09Z job 4712 failed after 9.1 s", True),
    ("helper 401: not authorised", "helper 503: not authorised", False),
    ("exit code 2", "exit code 3", False),
    ("ValueError: a", "KeyError: a", False),
    ("ValueError: a\n\n[research runner] 2026-12-22T20:00:00Z: paused\n", "ValueError: a\n", True)])
def test_the_reason_without_times_ids_and_paths(a, b, same):
    r = [rr.failure_reason({"status": "failed", "rc": 1, "tail": t})[0] for t in (a, b)]
    assert (r[0] == r[1]) is same, r


def test_a_failure_without_any_output_has_a_reason():
    assert rr.failure_reason({"status": "failed", "rc": 7, "tail": "\n"})[0] == "exit 7, no output"
    assert "PermissionError" in rr.failure_reason({"status": "failed", "rc": None, "error": "PermissionError"})[0]


def test_the_alarm_is_redacted(tmp_path):
    secret = "github_pat_" + "Z9" * 40
    for i in (1, 2):
        step(tmp_path, f"a{i}", f"RuntimeError: token {secret} refused\n", 1)
    assert secret not in (tmp_path / "state" / rr.FAILURES).read_text() + rr.failing(tmp_path / "state")[0]


def test_the_registry_mirror_is_covered_and_clears_by_itself(tmp_path, _mirror):  # noqa: PT019
    _mirror.update(status="unverified", why="no helper.env (docs/ops/helper_role.md)")
    assert step(tmp_path, "a1")[0][0] == "success"
    (kind, body), _ = step(tmp_path, "b1", script="scripts/shadow_results.py", args=())  # after any job
    assert kind == "fail" and "registry mirror" in body and "no helper.env" in body
    _mirror.clear()
    _mirror.update(status="match", file_trials=1, added=0)
    assert step(tmp_path, "a2")[0][0] == "success"


def test_no_success_ping_while_it_is_red(tmp_path, monkeypatch):
    """A long job's keep-alive ping would turn the check green for a while."""
    import time

    red, ping = [True], Pinger()
    with rr.keepalive(ping, 0.01, red=lambda: red[0]):
        time.sleep(0.1)
        assert ping.sent == []
        red[0] = False
        time.sleep(0.1)
    assert ping.sent and {k for k, _ in ping.sent} == {"success"}


def test_an_alarm_can_be_put_away_by_hand(tmp_path, monkeypatch, capsys):
    """A one-off script nobody will run again would keep the check red for ever."""
    for i in (1, 2):
        step(tmp_path, f"a{i}", NO_HELPER, 1)
    monkeypatch.setattr(rr, "STATE", tmp_path / "state")
    assert rr.main(["--clear-failure", "scripts/nope.py"]) == 1
    assert rr.main(["--clear-failure", SCRIPT]) == 0 and rr.failing(tmp_path / "state") == []


def test_a_refused_or_locked_tick_says_only_that(tmp_path):
    for i in (1, 2):
        step(tmp_path, f"a{i}", NO_HELPER, 1)
    for res in ({"_locked": "busy"}, {"_refused": "x"}):
        assert rr.add_failing_alarm(dict(res), tmp_path / "state") == res


def test_an_unreadable_record_never_stops_a_tick(tmp_path):
    step(tmp_path, "a1")
    (tmp_path / "state" / rr.FAILURES).write_text("{not json")
    assert step(tmp_path, "a2", NO_HELPER, 1)[0][0] == "success"
    assert json.loads((tmp_path / "state" / rr.FAILURES).read_text())[SCRIPT]["fails"] == 1
