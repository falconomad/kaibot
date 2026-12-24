"""M26 ticket 12.5 (#874): the weekly Gate C tracking report runs through the research runner, not by hand.

- The allow-list entry is strict: no flags a job may pass; the one hold-out opening (#938) is appended by the runner
  itself, the engine journal's path likewise; the script writes only docs/research/results/tracking/.
- It runs only as a weekly job (queue.yaml `weekly:`): once per ISO week, New York time, from its weekday on, under
  the id `<id>-<YYYY>-w<NN>`. A one-off queued job of that script is rejected.
- One weekly run is exactly one of the opening's 13 reads; once the 13 are used it is not started.
- It keeps out of the quiet window around the close, and its page comes back as the runner's results pull request.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from test_research_runner import (  # noqa: F401  (its autouse fixtures too)
    ROOT,
    FakePopen,
    FakeRun,
    _engine_elsewhere,
    _gh_on_path,
    _runner_token,
    rr,
)

from kaibot.evaluation import holdout as ho

OPENING = "2026-11-30.trend_momentum.gate_c_tracking"
SCRIPT = "scripts/tracking_report.py"
TRACKING = "docs/research/results/tracking/"
# the real guard: tests/conftest.py lets every window through for synthetic bars (a patch made per test, after this
# module is imported); this test counts the reads the real `check` logs
REAL_CHECK = ho.check

FRI = datetime(2026, 12, 4, 23, 0, tzinfo=UTC)    # Friday 18:00 ET, week 49
SAT = datetime(2026, 12, 5, 15, 0, tzinfo=UTC)    # Saturday 10:00 ET, week 49
SUN = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)    # Sunday, week 49
SAT2 = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)  # Saturday, week 50
MON2 = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)   # Monday 07:00 ET, week 50
TUE2 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)   # Tuesday 07:00 ET, week 50


def weekly(wid="gate-c-tracking", script=SCRIPT, day="saturday", **extra):
    return {"id": wid, "script": script, "args": [], "weekday": day, "posts_to_issue": 874, **extra}


def mini(tmp_path, spec_extra=None) -> tuple[Path, Path]:
    """A checkout with only scripts/tracking_report.py and an allow-list naming it as main's does."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "scripts" / "tracking_report.py").write_text((ROOT / SCRIPT).read_text())
    committed = yaml.safe_load((ROOT / "ops" / "runner" / "allowed.yaml").read_text())["scripts"][SCRIPT]
    allowed = tmp_path / "allowed.yaml"
    allowed.write_text(yaml.safe_dump({"repo": "falconomad/kaibot",
                                       "scripts": {SCRIPT: {**committed, **(spec_extra or {})}}}))
    return root, allowed


def tick_at(tmp_path, monkeypatch, at, entries, run=None, popen=None, jobs=()):
    monkeypatch.setattr(rr, "wall_now", lambda: at)
    root, allowed = mini(tmp_path)
    q = tmp_path / "queue.yaml"
    q.write_text(yaml.safe_dump({"jobs": list(jobs), "weekly": entries}))
    run, popen = run or FakeRun(), popen or FakePopen()
    if popen.on_run is None:
        popen.on_run = run.job_ran
    res = rr.tick(root=root, state=tmp_path / "state", queue=q, allowed=allowed, pull=False, run=run, popen=popen,
                  python="/venv/python")
    return res, run, popen, root


class ReadingPopen(FakePopen):
    """A job that does what tracking_report.py does with the hold-out: `holdout.check` with the opening the
    runner put on its command line, the committed config, and the checkout's data/ (its access log)."""

    def __init__(self, root_of):
        super().__init__(output="HOLD-OUT OPENED\n")
        self.root_of = root_of

    def __call__(self, cmd, **kw):
        assert cmd.count("--open-holdout") == 1
        opening = cmd[cmd.index("--open-holdout") + 1]
        REAL_CHECK(None, script=cmd[4], rule="trend_momentum", data=self.root_of() / "data", opening=opening,
                 root=ROOT, argv=cmd[2:])
        return super().__call__(cmd, **kw)


# ---------------------------------------------------------------- the allow-list entry


