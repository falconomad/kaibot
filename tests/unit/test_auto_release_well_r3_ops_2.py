"""R3-OPS-2 (audit loop, 25 Dec 2026): auto-release's own Healthchecks.io check never got a success.
Healthchecks.io tells the phone when a check changes its state, so after the first /fail every later one was silent.

Now it gets a success after a healthy promotion and about once a day when nothing is wrong. A /fail stays for 20 hours
and the success after it names the release that was refused. The engine's check never gets a success from this job."""

from __future__ import annotations

import http.server
import threading

import pytest
from test_auto_release import github, job, mac, pings  # noqa: F401

NOON = "2026-12-05T12:00:00-05:00"  # a Saturday, as the fixture's


@pytest.fixture
def own(mac):  # noqa: F811
    """The release check of its own, answered as Healthchecks.io does ("OK")."""
    got = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, self.rfile.read(int(self.headers["Content-Length"])).decode()))
            self.send_response(H.code)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, *a):
            pass

    H.code = 200
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    mac["env"]["HEALTHCHECKS_RELEASE_URL"] = f"http://127.0.0.1:{srv.server_port}/rel"
    yield got, H
    srv.shutdown()


def go(m, when=NOON, **env):
    r = job(m, env={"KAIBOT_AUTO_RELEASE_NOW": when, "KAIBOT_AUTO_RELEASE_MIN_AGE_S": "0", **env})
    return r.returncode, r.stdout + r.stderr


def refuse(m, tag="rel-20261202-1"):
    """`tag` does not start healthy: refused and rolled back."""
    (m["fake"] / "bad").write_text(tag + "\n")
    assert go(m)[0] == 1


def paths(got):
    return [p for p, _ in got]


def test_a_healthy_promotion_and_a_steady_day_are_successes(mac, own):  # noqa: F811
    got, _ = own
    assert go(mac)[0] == 0
    assert paths(got) == ["/rel"] and "now on rel-20261202-1" in got[0][1]
    go(mac, "2026-12-05T13:00:00-05:00")
    assert len(got) == 1  # not one per run
    go(mac, "2026-12-06T08:30:00-05:00")
    assert paths(got) == ["/rel"] * 2 and "runs steadily on rel-20261202-1" in got[1][1]
    assert mac["got"] == []


def test_a_rolled_back_release_stays_red_then_is_named_and_the_next_one_rings_again(mac, own):  # noqa: F811
    got, _ = own
    refuse(mac)
    assert paths(got) == ["/rel/fail"] and "rolled back to rel-20261130-1: healthy" in got[0][1]
    # half an hour later an older release is installed: that does not hide the refused one
    go(mac, "2026-12-05T12:30:00-05:00")
    assert (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261201-1"
    go(mac, "2026-12-06T07:30:00-05:00")
    assert paths(got) == ["/rel/fail", "/rel/log"]
    go(mac, "2026-12-06T08:30:00-05:00")
    assert paths(got)[2:] == ["/rel"]
    assert "runs steadily on rel-20261201-1; not installed: rel-20261202-1 (refused" in got[2][1]


def test_a_promotion_that_leaves_nothing_refused_is_a_success_at_once(mac, own):  # noqa: F811
    got, _ = own
    state = mac["eng"] / "data/auto_release"
    state.mkdir()
    (state / "refused").write_text("rel-20261201-1 2026-12-05T16:00:00Z cause=code it failed\n")
    (state / "pinged").write_text("fail 2026-12-05T16:00:00Z\n")
    assert go(mac)[0] == 0
    assert paths(got) == ["/rel"] and "not installed" not in got[0][1]


def test_a_success_that_did_not_arrive_is_sent_again_and_one_without_a_mark_is_not_sent(mac, own):  # noqa: F811
    got, server = own
    go(mac)
    server.code = 500
    go(mac, "2026-12-06T12:00:00-05:00")
    server.code = 200
    go(mac, "2026-12-06T12:30:00-05:00")
    assert paths(got) == ["/rel"] * 3
    (mac["eng"] / "data/auto_release/pinged.tmp").mkdir()  # nothing can be written there
    go(mac, "2026-12-07T12:00:00-05:00")
    assert len(got) == 3


@pytest.mark.parametrize(("change", "said"), [
    ("off", "auto-release is switched off"), ("hold", "the engine is on hold"), ("stopped", None), ("stuck", None)])
def test_what_the_owner_chose_is_well_and_a_fault_is_not(mac, own, change, said):  # noqa: F811
    got, _ = own
    eng, evening = mac["eng"], "2026-12-07T11:00:00-05:00"  # outside the window: nothing is installed
    (eng / "data/auto_release").mkdir()
    if change == "off":
        (eng / "data/AUTO_RELEASE_OFF").touch()
    elif change == "hold":
        (eng / "data/HOLD").touch()
    elif change == "stopped":
        (mac["fake"] / "state").write_text("stopped\n")
    else:  # three runs in a row could not pin it: that alarm stands
        (eng / "data/auto_release/not_asked").write_text("rel-20261202-1 3\n")
    go(mac, evening)
    assert paths(got) == (["/rel"] if said else []) and (not said or said in got[0][1])


def test_without_a_check_of_its_own_the_engines_check_never_gets_a_success(mac):  # noqa: F811
    go(mac)
    go(mac, "2026-12-06T12:00:00-05:00")
    assert paths(mac["got"]) and set(paths(mac["got"])) == {"/check/log"}
