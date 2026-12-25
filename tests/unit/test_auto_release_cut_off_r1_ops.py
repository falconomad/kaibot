"""Audit loop, round 1, R1-OPERATIONS-2: an install cut off half way (a restart of the Mac, a power cut, a kill) is
finished, rolled back and told by the next run in the window.

The real job, release.sh and service.sh on the checkout of test_auto_release.py. The job is killed (SIGKILL, with every
process it started) at one exact place: a stand-in `bash` or `launchctl` stops there and the test kills it. Then the
job runs again, as launchd starts it every 30 minutes."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from datetime import datetime

import pytest
from test_auto_release import FAKE_LAUNCHCTL, SCRIPTS, ar, git, github, history, job, mac, pings  # noqa: F401

NEW, OLD = "rel-20261202-1", "rel-20261130-1"
AGE0 = {"KAIBOT_AUTO_RELEASE_MIN_AGE_S": "0"}
# FREEZE=<before|after> <a command>: stops there (the first time only) until the test kills the job
BASH = """#!/bin/bash
F="$FAKE_DIR"
stop_here() { [ "$FREEZE" = "$1" ] && [ ! -e "$F/frozen" ] && { touch "$F/frozen"; sleep 60; }; }
stop_here "before $*"
/bin/bash "$@"; rc=$?
stop_here "after $*"
exit $rc
"""
FREEZE_LAUNCHCTL = FAKE_LAUNCHCTL.replace('case "$1" in', '[ "$FREEZE" = "launchctl $1" ] && [ ! -e "$F/frozen" ] && '
                                          '{ touch "$F/frozen"; sleep 60; }\ncase "$1" in', 1)


def frozen(m):
    return (m["fake"] / "frozen").exists()


def kill_at(m, freeze="", when=frozen, env=None):
    """Start the job and kill it, with all it started, once `when(m)`; `freeze`: where it stops to be killed."""
    (m["fake"] / "bin/bash").write_text(BASH)
    (m["fake"] / "bin/bash").chmod(0o755)
    if freeze.startswith("launchctl"):
        (m["fake"] / "bin/launchctl").write_text(FREEZE_LAUNCHCTL)
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update({**m["env"], "FREEZE": freeze, **(env or {})})
    (m["fake"] / "frozen").unlink(missing_ok=True)
    p = subprocess.Popen([sys.executable, str(SCRIPTS / "auto_release.py"), "--repo", str(m["eng"])], cwd=m["eng"],
                         env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(10000):
            if when(m):
                break
            assert p.poll() is None, "the job ended before the kill"
            time.sleep(0.002)
        else:
            raise AssertionError("the place of the kill was never reached")
    finally:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()


def pin(m):
    return (m["eng"] / "data/RELEASE").read_text().strip()


def runs(m):
    return (m["eng"] / "data/live/running_release").read_text().split("@")[0]


def starts(m):
    f = m["fake"] / "calls"
    return [ln.split()[1] for ln in f.read_text().splitlines()] if f.exists() else []


def marker(m):
    return m["eng"] / "data/auto_release/promoting"


def refused(m):
    f = m["eng"] / "data/auto_release/refused"
    return f.read_text() if f.exists() else ""


def fails(m):
    return [b for p, b in m["got"] if p == "/check/fail"]


def settle(m):
    old = datetime.now().timestamp() - 600
    os.utime(m["eng"] / "data/live/running_release", (old, old))


def later(m, day=7, env=None):
    """A run in Monday's window (the kill was on Saturday), without waiting for the settled start."""
    return job(m, env={"KAIBOT_AUTO_RELEASE_NOW": f"2026-12-{day:02d}T17:00:00-05:00", **AGE0, **(env or {})})


# ---------------------------------------------------------------- the kill at each step
@pytest.mark.parametrize("freeze", [
    f"before scripts/release.sh {NEW}", f"after scripts/release.sh {NEW}", "launchctl kill", "launchctl kickstart",
    "after scripts/service.sh restart"])