def test_the_committed_entry_is_strict_and_names_only_the_tracking_opening():
    spec = rr.load_allowed().specs[SCRIPT]
    assert spec.flags == {}  # nothing a queued job may pass
    assert spec.holdout_opening == OPENING and spec.engine_journal and not spec.env and spec.heavy  # #1104: no .env
    assert spec.writes == (TRACKING,) and spec.timeout_min <= 60
    o = ho.load(ROOT).opening(OPENING)
    assert o.purpose == "gate_c_tracking" and o.max_runs == 13 and "tracking_report.py" in o.scripts
    assert "--open-holdout" in rr.FORBIDDEN_FLAGS  # still never a queued flag


@pytest.mark.parametrize(("opening", "match"), [
    ("no-such-opening", "not an opening"),
    ("2026-11-30.trend_momentum.final", "not an opening"),
])
def test_an_opening_that_is_not_committed_is_refused(tmp_path, opening, match):
    root, allowed = mini(tmp_path, {"holdout_opening": opening})
    with pytest.raises(rr.JobError, match=match):
        rr.load_allowed(allowed, root)


def test_only_a_gate_c_tracking_opening_that_names_the_script_is_accepted(tmp_path):
    root, allowed = mini(tmp_path)
    cfg = yaml.safe_load((ROOT / "config" / "holdout.yaml").read_text())
    cfg["openings"] += [{"id": "x.final", "rule": "trend_momentum", "purpose": "final_check", "max_runs": 1,
                         "scripts": ["tracking_report.py"], "decided_by": "P", "decided_on": "2026-11-30",
                         "reason": "r"},
                        {"id": "x.other", "rule": "trend_momentum", "purpose": "gate_c_tracking", "max_runs": 3,
                         "scripts": ["momentum_core.py"], "decided_by": "P", "decided_on": "2026-11-30",
                         "reason": "r"}]
    (root / "config").mkdir()
    (root / "config" / "holdout.yaml").write_text(yaml.safe_dump(cfg))
    for opening, match in (("x.final", "final_check"), ("x.other", "does not name this script")):
        a = tmp_path / f"{opening}.yaml"
        spec = yaml.safe_load(allowed.read_text())
        spec["scripts"][SCRIPT]["holdout_opening"] = opening
        a.write_text(yaml.safe_dump(spec))
        with pytest.raises(rr.JobError, match=match):
            rr.load_allowed(a, root)


def test_the_committed_weekly_entry_is_valid_and_gets_one_id_per_iso_week():
    cfg = rr.load_allowed()
    (entry,) = [w for w in rr.load_weekly() if w["id"] == "gate-c-tracking"]
    # Monday (the Mac is off at weekends, owner's decision of 4 Dec 2026): due on every weekday of its ISO week
    assert entry["script"] == SCRIPT and entry["weekday"] == "monday" and entry["posts_to_issue"] == 874
    raw, wid = rr.weekly_run(entry, FRI)
    j = rr.check_job(raw, cfg, wid)
    assert j.id == "gate-c-tracking-2026-w49" and j.weekly == "gate-c-tracking" and j.args == ()
    assert rr.weekly_run(entry, SAT)[0]["id"] == j.id
    assert rr.weekly_run(entry, MON2)[0]["id"] == "gate-c-tracking-2026-w50"
    assert rr.weekly_run(entry, TUE2)[0]["id"] == "gate-c-tracking-2026-w50"  # a Monday the Mac missed


def test_the_command_carries_the_opening_once_and_the_engine_journal_and_no_env(monkeypatch, tmp_path):
    monkeypatch.setenv(rr.ENGINE_CHECKOUT_ENV, str(tmp_path / "engine"))
    raw, wid = rr.weekly_run(next(w for w in rr.load_weekly() if w["id"] == "gate-c-tracking"), SAT)
    cmd = rr.argv(rr.check_job(raw, rr.load_allowed(), wid), "/venv/python")
    assert cmd[:4] == [*rr.NICE] + ["/venv/python"] and cmd[4].endswith(SCRIPT)
    assert cmd.count("--open-holdout") == 1 and cmd[cmd.index("--open-holdout") + 1] == OPENING
    assert cmd[cmd.index("--journal") + 1] == str(tmp_path / "engine" / "data" / "live" / "journal.sqlite")
    assert "--env" not in cmd  # #1104: the paper record comes from the journal, no Supabase key
    assert not {"--data", "--out", "--run-id", "--fixture", "--universe-file"} & set(cmd)


