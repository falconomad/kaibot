"""M26 ticket 12.3 (#872; audit 3 O-7): a runner job cut off mid-run (the Mac went down; done.json still says
`started`) is reported as interrupted on the next tick, and the jobs that need it do not run.

The case that made the ticket: `index-core-book-80-after812-2026-11-27` was cut off on 28 Nov; the runner skipped
it and ran the 97% book, the 15:50 re-run and the re-score, which opened PR #912 without the 80% book."""

from __future__ import annotations

import json

from test_research_runner import (  # noqa: F401  (its autouse fixtures too)  # noqa: F401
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


def _started(tmp_path, jid, issue=600):
    st = tmp_path / "state"
    st.mkdir(exist_ok=True)
    (st / "done.json").write_text(json.dumps({jid: {"status": "started", "started": "2026-11-28T00:40:00Z",
                                                    "script": "scripts/index_core.py", "issue": issue}}))


def test_a_started_job_without_a_process_is_reported_interrupted_and_its_dependant_does_not_run(tmp_path):
    _started(tmp_path, "A")
    b = {**job("B"), "needs": ["A"]}
    res, run, popen = tick(tmp_path, [job("A"), b], run=FakeRun(gh_ok=True))
    assert res == {"A": "interrupted", "B": "blocked"} and popen.cmds == []
    done = json.loads((tmp_path / "state" / "done.json").read_text())
    assert done["A"]["status"] == "interrupted" and "B" not in done
    md = (tmp_path / "state" / "out" / "A.md").read_text()
    assert "**interrupted**" in md and "`B`" in md
    bodies = [body for _, body in run.posted]
    assert any("job `A` was **interrupted**" in x for x in bodies)
    assert any("did not run job `B`" in x and "`A` (interrupted)" in x for x in bodies)
    log = (tmp_path / "state" / "runner.log").read_text()
    assert "A: INTERRUPTED" in log and "B: blocked" in log
    # the next tick says nothing new and still does not run B
    res, run, popen = tick(tmp_path, [job("A"), b], run=FakeRun(gh_ok=True))
    assert res == {"B": "blocked"} and popen.cmds == [] and run.posted == []


def test_the_same_run_queued_again_under_a_new_id_unblocks_the_dependant(tmp_path):
    _started(tmp_path, "A")
    b = {**job("B", args=["--universe", "today"]), "needs": ["A"]}
    tick(tmp_path, [job("A"), b])
    res, _, popen = tick(tmp_path, [job("A"), job("A2"), b])
    assert res == {"A2": "ok", "B": "ok"} and len(popen.cmds) == 2


def test_a_dependant_waits_while_its_need_has_not_run(tmp_path):
    b = {**job("B"), "needs": ["A"]}
    res, run, popen = tick(tmp_path, [b, job("A")], run=FakeRun(gh_ok=True))
    assert res == {"B": "waiting", "A": "ok"} and len(popen.cmds) == 1 and len(run.posted) == 1
    res, _, _ = tick(tmp_path, [b, job("A")])
    assert res == {"B": "ok"}


def test_a_results_job_needs_every_earlier_job_of_its_batch(tmp_path):
    """An export or re-score (writes docs/research/results/) with a note waits for every earlier job with the
    same note, named or not: the re-score of #912 would not have run."""
    note = "re-run after #812 (726-key universe)"
    _started(tmp_path, "book80")
    batch = [{**job("book80-old"), "note": "first run"},
             {**job("book27", args=["--start", "2017-05-01"]), "note": note},
             {**job("book80"), "note": note},
             {**job("book97", args=["--universe", "today"]), "note": note},
             {"id": "rescore", "script": "scripts/gate_v3_rescore.py", "args": [], "posts_to_issue": 812,
              "note": note}]
    res, run, popen = tick(tmp_path, batch, run=FakeRun(gh_ok=True))
    # book80-old ran the same arguments earlier: it is the run book80 replaces, never its stand-in
    assert res == {"book80": "interrupted", "book80-old": "ok", "book27": "ok", "book97": "ok", "rescore": "blocked"}
    assert not any("gate_v3_rescore" in " ".join(c) for c in popen.cmds)
    assert any("`rescore`" in body for _, body in run.posted if "interrupted" in body)


def test_needs_must_name_other_valid_ids():
    cfg = rr.load_allowed()
    for bad in (["A", 3], "A", ["bad id!"], ["j1"]):
        try:
            rr.check_job({**job("j1"), "needs": bad}, cfg)
        except rr.JobError as e:
            assert "needs" in str(e)
        else:
            raise AssertionError(bad)
    assert rr.check_job({**job("j1"), "needs": ["A", "B"]}, cfg).needs == ("A", "B")