@pytest.mark.parametrize("bad", [False, True])
def test_the_next_run_finishes_an_install_that_was_cut_off(mac, freeze, bad):  # noqa: F811
    if bad:
        (mac["fake"] / "bad").write_text(NEW + "\n")
    kill_at(mac, freeze)
    assert marker(mac).read_text() == f"{NEW} {OLD} 2026-12-05T17:00:00Z 1\n" and not fails(mac)
    r = later(mac)
    assert not marker(mac).exists(), r.stdout + r.stderr
    assert runs(mac) == pin(mac) == (OLD if bad else NEW), history(mac)
    assert (mac["fake"] / "state").read_text().strip() == "running"
    if bad:  # judged on its own start: refused, rolled back and told once
        assert r.returncode == 1 and refused(mac).startswith(f"{NEW} 2026-12-07T22:00:00Z cause=code the start failed")
        assert len(fails(mac)) == 1 and f"rolled back to {OLD}: healthy" in fails(mac)[0]
    else:  # a good release is never refused or rolled back for the cut
        assert r.returncode == 0 and refused(mac) == "" and not fails(mac) and "rollback" not in history(mac)
        assert starts(mac)[-1] == NEW
    if freeze == "after scripts/service.sh restart" and not bad:
        assert starts(mac) == [NEW]  # it was running well: no second restart


def test_a_start_that_is_still_going_on_gets_its_time(mac):  # noqa: F811
    """The Mac came up a moment ago: the engine runs but has not settled yet. No restart on top of it."""
    kill_at(mac, "after scripts/service.sh restart")
    r = later(mac, env={"KAIBOT_AUTO_RELEASE_MIN_AGE_S": "3", "KAIBOT_AUTO_RELEASE_HEALTH_MIN": "0.2"})
    assert r.returncode == 0 and starts(mac) == [NEW] and f"{NEW} is healthy: its install was cut off" in history(mac)
    assert not marker(mac).exists() and not fails(mac)


def test_an_engine_that_waits_after_a_refused_start_is_not_healthy(mac):  # noqa: F811
    """service_run.sh stays `running` for five minutes after exit code 5: its own words count, not only its state."""
    kill_at(mac, "after scripts/service.sh restart")
    log = mac["logs"] / "engine.log"
    log.write_text(log.read_text() + "2026-12-05 12:01:00 service engine refused to start (exit code 5): x\n")
    r = later(mac)
    assert r.returncode == 0 and starts(mac) == [NEW, NEW] and not marker(mac).exists()


# ---------------------------------------------------------------- the kill in and after the verdict
@pytest.mark.parametrize("freeze, restarts", [
    (f"before scripts/release.sh {OLD}", [NEW, OLD]),  # refused, the roll-back not begun
    (f"after scripts/release.sh {OLD}", [NEW, OLD]),  # pinned back, not restarted
    ("a roll-back that worked, before its alarm", [NEW, OLD])])
def test_a_roll_back_that_was_cut_off_is_finished_and_told(mac, freeze, restarts):  # noqa: F811
    (mac["fake"] / "bad").write_text(NEW + "\n")
    done = f"rollback to {OLD}: healthy"
    kill_at(mac, freeze, **({"when": lambda m: done in history(m)} if freeze.startswith("a roll") else {}))
    assert marker(mac).exists() and refused(mac).count(NEW) == 1
    n = len(fails(mac))
    r = later(mac)
    assert r.returncode == 1 and starts(mac) == restarts and pin(mac) == runs(mac) == OLD, history(mac)
    assert refused(mac).count(NEW) == 1 and "cause=code" in refused(mac)  # not counted twice
    assert len(fails(mac)) == n + 1 and "Traceback" not in r.stderr
    assert "engine exited with code 1" in fails(mac)[-1] and done.replace("rollback", "rolled back") in fails(mac)[-1]
    assert not marker(mac).exists()
    settle(mac)
    assert later(mac, 8).returncode == 0 and pin(mac) == "rel-20261201-1"  # the next good one is installed as ever


def test_a_release_that_came_up_after_its_failed_verdict_is_not_rolled_back(mac):  # noqa: F811
    """The roll-back was cut off, and since then the engine has run the new release well: it stays."""
    (mac["fake"] / "bad").write_text(NEW + "\n")
    kill_at(mac, f"before scripts/release.sh {OLD}")
    (mac["fake"] / "bad").unlink()
    subprocess.run([str(mac["fake"] / "bin/launchctl"), "kickstart"], cwd=mac["eng"], check=True,
                   env={**os.environ, **mac["env"]})  # launchd's own restart after the crash
    log = mac["logs"] / "engine.log"
    assert "exited with code 1" in log.read_text()
    r = later(mac)
    assert r.returncode == 0 and starts(mac) == [NEW, NEW] and pin(mac) == NEW and not marker(mac).exists()