@pytest.mark.parametrize("args", [["--fixture"], ["--open-holdout", OPENING], ["--run-id", "3"],
                                  ["--out", "/tmp/x"], ["--journal", "/tmp/j"]])
def test_a_weekly_run_may_pass_no_argument(args):
    raw, wid = rr.weekly_run({**rr.load_weekly()[0], "args": args}, SAT)
    with pytest.raises(rr.JobError):
        rr.check_job(raw, rr.load_allowed(), wid)


def test_a_one_off_job_of_the_tracking_script_is_rejected_and_never_run(tmp_path, monkeypatch):
    one_off = {"id": "tracking-now", "script": SCRIPT, "args": [], "posts_to_issue": 874}
    res, run, popen, _ = tick_at(tmp_path, monkeypatch, FRI, [], jobs=[one_off], run=FakeRun(gh_ok=True))
    assert res == {"tracking-now": "rejected"} and popen.cmds == []
    assert "runs only as a weekly job" in run.posted[0][1]
    # nor can a one-off job pass itself off as a weekly one
    with pytest.raises(rr.JobError, match="unknown keys"):
        rr.check_job({**one_off, "weekday": "saturday"}, rr.load_allowed())


def test_a_weekly_job_needs_a_weekday_and_no_needs():
    cfg = rr.load_allowed()
    for bad, match in (({"weekday": "caturday"}, "needs a weekday"), ({"needs": ["x"]}, "unknown keys")):
        raw, wid = rr.weekly_run(weekly(**bad) if "needs" in bad else weekly(day=bad["weekday"]), SAT)
        with pytest.raises(rr.JobError, match=match):
            rr.check_job(raw, cfg, wid)


# ---------------------------------------------------------------- the schedule


def test_it_runs_once_a_week_from_its_weekday(tmp_path, monkeypatch):
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, FRI, [weekly()])
    assert res == {} and popen.cmds == []  # Friday: not yet
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, SAT, [weekly()])
    assert res == {"gate-c-tracking-2026-w49": "ok"} and len(popen.cmds) == 1
    for at in (SAT, SUN):  # later ticks of the same week: done
        res, _, popen, _ = tick_at(tmp_path, monkeypatch, at, [weekly()])
        assert res == {} and popen.cmds == []
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, SAT2, [weekly()])
    assert res == {"gate-c-tracking-2026-w50": "ok"} and len(popen.cmds) == 1
    done = json.loads((tmp_path / "state" / "done.json").read_text())
    assert {k for k in done} == {"gate-c-tracking-2026-w49", "gate-c-tracking-2026-w50"}


