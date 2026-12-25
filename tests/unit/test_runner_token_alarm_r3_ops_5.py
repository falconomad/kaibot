"""R3-OPS-5 (audit loop, 25 Dec 2026): when GitHub no longer takes the research runner's token, results stopped
arriving and the runner's check stayed green. It is an alarm now, and the comments that could not be posted are sent
once the token works again."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_research_runner import (  # noqa: F401  (its autouse fixtures too)
    FakeRun,
    _engine_elsewhere,
    _gh_on_path,
    _outside_the_quiet_window,
    _runner_token,
    job,
    rr,
    tick,
)

T0 = datetime(2026, 12, 19, 10, tzinfo=UTC)


def alarm(tmp_path, run, monkeypatch, hours=0.0, res=None):
    (tmp_path / "state").mkdir(exist_ok=True)
    monkeypatch.setattr(rr, "wall_now", lambda: T0 + timedelta(hours=hours))
    return rr.tick_problem(rr.add_token_alarm(res or {}, tmp_path / "state", run), None)


def test_a_token_github_refuses_is_an_alarm_after_an_hour_until_it_works(tmp_path, monkeypatch):
    bad, good = FakeRun(gh_ok=False), FakeRun(gh_ok=True)
    assert alarm(tmp_path, bad, monkeypatch) is None  # GitHub away for some minutes is no alarm
    assert alarm(tmp_path, bad, monkeypatch, 0.5) is None and not rr.token_red(tmp_path / "state")
    why = alarm(tmp_path, bad, monkeypatch, 1.25)
    assert why.startswith("runner cannot send its results: GitHub does not take the token")
    assert "since 2026-12-19T10:00:00+00:00" in why and "runner_token.sh --check" in why
    assert rr.token_red(tmp_path / "state")  # a long job's success ping would turn the check green
    assert alarm(tmp_path, good, monkeypatch, 1.5) is None and not rr.token_red(tmp_path / "state")
    assert alarm(tmp_path, bad, monkeypatch, 5) is None  # a new hour


def test_a_bad_token_file_is_an_alarm_at_once(tmp_path, monkeypatch, _runner_token):  # noqa: F811
    _runner_token.chmod(0o644)
    assert "cannot send its results: the runner's token" in alarm(tmp_path, FakeRun(gh_ok=True), monkeypatch)
    assert rr.token_red(tmp_path / "state")
    _runner_token.chmod(0o600)
    assert alarm(tmp_path, FakeRun(gh_ok=True), monkeypatch) is None


def test_no_token_yet_and_a_tick_that_did_not_run_are_no_alarm(tmp_path, monkeypatch, _runner_token):  # noqa: F811
    assert "locked" not in str(alarm(tmp_path, FakeRun(), monkeypatch, 9, {"_locked": "busy"}))
    _runner_token.unlink()  # never installed: the owner's login, as documented
    for hours in (0, 2):
        assert alarm(tmp_path, FakeRun(gh_ok=False), monkeypatch, hours) is None


def test_the_kept_comments_are_sent_once_when_the_token_works(tmp_path):
    jobs = [job("j1", issue=600), job("j2", issue=601)]
    res, run, _ = tick(tmp_path, jobs, run=FakeRun(gh_ok=False))
    assert res == {"j1": "ok", "j2": "ok"} and run.posted == []
    kept = tmp_path / "state" / "out"
    res, run, _ = tick(tmp_path, jobs, run=FakeRun(gh_ok=True))
    assert run.posted == [("repos/falconomad/kaibot/issues/600/comments", (kept / "j1.md").read_text()),
                          ("repos/falconomad/kaibot/issues/601/comments", (kept / "j2.md").read_text())]
    done = json.loads((tmp_path / "state" / "done.json").read_text())
    assert done["j1"]["posted"] is True and done["j2"]["posted"] is True
    _, run, _ = tick(tmp_path, jobs, run=FakeRun(gh_ok=True))
    assert run.posted == []


def test_a_comment_github_does_not_take_is_tried_three_times(tmp_path, monkeypatch):
    tick(tmp_path, [job("j1")], run=FakeRun(gh_ok=False))
    tried = []
    monkeypatch.setattr(rr, "gh_post", lambda *a, **k: tried.append(a[0]))
    for _ in range(5):
        tick(tmp_path, [job("j1")], run=FakeRun(gh_ok=True))
    assert len(tried) == 3
    assert "j1: kept comment not sent" in (tmp_path / "state" / "runner.log").read_text()


@pytest.mark.parametrize("token", [True, False])
def test_only_with_a_token_of_its_own_a_comment_is_kept_for_later(tmp_path, token, _runner_token):  # noqa: F811
    if not token:  # the owner's login was never set up: a comment from months ago is not sent when it is
        _runner_token.unlink()
    tick(tmp_path, [job("j1")], run=FakeRun(gh_ok=False))
    _, run, _ = tick(tmp_path, [job("j1")], run=FakeRun(gh_ok=True))
    assert len(run.posted) == (1 if token else 0)