def test_a_roll_back_that_was_pinned_already_is_restarted(mac):  # noqa: F811
    """Pinned back but not restarted, and the failed release runs on: the pin decides, so the next start is watched."""
    slow = {"KAIBOT_AUTO_RELEASE_SETTLE_S": "60"}  # it never settles in the time given: "no healthy start"
    (mac["fake"] / "bin/launchctl").write_text(FAKE_LAUNCHCTL.replace("INFO engine lease taken (host", "INFO x (host"))
    kill_at(mac, f"after scripts/release.sh {OLD}", env=slow)
    (mac["fake"] / "bin/launchctl").write_text(FAKE_LAUNCHCTL)
    assert pin(mac) == OLD and runs(mac) == NEW
    r = later(mac)
    assert r.returncode == 1 and pin(mac) == runs(mac) == OLD and starts(mac) == [NEW, OLD], history(mac)
    assert len(fails(mac)) == 1 and not marker(mac).exists()


def test_after_a_healthy_verdict_nothing_is_left(mac):  # noqa: F811
    kill_at(mac, when=lambda m: f"{NEW} is healthy" in history(m))
    r = later(mac)
    assert r.returncode == 0 and starts(mac) == [NEW] and pin(mac) == NEW and not marker(mac).exists()
    assert not fails(mac) and refused(mac) == ""


@pytest.mark.parametrize("bad", ["", OLD])
def test_a_finished_promotion_leaves_no_marker(mac, bad):  # noqa: F811
    """Healthy, or a roll-back that fails itself: told as before, and later runs do not restart the engine again."""
    if bad:
        (mac["fake"] / "bad").write_text(f"{NEW}\n{OLD}\n")
    assert job(mac).returncode == (1 if bad else 0)
    assert not marker(mac).exists()
    n = len(starts(mac))
    if bad:
        assert len(fails(mac)) == 1 and "ALSO FAILED (the start failed" in fails(mac)[0]
        assert later(mac).returncode == 0 and len(starts(mac)) == n and len(fails(mac)) == 1


# ---------------------------------------------------------------- it can neither loop nor block
def test_an_install_cut_off_twice_is_rolled_back(mac):  # noqa: F811
    for _ in range(2):
        kill_at(mac, "launchctl kickstart")
        (mac["fake"] / "bin/launchctl").write_text(FAKE_LAUNCHCTL)
    assert marker(mac).read_text().split()[-1] == "2"
    r = later(mac)
    assert r.returncode == 1 and pin(mac) == runs(mac) == OLD and starts(mac) == [OLD], history(mac)
    assert "cause=outside its install was cut off 2 times" in refused(mac)  # tried again at the next window
    assert len(fails(mac)) == 1 and not marker(mac).exists()
    settle(mac)
    assert later(mac, 8).returncode == 0 and pin(mac) == NEW


@pytest.mark.parametrize("text", ["", "x\n", f"{NEW} {OLD}\n", f"{NEW} {OLD} 2026-12-05T17:00:00Z one\n",
                                  f"{NEW} main 2026-12-05T17:00:00Z 1\n", f"{NEW} {OLD} 2026-12-05T17:00:00Z 1\n"])
def test_a_damaged_or_old_marker_never_stands_in_the_way(mac, text):  # noqa: F811
    marker(mac).parent.mkdir(parents=True)
    marker(mac).write_text(text)  # the pin is still the old release: nothing was changed
    assert job(mac).returncode == 0 and pin(mac) == runs(mac) == NEW and starts(mac) == [NEW]


def test_a_person_who_pinned_something_else_is_left_alone(mac):  # noqa: F811
    kill_at(mac, f"after scripts/release.sh {NEW}")
    (mac["eng"] / "data/RELEASE").write_text("rel-20261201-1\n")
    assert later(mac).returncode == 0
    assert starts(mac) == [] and pin(mac) == "rel-20261201-1" and not marker(mac).exists() and not fails(mac)


def test_a_pin_that_was_cut_off_while_it_was_written(mac):  # noqa: F811
    kill_at(mac, f"before scripts/release.sh {NEW}")
    (mac["eng"] / "data/RELEASE").write_text("")
    assert later(mac).returncode == 0 and pin(mac) == runs(mac) == NEW and not marker(mac).exists()


def test_a_fault_while_finishing_is_told_and_forgotten(mac, monkeypatch):  # noqa: F811
    """Whatever breaks in finish(), later installs must not wait for ever."""
    kill_at(mac, f"after scripts/release.sh {NEW}")
    for k, v in {**mac["env"], "KAIBOT_AUTO_RELEASE_NOW": "2026-12-07T17:00:00-05:00"}.items():
        monkeypatch.setenv(k, v)

    def broken(self, cut):
        raise ValueError("x")
    monkeypatch.setattr(ar.Job, "finish", broken)
    with pytest.raises(ValueError):
        ar.main(["--repo", str(mac["eng"])])
    assert not marker(mac).exists() and len(fails(mac)) == 1 and "could not be finished (ValueError)" in fails(mac)[0]


