"""Audit loop, round 1, R1-OPERATIONS-3: a pin that failed for a reason outside the release (the Mac slept into the
session, a full disk, a file changed by hand) does not refuse a good release for good. The real job and release.sh."""

from __future__ import annotations

import pytest
from test_auto_release import ar, github, history, job, mac, pings  # noqa: F401

NEW, OLD = "rel-20261202-1", "rel-20261130-1"


def pin(m):
    return (m["eng"] / "data/RELEASE").read_text().strip()


def refused(m):
    f = m["eng"] / "data/auto_release/refused"
    return f.read_text() if f.exists() else ""


def fails(m):
    return [b for p, b in m["got"] if p == "/check/fail"]


def later(m):
    return job(m, env={"KAIBOT_AUTO_RELEASE_NOW": "2026-12-07T17:00:00-05:00"})


@pytest.mark.parametrize("why", ["session", "disk"])
def test_a_pin_that_failed_for_an_outside_reason_is_tried_again(mac, why):  # noqa: F811
    tmp = mac["eng"] / "data/RELEASE.tmp"
    if why == "disk":
        tmp.mkdir()  # the pin cannot be written
    r = job(mac, env={"KAIBOT_FAKE_ET": "1 1100"} if why == "session" else {})
    assert r.returncode == 0, r.stdout + r.stderr
    assert refused(mac) == "" and pin(mac) == OLD and not (mac["fake"] / "calls").exists()
    assert ("it is 09:30-16:00 in New York" if why == "session" else "could not be written") in history(mac)
    if why == "disk":
        tmp.rmdir()
    assert later(mac).returncode == 0 and pin(mac) == NEW  # not the older rel-20261201-1


def test_a_refused_tag_is_said_to_be_refused_for_good(mac):  # noqa: F811
    """The tag's own fault: refused for good, and the alarm says so."""
    (mac["fake"] / "bin/bash").write_text("#!/bin/bash\n[ \"$*\" = \"scripts/release.sh " + NEW + "\" ] && { echo "
                                          "\"Refused: x. Nothing was changed.\"; exit 1; }\nexec /bin/bash \"$@\"\n")
    (mac["fake"] / "bin/bash").chmod(0o755)
    assert job(mac).returncode == 1 and pin(mac) == OLD
    assert f"{NEW} was not pinned (release.sh {NEW} refused: Refused: x." in fails(mac)[0]
    assert "refused for good" in fails(mac)[0] and "cause=code" in refused(mac)


def test_a_file_changed_by_hand_is_an_outside_cause(mac):  # noqa: F811
    why = "the start failed: Local changes in /x: not switching to release rel-1. Commit or stash them first."
    assert ar.failure_cause(why, "", NEW, "c" * 40) == "outside"