def test_one_weekly_run_uses_exactly_one_of_the_openings_13_reads(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    popen = ReadingPopen(lambda: root)
    res, _, _, root = tick_at(tmp_path, monkeypatch, SAT, [weekly()], popen=popen)
    assert res == {"gate-c-tracking-2026-w49": "ok"}
    rows = ho.read_log(root / "data")
    assert len(rows) == 1 and rows[0]["opening"] == OPENING and rows[0]["read"] == 1 and rows[0]["max_runs"] == 13
    spec = rr.load_allowed().specs[SCRIPT]
    assert rr.holdout_reads(spec, root) == (1, 13)
    for at in (SAT, SUN):  # the rest of the week: no second read
        tick_at(tmp_path, monkeypatch, at, [weekly()], popen=ReadingPopen(lambda: root))
    assert rr.holdout_reads(spec, root) == (1, 13)
    tick_at(tmp_path, monkeypatch, SAT2, [weekly()], popen=ReadingPopen(lambda: root))
    assert rr.holdout_reads(spec, root) == (2, 13)


def test_once_the_13_reads_are_used_it_is_not_started_and_says_so_once_a_week(tmp_path, monkeypatch):
    root, _ = mini(tmp_path)
    (root / "data").mkdir()
    (root / "data" / ho.ACCESS_LOG).write_text("".join(json.dumps({"opening": OPENING, "read": i + 1}) + "\n"
                                                       for i in range(13)))
    res, run, popen, _ = tick_at(tmp_path, monkeypatch, SAT, [weekly()], run=FakeRun(gh_ok=True))
    assert res == {"gate-c-tracking-2026-w49": "exhausted"} and popen.cmds == []
    (path, body), = run.posted
    assert path.endswith("/issues/874/comments") and "used 13 of its 13 reads" in body and OPENING in body
    res, run, popen, _ = tick_at(tmp_path, monkeypatch, SUN, [weekly()], run=FakeRun(gh_ok=True))
    assert res == {} and run.posted == [] and popen.cmds == []


def prices_through(tmp_path, day):  # the store's fetch-complete marker (#1972: else the job waits for the prices)
    store = tmp_path / "repo" / "data" / "daily"
    store.mkdir(parents=True)
    (store / "fetch_complete.json").write_text(json.dumps({"through": day}))


def test_it_keeps_out_of_the_quiet_window_around_the_close(tmp_path, monkeypatch):
    prices_through(tmp_path, "2026-12-04")
    in_window = datetime(2026, 12, 4, 20, 45, tzinfo=UTC)  # Friday 15:45 ET, a session
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, in_window, [weekly(day="friday")])
    assert res == {"gate-c-tracking-2026-w49": "deferred"} and popen.cmds == []
    after = datetime(2026, 12, 4, 21, 30, tzinfo=UTC)  # 16:30 ET: the window is over (#1966)
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, after, [weekly(day="friday")])
    assert res == {"gate-c-tracking-2026-w49": "ok"} and len(popen.cmds) == 1


def test_the_page_comes_back_through_the_runners_results_pull_request(tmp_path, monkeypatch):
    changes = {TRACKING + "trend_momentum.md": " M", TRACKING + "trend_momentum.json": " M"}
    root = tmp_path / "repo"
    for rel in changes:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("tracking page\n")
    run = FakeRun(gh_ok=True, job_changes=changes)
    res, run, _, _ = tick_at(tmp_path, monkeypatch, SAT, [weekly()], run=run)
    assert res == {"gate-c-tracking-2026-w49": "ok"}
    (c,) = run.commits
    assert c["branch"] == "runner/gate-c-tracking-2026-w49" and set(c["files"]) == set(changes)
    (pr,) = run.prs
    assert pr["head"] == "runner/gate-c-tracking-2026-w49" and pr["base"] == "main" and "#874" in pr["body"]
    assert run.branch == "main" and run.changes == {}


def test_a_change_outside_the_tracking_folder_is_held(tmp_path, monkeypatch):
    run = FakeRun(gh_ok=True, job_changes={"docs/research/results/README.md": " M"})
    res, run, _, _ = tick_at(tmp_path, monkeypatch, SAT, [weekly()], run=run)
    assert run.commits == [] and (tmp_path / "state" / rr.PAUSED).exists()


def test_the_weekly_listings_report_is_valid_offline_and_carries_no_opening():
    """#376: the weekly 30-night false-alarm check of the new-listing watch; no hold-out opening, no journal."""
    (entry,) = [w for w in rr.load_weekly() if w["id"] == "listings-watch-report"]
    # Monday (the Mac is off at weekends, owner's decision of 4 Dec 2026): due on every day of its ISO week
    assert entry["script"] == "scripts/fetch_listings.py" and entry["weekday"] == "monday"
    assert entry["posts_to_issue"] == 376
    w50 = "listings-watch-report-2026-w50"
    assert rr.weekly_run(entry, MON2)[0]["id"] == rr.weekly_run(entry, TUE2)[0]["id"] == w50
    assert all(w["weekday"] not in ("saturday", "sunday") for w in rr.load_weekly()), "the Mac is off at weekends"
    raw, wid = rr.weekly_run(entry, SAT)
    j = rr.check_job(raw, rr.load_allowed(), wid)
    assert j.id == "listings-watch-report-2026-w49" and j.args == ("--report",)
    cmd = rr.argv(j, "/venv/python")
    assert "--open-holdout" not in cmd and "--journal" not in cmd and cmd.count("--env") == 1