@pytest.mark.parametrize("why, env", [
    ("waiting for the window", {"KAIBOT_AUTO_RELEASE_NOW": "2026-12-07T11:00:00-05:00"}),
    ("clock could not be confirmed", {"GITHUB_API_URL": "http://127.0.0.1:9"}),
    ("on hold", {}), ("AUTO_RELEASE_OFF", {}), ("daily bar fetch", {})])
def test_nothing_is_finished_outside_the_window_on_hold_or_switched_off(mac, why, env):  # noqa: F811
    import fcntl

    kill_at(mac, f"after scripts/release.sh {NEW}")
    held = None
    if why == "on hold":
        (mac["eng"] / "data/HOLD").touch()
    elif why == "AUTO_RELEASE_OFF":
        (mac["eng"] / "data/AUTO_RELEASE_OFF").touch()
    elif why == "daily bar fetch":
        held = open(mac["eng"] / "data/fetch_daily.lock", "w")  # noqa: SIM115
        fcntl.flock(held, fcntl.LOCK_EX)
    try:
        assert later(mac, env=env).returncode == 0
    finally:
        if held:
            held.close()
    assert starts(mac) == [] and marker(mac).exists() and not fails(mac)
    assert why in (mac["eng"] / "data/auto_release/note").read_text()


def test_nothing_is_judged_while_the_lease_is_not_confirmed(mac):  # noqa: F811
    kill_at(mac, "after scripts/service.sh restart")
    log = mac["logs"] / "engine.log"
    text = log.read_text()
    log.write_text(text + "2026-12-05 12:02:00 ERROR engine lease renewal failed (timeout)\n")
    assert later(mac).returncode == 0 and starts(mac) == [NEW] and marker(mac).exists() and not fails(mac)
    log.write_text(text + "2026-12-05 12:03:00 INFO engine lease renewed again: entries allowed\n")
    assert later(mac).returncode == 0 and starts(mac) == [NEW] and not marker(mac).exists()


def test_the_dry_run_says_it_and_changes_nothing(mac):  # noqa: F811
    kill_at(mac, f"after scripts/release.sh {NEW}")
    before = marker(mac).read_text()
    d = job(mac, "--dry-run")
    assert d.returncode == 0 and f"WOULD FINISH the install of {NEW}" in d.stdout, d.stdout + d.stderr
    assert marker(mac).read_text() == before and starts(mac) == []


def test_a_marker_that_cannot_be_written_stops_no_install(mac):  # noqa: F811
    (mac["eng"] / "data/auto_release/promoting.tmp").mkdir(parents=True)
    r = job(mac)
    assert r.returncode == 0 and pin(mac) == NEW and "promoting could not be written" in r.stderr


# ---------------------------------------------------------------- the session began in the middle (the Mac slept)
def test_a_roll_back_that_the_session_forbids_is_done_in_the_next_window(mac):  # noqa: F811
    """The Mac slept through the health wait and woke at 11:00 on Monday: release.sh pins nothing now."""
    (mac["fake"] / "bad").write_text(NEW + "\n")
    kill_at(mac, f"before scripts/release.sh {OLD}")
    r = later(mac, env={"KAIBOT_FAKE_ET": "1 1100"})
    assert r.returncode == 1 and pin(mac) == NEW and marker(mac).exists()
    assert "the job tries again at its next run" in fails(mac)[-1] and "09:30-16:00" in fails(mac)[-1]
    r = later(mac)
    assert r.returncode == 1 and pin(mac) == runs(mac) == OLD and not marker(mac).exists()
    assert refused(mac).count(NEW) == 1


def test_an_install_is_not_finished_by_a_restart_in_the_session(mac):  # noqa: F811
    kill_at(mac, f"after scripts/release.sh {NEW}")
    for _ in range(3):
        r = later(mac, env={"KAIBOT_FAKE_ET": "1 1100"})
        assert r.returncode == 0 and starts(mac) == [], r.stdout
        assert marker(mac).read_text().split()[-1] == "1"  # not counted: nothing was started
    assert len(fails(mac)) == 1 and "3 runs in a row" in fails(mac)[0]
    assert later(mac).returncode == 0 and starts(mac) == [NEW] and not marker(mac).exists()
