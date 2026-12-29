"""Auto-release: CI makes releases only from proven commits; the Mac pins and starts them by itself (docs/ops/
auto_release.md; audit 3 O-2, T-2, T-3, #841).

- the time window (scripts/auto_release.py `window`): New York time and the NYSE calendar, across holidays, early
  closes and both daylight-saving changes (the US's and Europe's, on different dates);
- the choice of tag: newest first, newer than the pinned release and its descendant, annotated, with the release
  workflow's record, accepted by `release.sh --verify` (on main), not refused before;
- the whole job against a real git checkout with the real release.sh and service.sh, a fake `launchctl` that plays
  the engine's start, and a local stand-in for Healthchecks.io: a healthy promotion, a roll-back when the new
  release does not start healthy, the kill switch, the dry run (prints the plan, changes nothing), the locks;
- the release workflow's two jobs, run with a fake `gh`: a red soak, failed seeds, too few seeds, a red check, a
  second release on one day, an older commit are all refused; the tag it makes is accepted by `release.sh --verify`
  and by the Mac's job;
- the installer's plist.
"""

from __future__ import annotations

import base64
import fcntl
import gzip
import http.server
import importlib.util
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import threading
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
# #1252: tags are made as the release workflow makes them (the tagger is the committer here: GitHub Actions' bot)
G = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "github-actions[bot]",
     "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com"}


def load_ar():
    spec = importlib.util.spec_from_file_location("kaibot_auto_release", SCRIPTS / "auto_release.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kaibot_auto_release"] = mod
    spec.loader.exec_module(mod)
    return mod


ar = load_ar()


def sh(args, cwd, env=None, check=False, timeout=120):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(env or {})
    r = subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=timeout)
    if check:
        assert r.returncode == 0, r.stdout + r.stderr
    return r


def git(r, *args):
    return sh(["git", *args], r, G, check=True).stdout.strip()


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


# ---------------------------------------------------------------- the time window
@pytest.mark.parametrize("when, ok", [
    ("2026-12-07T16:29:00-05:00", False),  # Monday, a trading day: before 16:30
    ("2026-12-07T16:30:00-05:00", True),
    ("2026-12-07T20:59:00-05:00", True),
    ("2026-12-07T21:00:00-05:00", False),
    ("2026-12-07T12:00:00-05:00", False),  # in the session
    ("2026-12-07T08:00:00-05:00", False),  # a weekday morning is outside the evening window
    ("2026-12-07T15:52:00-05:00", False),  # the send window
    ("2026-12-05T12:00:00-05:00", True),  # Saturday
    ("2026-12-06T23:59:00-05:00", True),  # Sunday night
    ("2026-12-07T00:30:00-05:00", False),  # Monday 00:30: a weekday, not the weekend any more
    ("2026-11-26T12:00:00-05:00", False),  # Thanksgiving (a holiday): a weekday's rule, no daytime promotion
    ("2026-11-26T17:00:00-05:00", True),
    ("2026-11-27T12:52:00-05:00", False),  # the day after Thanksgiving closes 13:00: its send window is 12:50-12:57
    ("2026-11-27T13:30:00-05:00", False),  # closed already, but 09:00-16:15 on a trading day stays quiet
    ("2026-11-27T16:45:00-05:00", True),
    ("2026-12-24T12:55:00-05:00", False),  # Christmas Eve, early close
    ("2026-12-25T18:00:00-05:00", True),  # Christmas (a Friday holiday), evening
    ("2027-03-26T11:00:00-04:00", False),  # Good Friday: no session, still a weekday
])
def test_the_window_in_new_york_time(when, ok):
    assert ar.window(at(when))[0] is ok, ar.window(at(when))


def test_the_window_reasons_name_the_calendar():
    assert ar.window(at("2026-11-27T12:52:00-05:00"))[1] == "the engine's send window (an early-close trading day)"
    assert "a weekday holiday" in ar.window(at("2026-11-26T17:00:00-05:00"))[1]
    assert ar.window(at("2026-12-05T03:00:00-05:00")) == (True, "a weekend")


@pytest.mark.parametrize("when, ok", [
    # the US spring change (14 Mar 2027): the same UTC minute is 15:31 EST on Friday and 16:31 EDT on Monday
    ("2027-03-12T20:31:00+00:00", False),
    ("2027-03-15T20:31:00+00:00", True),
    ("2027-03-15T20:20:00+00:00", False),  # 16:20 EDT
    # the weeks the two clocks differ by 5 hours: Berlin 21:31 is 16:31 in New York in March (US already on EDT) ...
    ("2027-03-22T21:31:00+01:00", True),
    ("2027-03-29T21:31:00+02:00", False),  # ... and 15:31 a week later, once Berlin is on CEST too
    # the autumn change: Europe on 25 Oct 2026, the US on 1 Nov 2026
    ("2026-10-26T21:31:00+01:00", True),  # 16:31 EDT
    ("2026-11-02T21:31:00+01:00", False),  # 15:31 EST
    ("2026-11-01T01:30:00-04:00", True),  # Sunday, the hour that repeats: a weekend
])
def test_the_window_across_daylight_saving(when, ok):
    assert ar.window(at(when))[0] is ok, (when, ar.window(at(when)))


def test_the_whole_promotion_must_fit_in_the_window():
    assert ar.fits(at("2026-12-07T17:00:00-05:00"), 30)
    assert not ar.fits(at("2026-12-07T20:40:00-05:00"), 30)  # 21:00 comes first
    assert not ar.fits(at("2026-12-06T23:50:00-05:00"), 30)  # Monday comes first
    assert ar.fits(at("2026-12-05T12:00:00-05:00"), 30)
    assert ar.next_opening(at("2026-12-07T10:00:00-05:00"), 30) == at("2026-12-07T16:30:00-05:00")
    assert ar.next_opening(at("2026-12-04T20:45:00-05:00"), 30) == at("2026-12-05T00:00:00-05:00")


def test_the_ci_record():
    sha = "a" * 40
    good = f"kaibot release rel-20261201-1\n\ncommit: {sha}\nsoak-run: 123 (url)\nsoak-seeds: 1302 (0 failed)\n"
    assert ar.ci_record(good, sha) is None
    assert "by hand" in ar.ci_record("Last code that traded", sha)
    assert "names commit" in ar.ci_record(good, "b" * 40)
    assert "seed count" in ar.ci_record(good.replace("(0 failed)", "(2 failed)"), sha)
    assert "seed count" in ar.ci_record(good.replace("1302", "0"), sha)


# ---------------------------------------------------------------- the job on a real checkout
FAKE_LAUNCHCTL = r"""#!/bin/bash
# a stand-in for launchd's com.kaibot.engine: "kickstart" plays run_engine.sh's start of the pinned release
F="$FAKE_DIR"
case "$1" in
  print) [ "$(cat "$F/state")" = running ] && echo "state = running" || echo "state = not running"; exit 0 ;;
  kill) echo stopped > "$F/state"; echo "$(date +%T) service stop requested" >> "$KAIBOT_LOG_DIR/engine.log" ;;
  kickstart)
    tag="$(head -n1 data/RELEASE)"; c="$(git rev-parse "refs/tags/$tag^{commit}")"; s="$(git rev-parse --short "$c")"
    echo "kickstart $tag" >> "$F/calls"
    git -c advice.detachedHead=false checkout -q --detach "$c"
    if grep -qx "$tag" "$F/bad" 2>/dev/null; then
      L="$KAIBOT_LOG_DIR/engine.log"
      { echo "Release: $tag@$s"; echo "Traceback: ImportError"
        echo "2026-12-05 12:00:00 service engine exited with code 1: launchd starts it again"; } >> "$L"
      echo stopped > "$F/state"
    else
      mkdir -p data/live; echo "$c" > data/live/running_commit
      echo "$tag@$s 2026-12-05T17:00:00Z" > data/live/running_release
      # the lines a real start writes (the owner's engine.log of 4 Dec 2026, QA-Ops 5 Dec): a normal start before
      # 6 Dec said "engine lease taken", never "engine lease confirmed" (only a degraded start's confirmation did)
      { echo "2026-12-05 12:00:01 service starting the engine (mode python)"
        echo "Switched to release $tag ($s)."; echo "Release: $tag@$s"
        echo "2026-12-05 12:00:30,176 INFO engine lease taken (host Appus-Mac-mini.local, 90 s," \
             "renewed with every heartbeat)"
        echo "2026-12-05 12:00:55,434 INFO engine up (code $tag@$s). Ctrl-C to stop; broker-held stops stay in place."
      } >> "$KAIBOT_LOG_DIR/engine.log"
      echo running > "$F/state"
    fi ;;
esac
exit 0
"""


# #1252: what GitHub's REST API answers about the runs a release tag names (served by the `github` fixture)
RUNS: dict = {}
_RUN_IDS = iter(range(1000, 10**6))


def ci_message(name: str, sha: str, run: int | None = None, seeds: int = 1302) -> str:
    """The release workflow's tag message, and GitHub's record of its two runs: a green release.yml run on main
    that made a tag on the tag's date, and a green nightly soak of `sha` before it."""
    soak, made = run or next(_RUN_IDS), next(_RUN_IDS)
    day = f"{name[4:8]}-{name[8:10]}-{name[10:12]}"
    RUNS[f"actions/runs/{made}"] = {"path": ".github/workflows/release.yml", "head_branch": "main",
                                    "event": "schedule", "status": "completed", "conclusion": "success",
                                    "created_at": f"{day}T13:47:00Z", "head_sha": "f" * 40}
    RUNS[f"actions/runs/{made}/jobs"] = {"jobs": [{"name": "tag", "id": made, "status": "completed",
                                                   "conclusion": "success"}]}
    # audit 6 O6-6 (#1554): a run from before the `release-tag` note, and the one rel-<day>-* tag of its day
    RUNS[f"contents/.github/workflows/release.yml?ref={'f' * 40}"] = {
        "content": base64.b64encode(b"name: release\n").decode()}
    RUNS[f"git/matching-refs/tags/rel-{name[4:12]}-"] = [{"ref": f"refs/tags/{name}"}]
    RUNS[f"actions/runs/{soak}"] = {"path": ".github/workflows/dst.yml", "head_branch": "main", "event": "schedule",
                                    "status": "completed", "conclusion": "success", "head_sha": sha,
                                    "created_at": f"{day}T02:41:00Z"}
    return (f"kaibot release {name}\n\ncommit: {sha}\nsoak-run: {soak} (https://x/runs/{soak})\n"
            f"soak-seeds: {seeds} (0 failed)\nchecks: every required check passed\n"
            f"made-by: release workflow run {made}\n")


class GitHubApi(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/repos/falconomad/kaibot":  # the repository itself: its number and its name
            body = {"id": ar.GITHUB_REPO_ID, "full_name": "falconomad/kaibot"}
        else:
            body = RUNS.get(self.path.split("/repos/falconomad/kaibot/", 1)[-1])
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body if body is not None else {"message": "Not Found"}).encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def github():
    srv = http.server.HTTPServer(("127.0.0.1", 0), GitHubApi)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


class Pings(http.server.BaseHTTPRequestHandler):
    got: list = []

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        Pings.got.append((self.path, body))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture
def pings():
    Pings.got = []
    srv = http.server.HTTPServer(("127.0.0.1", 0), Pings)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/check", Pings.got
    srv.shutdown()


@pytest.fixture
def mac(tmp_path, pings, github):
    """origin (bare, as GitHub), the engine's checkout cloned from it and pinned to rel-20261130-1 (a hand-made tag,
    as today), CI-made tags on origin, a fake launchctl and an engine that started on the pin 10 minutes ago."""
    origin, work, eng = tmp_path / "origin.git", tmp_path / "work", tmp_path / "kaibot"
    sh(["git", "init", "-q", "--bare", "-b", "main", str(origin)], tmp_path, check=True)
    (work / "scripts").mkdir(parents=True)
    for n in ("release.sh", "service.sh", "auto_release.py", "healthcheck.py"):
        shutil.copy(SCRIPTS / n, work / "scripts" / n)
    (work / "src/kaibot/ingest").mkdir(parents=True)  # the job's three installed files (self-update)
    shutil.copy(ROOT / "src/kaibot/ingest/nyse_sessions.py", work / "src/kaibot/ingest/nyse_sessions.py")
    (work / ".gitignore").write_text("data/\n")
    git(work.parent, "init", "-q", "-b", "main", str(work))
    shas = {}

    def commit(name):
        (work / "f.txt").write_text(name + "\n")
        git(work, "add", "-A")
        git(work, "commit", "-qm", name)
        shas[name] = git(work, "rev-parse", "HEAD")
        return shas[name]

    commit("c0")
    git(work, "tag", "-a", "rel-20261129-1", "-m", ci_message("rel-20261129-1", shas["c0"]))  # older than the pin
    commit("c1")
    # the pin. In production rel-20261130-1 was made by hand ("Last code that traded (27 Nov), before #817") and
    # release.sh accepts it by its name AND commit (HAND_RELEASES, #841); here it is on another commit, so it carries
    # a record, or the roll-back to it would be refused like any hand tag
    git(work, "tag", "-a", "rel-20261130-1", "-m", ci_message("rel-20261130-1", shas["c1"]))
    commit("c2")
    git(work, "tag", "-a", "rel-20261201-1", "-m", ci_message("rel-20261201-1", shas["c2"]))  # good
    commit("c3")
    git(work, "tag", "-a", "rel-20261202-1", "-m", ci_message("rel-20261202-1", shas["c3"], run=777))  # newest good
    commit("c4")
    git(work, "tag", "-a", "rel-20261203-1", "-m", "made by hand, no record")  # unverified
    commit("c5")
    git(work, "tag", "rel-20261204-1")  # lightweight, with nothing to say
    git(work, "push", "-q", str(origin), "main")
    git(work, "checkout", "-q", "-b", "side", shas["c3"])
    side = commit("side")
    git(work, "tag", "-a", "rel-20261205-1", "-m", ci_message("rel-20261205-1", side))  # off main
    git(work, "push", "-q", str(origin), "--tags")
    sh(["git", "clone", "-q", str(origin), str(eng)], tmp_path, G, check=True)
    git(eng, "fetch", "-q", "--tags")
    git(eng, "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", "rel-20261130-1")
    (eng / "data/live").mkdir(parents=True)
    (eng / "data/RELEASE").write_text("rel-20261130-1\n")
    (eng / "data/live/running_commit").write_text(shas["c1"] + "\n")
    (eng / "data/live/running_release").write_text(f"rel-20261130-1@{shas['c1'][:7]} 2026-12-05T16:50:00Z\n")
    old = datetime.now().timestamp() - 600
    os.utime(eng / "data/live/running_release", (old, old))
    fake = tmp_path / "fake"
    (fake / "bin").mkdir(parents=True)
    (fake / "state").write_text("running\n")
    (fake / "bin/launchctl").write_text(FAKE_LAUNCHCTL)
    (fake / "bin/launchctl").chmod(0o755)
    logs = tmp_path / "logs"
    logs.mkdir()
    # the running engine's start (its lease confirmed): the job promotes only while that is the last lease line
    (logs / "engine.log").write_text("earlier lines\n2026-12-05 11:50:30,176 INFO engine lease confirmed and journal "
                                     "verified at start (host Appus-Mac-mini.local)\n")
    env_file = tmp_path / "secret.env"
    env_file.write_text("ALPACA_SECRET=do-not-print-me\nKAIBOT_FOLLOW_MAIN=0\n")
    url, got = pings
    env = {**G, "PATH": f"{fake / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(fake), "HOME": str(tmp_path / "home"),
           "KAIBOT_LOG_DIR": str(logs), "KAIBOT_ENV_FILE": str(env_file), "HEALTHCHECKS_PING_URL": url,
           "KAIBOT_RUNNER_CHECKOUT": str(tmp_path / "kaibot-runner"), "KAIBOT_FAKE_ET": "6 1200",
           "KAIBOT_AUTO_RELEASE_NOW": "2026-12-05T12:00:00-05:00",  # a Saturday
           "KAIBOT_AUTO_RELEASE_HEALTH_MIN": "0.05", "KAIBOT_AUTO_RELEASE_SETTLE_S": "0.3",
           "KAIBOT_AUTO_RELEASE_POLL_S": "0.1",
           "KAIBOT_SCHEMA_LEVEL": "64",  # #1145: production's schema level, without a network read
           "GITHUB_API_URL": github}  # #1252: GitHub's record of the release and soak runs, a local stand-in
    return {"eng": eng, "origin": origin, "work": work, "env": env, "fake": fake, "logs": logs, "shas": shas,
            "got": got, "tmp": tmp_path}


def job(m, *args, env=None):
    return sh([sys.executable, str(SCRIPTS / "auto_release.py"), "--repo", str(m["eng"]), *args], m["eng"],
              {**m["env"], **(env or {})}, timeout=180)


def history(m):
    p = m["eng"] / "data/release_history.log"
    return p.read_text() if p.exists() else ""


def test_the_choice_ignores_unverified_lightweight_older_and_off_main_tags(mac):
    found = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1")}
    assert list(found) == ["rel-20261205-1", "rel-20261204-1", "rel-20261203-1", "rel-20261202-1", "rel-20261201-1"]
    assert "rel-20261129-1" not in found  # older than the pin
    assert "not on main" in found["rel-20261205-1"].why and not found["rel-20261205-1"].ok
    assert "lightweight" in found["rel-20261204-1"].why
    assert "no release-workflow record" in found["rel-20261203-1"].why
    assert found["rel-20261202-1"].ok and found["rel-20261201-1"].ok
    assert "soak run 777, 1302 seeds, 0 failed" in found["rel-20261202-1"].why
    (mac["eng"] / "data/auto_release").mkdir(parents=True)
    (mac["eng"] / "data/auto_release/refused").write_text("rel-20261202-1 2026-12-05T17:00:00Z no healthy start\n")
    found = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1")}
    assert "did not start healthy here before" in found["rel-20261202-1"].why
    assert found["rel-20261201-1"].ok


def test_the_choice_needs_a_descendant_of_the_pin(mac):
    """A CI tag on main that is not a descendant of the pinned commit (a pin on a newer commit) is skipped."""
    found = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261129-1")}
    assert found["rel-20261202-1"].ok
    eng = mac["eng"]
    git(eng, "tag", "-a", "rel-20261206-1", "-m", ci_message("rel-20261206-1", mac["shas"]["c0"]), mac["shas"]["c0"])
    found = {v.tag: v for v in ar.candidates(eng, "rel-20261202-1")}
    assert "not a descendant of the pinned rel-20261202-1" in found["rel-20261206-1"].why


def test_dry_run_prints_the_plan_and_changes_nothing(mac):
    eng = mac["eng"]
    before = (git(eng, "rev-parse", "HEAD"), git(eng, "show-ref"), sorted(p.name for p in (eng / "data").rglob("*")))
    r = job(mac, "--dry-run")
    assert r.returncode == 0, r.stdout + r.stderr
    o = r.stdout
    assert "dry run: nothing is fetched, pinned, restarted or written" in o
    assert "inside the window (a weekend)" in o and "pinned:   rel-20261130-1" in o
    assert "rel-20261202-1: OK, verified (soak run 777, 1302 seeds, 0 failed)" in o
    assert "rel-20261204-1: skipped: a lightweight tag" in o
    assert "decision: WOULD PIN rel-20261202-1 and restart the engine" in o and "re-pin rel-20261130-1" in o
    assert (git(eng, "rev-parse", "HEAD"), git(eng, "show-ref"),
            sorted(p.name for p in (eng / "data").rglob("*"))) == before
    assert not (mac["fake"] / "calls").exists() and not (mac["logs"] / "auto_release.log").exists()
    assert "do-not-print-me" not in o + r.stderr


def test_dry_run_outside_the_window_names_the_next_one(mac):
    r = job(mac, "--dry-run", env={"KAIBOT_AUTO_RELEASE_NOW": "2026-12-07T11:00:00-05:00"})
    assert "outside the window (09:00-16:15 New York on a trading day)" in r.stdout
    assert "next window: Mon 2026-12-07 16:30 EST" in r.stdout
    assert "decision: WAIT, then pin rel-20261202-1" in r.stdout


def test_a_healthy_promotion(mac):
    eng = mac["eng"]
    r = job(mac)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261202-1"
    assert git(eng, "rev-parse", "HEAD") == mac["shas"]["c3"]
    h = history(mac)
    assert "auto-release: promoting rel-20261202-1" in h and "auto-release: pinned rel-20261202-1" in h
    assert "auto-release: restart for rel-20261202-1: done" in h and "auto-release: rel-20261202-1 is healthy" in h
    assert " rel-20261202-1 " in h  # release.sh's own promotion line
    log = (mac["logs"] / "auto_release.log").read_text()
    assert "rel-20261202-1 is healthy" in log
    assert (mac["fake"] / "calls").read_text().split("\n")[0] == "kickstart rel-20261202-1"
    assert [p for p, _ in mac["got"]] == ["/check/log"]  # no alarm, one log ping
    # nothing newer is verified now: the next tick does nothing (and the engine's start is too fresh anyway)
    r = job(mac, env={"KAIBOT_AUTO_RELEASE_MIN_AGE_S": "0"})
    assert r.returncode == 0 and (mac["fake"] / "calls").read_text().count("kickstart") == 1
    note = (eng / "data/auto_release/note").read_text()
    assert "nothing to do: no newer verified release than rel-20261202-1" in note


def test_a_failed_start_is_rolled_back_and_alarmed(mac):
    eng = mac["eng"]
    (mac["fake"] / "bad").write_text("rel-20261202-1\n")
    r = job(mac)
    assert r.returncode == 1, r.stdout + r.stderr
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261130-1"
    assert git(eng, "rev-parse", "HEAD") == mac["shas"]["c1"]
    assert (mac["fake"] / "calls").read_text().split() == ["kickstart", "rel-20261202-1", "kickstart", "rel-20261130-1"]
    h = history(mac)
    assert "rel-20261202-1 FAILED: the start failed: 2026-12-05 12:00:00 service engine exited with code 1" in h
    assert "auto-release: rollback to rel-20261130-1: healthy" in h
    assert (eng / "data/auto_release/refused").read_text().startswith("rel-20261202-1 ")
    fails = [b for p, b in mac["got"] if p == "/check/fail"]
    assert len(fails) == 1 and "rel-20261202-1 did not start healthy" in fails[0] and "rolled back" in fails[0]
    # the next tick skips the refused release and promotes the next verified one
    old = datetime.now().timestamp() - 600
    os.utime(eng / "data/live/running_release", (old, old))
    r = job(mac)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261201-1"


@pytest.mark.parametrize("how", ["down", "slow"])
def test_a_github_failure_between_the_plan_and_the_pin_waits_for_the_next_run(mac, monkeypatch, how):
    """The plan read GitHub; release.sh, seconds later, cannot (or takes too long): the release is not refused."""
    eng = mac["eng"]
    for k, v in mac["env"].items():
        monkeypatch.setenv(k, v)
    j = ar.Job(eng, False, mac["env"]["KAIBOT_ENV_FILE"], mac["logs"],
               datetime.fromisoformat(mac["env"]["KAIBOT_AUTO_RELEASE_NOW"]))
    kind, choice, pin = j.plan()
    assert (kind, choice.tag) == ("pin", "rel-20261202-1")
    with monkeypatch.context() as m:
        if how == "down":
            m.setenv("GITHUB_API_URL", "http://127.0.0.1:9")
        else:
            m.setattr(ar, "PIN_TIMEOUT_S", 0.05)
        assert j.promote(choice, pin) == 0
    assert (eng / "data/RELEASE").read_text().strip() == pin and not (mac["fake"] / "calls").exists()
    assert not (eng / "data/auto_release/refused").exists() and mac["got"] == []
    last = history(mac).splitlines()[-1]
    assert "the next run tries again" in last and ("could not" if how == "down" else "timed out") in last
    r = job(mac)  # GitHub answers again
    assert r.returncode == 0 and (eng / "data/RELEASE").read_text().strip() == "rel-20261202-1", r.stdout + r.stderr


def test_a_release_that_cannot_be_asked_about_alarms_once_and_never_refuses_it(mac, monkeypatch):
    eng = mac["eng"]
    for k, v in mac["env"].items():
        monkeypatch.setenv(k, v)
    j = ar.Job(eng, False, mac["env"]["KAIBOT_ENV_FILE"], mac["logs"],
               datetime.fromisoformat(mac["env"]["KAIBOT_AUTO_RELEASE_NOW"]))
    _, choice, pin = j.plan()
    said = []
    monkeypatch.setattr(ar.Job, "alarm", lambda self, text: said.append(text))
    with monkeypatch.context() as m:
        m.setenv("GITHUB_API_URL", "http://127.0.0.1:9")
        assert [j.promote(choice, pin) for _ in range(4)] == [0] * 4
    assert len(said) == 1 and "3 runs in a row" in said[0]
    assert not (eng / "data/auto_release/refused").exists()
    r = job(mac)
    assert r.returncode == 0 and not (eng / "data/auto_release/not_asked").exists(), r.stdout + r.stderr


def test_a_damaged_count_is_never_in_the_way(mac, monkeypatch):
    eng, said = mac["eng"], []
    for k, v in mac["env"].items():
        monkeypatch.setenv(k, v)
    j = ar.Job(eng, False, mac["env"]["KAIBOT_ENV_FILE"], mac["logs"],
               datetime.fromisoformat(mac["env"]["KAIBOT_AUTO_RELEASE_NOW"]))
    _, choice, pin = j.plan()
    monkeypatch.setattr(ar.Job, "alarm", lambda self, text: said.append(text))
    f = eng / "data/auto_release/not_asked"
    f.parent.mkdir(parents=True, exist_ok=True)

    def cannot(self, tag, commit):
        raise ar.CannotAsk("GitHub could not be read")

    monkeypatch.setattr(ar.Job, "switch_to", cannot)
    f.write_bytes(b"\xff")
    assert j.promote(choice, pin) == 0 and said == [] and f.read_text() == f"{choice.tag} 1\n"
    f.unlink()
    f.mkdir()  # it can be neither read nor written: told at once
    assert j.promote(choice, pin) == 0 and len(said) == 1
    went = []
    monkeypatch.setattr(ar.Job, "switch_to", lambda self, tag, commit: went.append(tag) or (tag == pin, "why", True))
    assert j.promote(choice, pin) == 1 and went == [choice.tag, pin]  # an unhealthy start still rolls back
    refused = f.with_name("refused")
    refused.unlink()
    refused.mkdir()  # the refusal cannot be written: rolled back all the same, and the alarm says so
    assert j.promote(choice, pin) == 1 and went[2:] == [choice.tag, pin] and "could NOT be saved" in said[-1]


def test_a_full_disk_stops_an_install_before_it_starts_but_never_a_roll_back(mac, monkeypatch):
    eng, said, ran, full = mac["eng"], [], [], []
    for k, v in mac["env"].items():
        monkeypatch.setenv(k, v)
    j = ar.Job(eng, False, mac["env"]["KAIBOT_ENV_FILE"], mac["logs"],
               datetime.fromisoformat(mac["env"]["KAIBOT_AUTO_RELEASE_NOW"]))
    _, choice, pin = j.plan()

    def no_space(path, mode="r", *a, **k):
        if full and ("a" in mode or "w" in mode):
            raise OSError(28, "No space left on device", str(path))
        return open(path, mode, *a, **k)

    def fake(cmd, *a, **k):  # the real `switch_to`, over a pin and a restart that work
        ran.append(cmd[1:])
        full.append(1)  # the disk fills up during the first pin
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ar, "open", no_space, raising=False)
    monkeypatch.setattr(ar.Job, "alarm", lambda self, text: said.append(text))
    monkeypatch.setattr(ar.Job, "wait_healthy", lambda self, tag, commit, offset: (tag == pin, "why"))
    real = ar.run
    monkeypatch.setattr(ar, "run", lambda cmd, *a, **k: fake(cmd) if cmd[0] == "bash" else real(cmd, *a, **k))
    assert j.promote(choice, pin) == 1
    pins = [c[1] for c in ran if c[0] == "scripts/release.sh"]
    assert pins == [choice.tag, pin] and len(ran) == 4  # each a pin and a restart
    assert len(said) == 1 and "rolled back" in said[0] and "could NOT be saved" in said[0]
    ran.clear()
    assert j.promote(choice, pin) == 1 and ran == []  # full from the start: nothing is touched, and it is told
    assert len(said) == 2 and "nothing was changed" in said[1]


@pytest.mark.parametrize("when", ["at the first pin", "at the first restart"])
def test_a_history_that_cannot_be_written_never_leaves_a_release_unwatched(mac, monkeypatch, when):
    """The real release.sh: it wrote the pin, then stopped at its history line, so a new release looked not pinned and
    an old one was pinned back without a restart."""
    eng, said, restarts = mac["eng"], [], []
    for k, v in mac["env"].items():
        monkeypatch.setenv(k, v)
    j = ar.Job(eng, False, mac["env"]["KAIBOT_ENV_FILE"], mac["logs"],
               datetime.fromisoformat(mac["env"]["KAIBOT_AUTO_RELEASE_NOW"]))
    _, choice, pin = j.plan()
    real, history = ar.run, eng / ar.HISTORY

    def lose():
        if history.is_file():
            history.unlink()
            history.mkdir()  # stands in for a full disk

    def run(cmd, *a, **k):
        if cmd[1] == "scripts/service.sh":
            restarts.append(ar.pinned(eng))
            lose()
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[1:] == ["scripts/release.sh", choice.tag] and when == "at the first pin":
            lose()
        return real(cmd, *a, **k)

    monkeypatch.setattr(ar, "run", run)
    monkeypatch.setattr(ar.Job, "alarm", lambda self, text: said.append(text))
    monkeypatch.setattr(ar.Job, "wait_healthy", lambda self, tag, commit, offset: (tag == pin, "why"))
    assert j.promote(choice, pin) == 1
    assert restarts == [choice.tag, pin] and ar.pinned(eng) == pin
    assert len(said) == 1 and said[0].endswith(f"rolled back to {pin}: healthy")


def test_a_pin_that_cannot_be_written_keeps_the_old_one(mac, monkeypatch):
    eng = mac["eng"]
    for k, v in mac["env"].items():
        monkeypatch.setenv(k, v)
    j = ar.Job(eng, False, mac["env"]["KAIBOT_ENV_FILE"], mac["logs"],
               datetime.fromisoformat(mac["env"]["KAIBOT_AUTO_RELEASE_NOW"]))
    _, choice, pin = j.plan()
    (eng / "data/RELEASE.tmp").mkdir()  # stands in for a full disk
    p = ar.run(["bash", "scripts/release.sh", choice.tag], eng, 60)
    assert p.returncode == 1 and f"Still pinned: {pin}" in p.stdout and ar.pinned(eng) == pin, p.stdout + p.stderr


def test_a_timeout_after_some_output_is_still_text(tmp_path):
    p = ar.run(["sh", "-c", "echo said; sleep 5"], tmp_path, 0.5)
    assert p.returncode == 124 and p.stdout == "said\n"


def test_a_healthy_promotion_updates_the_installed_job(mac):
    """QA-Ops (5 Dec 2026): the job replaces its own installed copy from the release it just saw start healthy, so
    the owner never re-runs install_auto_release.sh for a new job."""
    eng = mac["eng"]
    home = mac["tmp"] / "installed"
    home.mkdir()
    for n in ("auto_release.py", "healthcheck.py", "nyse_sessions.py"):
        (home / n).write_text("# an older copy\n")
    (home / "SOURCE").write_text("rel-20261130-1 x 2026-12-04T22:00:00Z\n")
    r = job(mac, env={"KAIBOT_AUTO_RELEASE_HOME": str(home)})
    assert r.returncode == 0, r.stdout + r.stderr
    h = history(mac)
    assert "auto-release: the job updated itself from rel-20261130-1 to rel-20261202-1" in h
    for rel, n in ar.INSTALLED:
        assert (home / n).read_text() == git(eng, "show", f"{mac['shas']['c3']}:{rel}") + "\n"
    assert (home / "SOURCE").read_text().startswith(f"rel-20261202-1 {mac['shas']['c3']} ")


def test_a_failed_promotion_leaves_the_installed_job_alone(mac):
    home = mac["tmp"] / "installed"
    home.mkdir()
    for n in ("auto_release.py", "healthcheck.py", "nyse_sessions.py"):
        (home / n).write_text("# an older copy\n")
    (home / "SOURCE").write_text("rel-20261130-1 x 2026-12-04T22:00:00Z\n")
    (mac["fake"] / "bad").write_text("rel-20261202-1\n")
    r = job(mac, env={"KAIBOT_AUTO_RELEASE_HOME": str(home)})
    assert r.returncode == 1
    assert "updated itself" not in history(mac)  # the roll-back target is the copy's own release
    assert (home / "auto_release.py").read_text() == "# an older copy\n"


def test_no_health_within_the_limit_is_a_failure_too(mac):
    """The start says nothing (hangs): after KAIBOT_AUTO_RELEASE_HEALTH_MIN minutes it is rolled back."""
    fake = mac["fake"] / "bin/launchctl"
    fake.write_text(FAKE_LAUNCHCTL.replace('if grep -qx "$tag" "$F/bad"', 'if [ "$tag" = rel-20261202-1 ] && true; '
                                           'then echo running > "$F/state"; elif false'))
    r = job(mac)
    assert r.returncode == 1
    assert "no healthy start within 0.05 min (missing: Release line, engine up, lease taken)" in history(mac)
    assert (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261130-1"


@pytest.mark.parametrize("how", ["file", "env", "env file", "a typo"])
def test_the_kill_switch(mac, how):
    eng, extra = mac["eng"], {}
    if how == "file":
        (eng / "data/AUTO_RELEASE_OFF").write_text("")
    elif how == "env":
        extra = {"KAIBOT_AUTO_RELEASE": "0"}
    elif how == "env file":
        Path(mac["env"]["KAIBOT_ENV_FILE"]).write_text("KAIBOT_AUTO_RELEASE=off  # holiday\n")
    else:
        extra = {"KAIBOT_AUTO_RELEASE": "of"}
    r = job(mac, env=extra)
    assert r.returncode == 0
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261130-1" and not (mac["fake"] / "calls").exists()
    assert "off: " in (eng / "data/auto_release/note").read_text() and history(mac) == ""
    assert "decision: OFF" in job(mac, "--dry-run", env=extra).stdout


@pytest.mark.parametrize("busy", ["fetch", "hold", "stopped", "fresh start", "weekday", "two runs"])
def test_it_waits_while_something_else_is_going_on(mac, busy):
    eng, extra, held = mac["eng"], {}, None
    if busy == "fetch":
        held = os.open(eng / "data/fetch_daily.lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(held, fcntl.LOCK_EX)
    elif busy == "two runs":
        (eng / "data/auto_release").mkdir()
        held = os.open(eng / "data/auto_release/lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(held, fcntl.LOCK_EX)
    elif busy == "hold":
        (eng / "data/HOLD").write_text("x")
    elif busy == "stopped":
        (mac["fake"] / "state").write_text("stopped\n")
    elif busy == "fresh start":
        os.utime(eng / "data/live/running_release")
    else:
        extra = {"KAIBOT_AUTO_RELEASE_NOW": "2026-12-07T15:00:00-05:00"}
    try:
        r = job(mac, env=extra)
    finally:
        if held is not None:
            os.close(held)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261130-1" and not (mac["fake"] / "calls").exists()
    note = (eng / "data/auto_release/note").read_text()
    assert {"fetch": "a daily bar fetch is running", "hold": "on hold", "stopped": "is not running",
            "fresh start": "waiting until its start has settled", "weekday": "waiting for the window",
            "two runs": "another auto-release run is active"}[busy] in note


def test_the_runner_checkout_and_the_engine_checkout_stay_apart(mac):
    for runner in (mac["eng"], mac["eng"] / "sub", mac["tmp"]):
        r = job(mac, env={"KAIBOT_RUNNER_CHECKOUT": str(runner)})
        assert r.returncode == 2 and not (mac["fake"] / "calls").exists()
    plist = mac["tmp"] / "engine.plist"
    plist.write_bytes(plistlib.dumps({"WorkingDirectory": str(mac["tmp"] / "elsewhere")}))
    r = job(mac, "--dry-run", env={"KAIBOT_ENGINE_PLIST": str(plist)})
    assert "is not the engine's checkout" in r.stdout and r.returncode == 2
    plist.write_bytes(plistlib.dumps({"WorkingDirectory": str(mac["eng"])}))
    assert job(mac, "--dry-run", env={"KAIBOT_ENGINE_PLIST": str(plist)}).returncode == 0


def test_the_runner_never_links_the_jobs_state():
    text = (SCRIPTS / "install_runner.sh").read_text()
    private = next(ln for ln in text.splitlines() if ln.startswith("PRIVATE="))
    assert " auto_release " in private.replace('"', " ") and "AUTO_RELEASE_OFF" in private


# ---------------------------------------------------------------- the installer
def test_the_installers_plist(tmp_path):
    out = tmp_path / "agents"
    r = sh(["bash", str(SCRIPTS / "install_auto_release.sh"), "--write-plist", str(out)], ROOT,
           {"HOME": str(tmp_path), "PATH": os.environ["PATH"]}, check=True)
    p = plistlib.loads((out / "com.kaibot.auto-release.plist").read_bytes())
    assert p["Label"] == "com.kaibot.auto-release" and p["StartInterval"] == 1800 and p["RunAtLoad"] is False
    assert p["ProgramArguments"][1:] == [f"{tmp_path}/Library/Application Support/kaibot/auto-release/auto_release.py",
                                         "--repo", str(ROOT)]
    assert "kaibot-secrets" in p["EnvironmentVariables"]["KAIBOT_ENV_FILE"]
    assert "Wrote" in r.stdout


def test_the_installer_refuses_off_a_mac():
    r = sh(["bash", str(SCRIPTS / "install_auto_release.sh")], ROOT, {"PATH": os.environ["PATH"]})
    if sys.platform != "darwin":
        assert r.returncode == 1 and "macOS only" in r.stderr


# ---------------------------------------------------------------- the release workflow, with a fake gh
FAKE_GH = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
args = sys.argv[2:]  # after "api"
routes = json.load(open(os.environ["FAKE_GH_ROUTES"]))
jq, method, fields, path = None, "GET", {}, None
i = 0
while i < len(args):
    a = args[i]
    if a == "--jq": jq = args[i + 1]; i += 2; continue
    if a == "--method": method = args[i + 1]; i += 2; continue
    if a == "-f": k, v = args[i + 1].split("=", 1); fields[k] = v; i += 2; continue
    if a == "-H": i += 2; continue
    if a in ("--paginate", "--silent"): i += 1; continue
    path = a; i += 1
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(json.dumps({"method": method, "path": path, "fields": fields}) + "\n")
key = f"{method} {path.split('?')[0]}"
if key not in routes:
    sys.stderr.write(f"404 {key}\n"); sys.exit(1)
body = routes[key]
if isinstance(body, dict) and "workflow_runs" in body:  # as GitHub: the event filter, newest first, one page (O8-6)
    q = dict(kv.split("=", 1) for kv in path.partition("?")[2].split("&") if "=" in kv)
    runs = [w for w in body["workflow_runs"] if "event" not in w or q.get("event", w["event"]) == w["event"]]
    runs.sort(key=lambda w: w.get("created_at", ""), reverse=True)
    body = {"workflow_runs": runs[:int(q.get("per_page", 30))]}
if isinstance(body, dict) and "__file__" in body:
    sys.stdout.buffer.write(open(body["__file__"], "rb").read()); sys.exit(0)
text = json.dumps(body)
if jq:
    r = subprocess.run(["jq", "-r", jq], input=text, capture_output=True, text=True)
    sys.stdout.write(r.stdout); sys.exit(r.returncode)
sys.stdout.write(text)
'''
REQ = str(__import__("kaibot.engine.schema", fromlist=["x"]).REQUIRED_MIGRATION)  # #1145
WF = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
R = "falconomad/kaibot"
SHA = "c" * 40
OLD = "b" * 40


def routes(tmp, **over):
    now = datetime.now(UTC)
    day = now.strftime("%Y%m%d")
    soak = {"format": 1, "commit": SHA, "seeds": 1302, "failed": 0, "failed_seeds": [], "drills": {},
            "drills_ok": True, "green": True}
    soak.update(over.pop("soak", {}))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("soak.json", json.dumps(soak))
        z.writestr("soak.md", "x")
    (tmp / "fixture-artifact.zip").write_bytes(buf.getvalue())
    checks = {n: "success" for n in ("python", "python-tests (1/2)", "python-tests (2/2)", "web", "seeds", "image")}
    checks.update(over.pop("checks", {}))
    r = {
        f"GET repos/{R}/actions/workflows/dst.yml/runs": {"workflow_runs": [
            {"id": 50, "head_sha": OLD, "conclusion": "success", "event": "schedule",
             "created_at": (now - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")},
            {"id": 60, "head_sha": SHA, "conclusion": over.pop("conclusion", "success"), "event": "schedule",
             "created_at": (now - timedelta(hours=over.pop("age_h", 2))).strftime("%Y-%m-%dT%H:%M:%SZ")},
            {"id": 70, "head_sha": "d" * 40, "conclusion": "cancelled", "event": "push",
             "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")},
            *({"id": 1000 + k, "head_sha": "d" * 40, "conclusion": "success", "event": "push",
               "created_at": (now - timedelta(minutes=k)).strftime("%Y-%m-%dT%H:%M:%SZ")}
              for k in range(over.pop("pushes", 0))),
            *({"id": n, "head_sha": SHA, "conclusion": c, "event": e, "created_at": (now - timedelta(
                minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")} for n, e, c in over.pop("soaks_newer", []))]},
        f"GET repos/{R}/actions/runs/60/jobs": {"jobs": [{"name": "nightly-soak", "status": "completed",
                                                          "conclusion": "success"}]},
        f"GET repos/{R}/actions/runs/60/artifacts": {"artifacts": [{"id": 9, "name": "dst-soak", "expired": False}]},
        f"GET repos/{R}/actions/artifacts/9/zip": {"__file__": str(tmp / "fixture-artifact.zip")},
        f"GET repos/{R}/compare/{SHA}...main": {"status": over.pop("on_main", "ahead")},
        f"GET repos/{R}/rules/branches/main": [{"type": "pull_request"}, {"type": "required_status_checks",
            "parameters": {"required_status_checks": [{"context": "python"}, {"context": "web"},
                                                      *over.pop("ruleset_extra", [])]}}],
        f"GET repos/{R}/commits/{SHA}/check-runs": {"check_runs": [
            *({"name": n, "status": s, "conclusion": c} for n, s, c in over.pop("runs_before", [])),
            *({"name": n, "status": "completed", "conclusion": c} for n, c in checks.items()),
            *({"name": n, "status": s, "conclusion": c} for n, s, c in over.pop("runs_after", []))]},
        f"GET repos/{R}/actions/workflows/ci.yml/runs": {"workflow_runs": [{"status": "completed",
                                                                            "conclusion": "success"}]},
        f"GET repos/{R}/actions/workflows/supply-chain.yml/runs": {"workflow_runs": [
            {"status": "completed", "conclusion": over.pop("supply", "success")}]},
        f"GET repos/{R}/git/matching-refs/tags/rel-{day}-": over.pop("today", []),
        f"GET repos/{R}/git/matching-refs/tags/rel-": [{"ref": "refs/tags/rel-20261130-1"},
                                                       {"ref": "refs/tags/rel-20261129-1"}],
        f"GET repos/{R}/git/ref/tags/rel-20261130-1": {"object": {"type": "tag", "sha": "t" * 40}},
        f"GET repos/{R}/git/tags/{'t' * 40}": {"object": {"sha": OLD}},
        f"GET repos/{R}/compare/{OLD}...{SHA}": {"status": over.pop("newer", "ahead")},
        f"GET repos/{R}/actions/workflows/fuzz.yml/runs": {"workflow_runs": [
            {"id": 80, "conclusion": "failure", "event": "schedule",
             "created_at": (now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")},
            {"id": 81, "conclusion": over.pop("fuzz", "success"), "event": "schedule",
             "created_at": (now - timedelta(hours=over.pop("fuzz_age_h", 8))).strftime("%Y-%m-%dT%H:%M:%SZ")},
            # T-4 (audit 4): a dispatched run counts like a scheduled one; any other event is not read
            *({"id": 82, "conclusion": c, "event": e, "created_at": (now - timedelta(hours=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ")} for e, c in over.pop("fuzz_newer", []))]},
        f"GET repos/{R}/issues": [
            {"number": 12, "title": "DST nightly soak found a failing seed"},
            {"number": 13, "title": "Nightly fuzzing found an input: x", "pull_request": {"url": "u"}},
            *({"number": n, "title": f"Nightly fuzzing found an input: t{n}"} for n in over.pop("findings", []))],
        f"GET repos/{R}/contents/tests/fuzz/targets.py": {"content": base64.b64encode(over.pop(
            "known_src", "KNOWN: dict[int, str] = {}  # #543 fixed\n").encode()).decode()},
        f"GET repos/{R}/contents/src/kaibot/engine/schema.py": {  # #1145: read at the commit, no checkout
            "__file__": over.pop("schema_file", str(ROOT / "src/kaibot/engine/schema.py"))},
        f"POST repos/{R}/git/tags": {"sha": "e" * 40},
        f"POST repos/{R}/git/refs": {},
    }
    assert not over, over
    return r


def play(tmp, job_name, env, **over):
    if not shutil.which("jq") or not shutil.which("unzip"):
        pytest.skip("needs jq and unzip (the runner has both)")
    bin_ = tmp / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "gh").write_text(FAKE_GH)
    (bin_ / "gh").chmod(0o755)
    (tmp / "routes.json").write_text(json.dumps(routes(tmp, **over)))
    outp, summ, log = tmp / "out.txt", tmp / "summary.md", tmp / "gh.log"
    for p in (outp, summ, log):
        p.write_text("")
    (step,) = WF["jobs"][job_name]["steps"]
    step_env = {k: v for k, v in step["env"].items() if "${{" not in str(v)}
    r = sh(["bash", "-e", "-c", step["run"]], tmp, {
        "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE_GH_ROUTES": str(tmp / "routes.json"), "FAKE_GH_LOG": str(log),
        "GITHUB_OUTPUT": str(outp), "GITHUB_STEP_SUMMARY": str(summ), "REPO": R, "GH_TOKEN": "x",
        **step_env, **env})
    calls = [json.loads(ln) for ln in log.read_text().splitlines()]
    outputs = dict(ln.split("=", 1) for ln in outp.read_text().splitlines())
    return r, outputs, summ.read_text(), calls


def test_the_workflow_shape():
    on = WF.get(True, WF.get("on"))
    assert set(on) == {"schedule", "workflow_dispatch"} and WF["permissions"] == {"contents": "read"}
    cand, tag = WF["jobs"]["candidate"], WF["jobs"]["tag"]
    assert cand["permissions"] == {"contents": "read", "actions": "read", "checks": "read", "issues": "read"}
    assert tag["permissions"] == {"contents": "write"} and tag["needs"] == "candidate"
    assert tag["if"] == "github.ref == 'refs/heads/main' && needs.candidate.outputs.go == 'true'"
    for j in (cand, tag):
        (step,) = j["steps"]
        assert "${{" not in step["run"]  # inputs only through env
    assert WF["concurrency"] == {"group": "release", "cancel-in-progress": False}


def test_a_proven_commit_is_the_candidate(tmp_path):
    r, o, summary, calls = play(tmp_path, "candidate", {})
    assert r.returncode == 0, r.stdout + r.stderr
    assert o == {"go": "true", "sha": SHA, "soak_run": "60", "seeds": "1302", "required": REQ}, (o, r.stdout, summary)
    assert f"Candidate: `{SHA}` (soak run 60, 1302 seeds, 0 failed)." in summary
    assert not [c for c in calls if c["method"] != "GET"]  # the candidate job writes nothing


@pytest.mark.parametrize("pushes", [49, 50, 130])
def test_the_soak_is_found_however_many_pushes_came_after_it(tmp_path, pushes):
    """Audit 8 O8-6: dst.yml also runs on every push to main. 38 pushes in 14.5 hours were seen on 22 Dec; from 50 on
    the gate said "no completed nightly soak on main yet" and made no release."""
    r, o, summary, calls = play(tmp_path, "candidate", {}, pushes=pushes)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (o["go"], o.get("soak_run")) == ("true", "60"), summary


def test_the_newer_of_a_scheduled_and_a_dispatched_soak_decides(tmp_path):
    """O8-6: the two kinds are asked for one by one; a newer red dispatched soak still refuses an older green one."""
    r, o, summary, calls = play(tmp_path, "candidate", {}, pushes=60,
                                soaks_newer=[(61, "workflow_dispatch", "failure")])
    assert o == {"go": "false"} and "the newest nightly soak (run 61 on ccccccc) is failure" in summary, summary


@pytest.mark.parametrize("over, why", [
    ({"conclusion": "failure"}, "the newest nightly soak (run 60 on ccccccc) is failure, not green"),
    ({"conclusion": "cancelled"}, "is cancelled, not green"),
    ({"age_h": 60}, "is 60 hours old"),
    ({"soak": {"failed": 2}}, "the soak of run 60 failed 2 of 1302 seeds"),
    ({"soak": {"seeds": 999}}, "ran 999 seeds, fewer than 1000"),
    ({"soak": {"commit": OLD}}, "names commit"),
    ({"soak": {"drills_ok": False}}, "a drill of the soak of run 60 did not pass"),
    ({"on_main": "diverged"}, "is not on main"),
    ({"checks": {"python-tests (2/2)": "failure"}}, "the required check 'python-tests (2/2)' is 'completed failure'"),
    ({"checks": {"seeds": "cancelled"}}, "the required check 'seeds'"),
    ({"ruleset_extra": [{"context": "replay"}]}, "the required check 'replay' is 'missing'"),
    ({"supply": "failure"}, "supply-chain.yml has not passed"),
    ({"today": [{"ref": "refs/tags/rel-x-1"}]}, "already has a release: at most one a day"),
    # #1154: fuzzing
    ({"fuzz": "failure"}, "the newest scheduled fuzz run (run 81) is failure and no open finding names why"),
    ({"fuzz": "cancelled"}, "is cancelled and no open finding names why"),
    ({"fuzz_age_h": 60}, "the newest scheduled fuzz run (run 81) is 60 hours old"),
    ({"fuzz": "failure", "findings": [980]}, "open finding #980 is not in KNOWN (tests/fuzz/targets.py) at ccccccc"),
    ({"fuzz": "failure", "findings": [980], "known_src": "KNOWN: dict[int, str] = {}  # #980 open\n"},
     "open finding #980 is not in KNOWN"),
    ({"fuzz": "failure", "findings": [980, 981], "known_src": "KNOWN: dict[int, str] = {980: 'x'}\n"},
     "open finding #981 is not in KNOWN"),
    ({"newer": "behind"}, "is not newer than rel-20261130-1"),
])
def test_an_unproven_commit_is_refused(tmp_path, over, why):
    r, o, summary, calls = play(tmp_path, "candidate", {}, **over)
    assert r.returncode == 0, r.stdout + r.stderr
    assert o == {"go": "false"} and "No release: " in summary and why in summary, summary


@pytest.mark.parametrize("known_src", [
    "KNOWN: dict[int, str] = {980: \"orders: a non-finite activity quantity\"}\n",
    "X = 1\nKNOWN: dict[int, str] = {  # the open ones\n    545: 'a',  # #545\n    980: \"b: {x}\",\n}\nY = {7: 1}\n",
])
def test_a_red_fuzz_run_whose_every_open_finding_is_known_does_not_refuse(tmp_path, known_src):
    """#1154: a red night is accepted only when every open finding is a KNOWN defect at the candidate (CI holds each
    KNOWN key to a strict xfail naming its issue, tests/fuzz/test_fuzz_targets.py)."""
    r, o, summary, calls = play(tmp_path, "candidate", {}, fuzz="failure", findings=[980], known_src=known_src)
    assert r.returncode == 0, r.stdout + r.stderr
    assert o["go"] == "true", (o, r.stdout, summary)
    assert "every open finding is a KNOWN defect: 980" in r.stdout
    assert any(c["path"].startswith(f"repos/{R}/contents/tests/fuzz/targets.py?ref={SHA}") for c in calls)


@pytest.mark.parametrize("newer, go, line", [
    ([("workflow_dispatch", "success")], "true", "fuzz: run 82 green"),  # the dispatch after the fix proves it
    ([("workflow_dispatch", "failure")], "false", "the newest scheduled fuzz run (run 82) is failure"),
    ([("pull_request", "success")], "false", "the newest scheduled fuzz run (run 81) is failure"),  # not read
])
def test_a_dispatched_fuzz_run_counts_like_a_scheduled_one(tmp_path, newer, go, line):
    """T-4 (audit 4): scheduled fuzz runs start 8 to 16 hours late; a run dispatched on main after a fix (#1166) is
    the newest run and decides, with the same checks; a red dispatched run refuses like a red scheduled one."""
    r, o, summary, calls = play(tmp_path, "candidate", {}, fuzz="failure", fuzz_newer=newer)
    assert o["go"] == go and line in r.stdout + summary, (r.stdout, summary)


def test_a_green_fuzz_run_reads_no_issue(tmp_path):
    r, o, summary, calls = play(tmp_path, "candidate", {})
    assert o["go"] == "true" and "fuzz: run 81 green" in r.stdout
    fz = [c["path"] for c in calls if "fuzz.yml" in c["path"]]
    assert fz and all("branch=main&status=completed" in p for p in fz)  # every event read, filtered by jq (T-4)
    assert not [c for c in calls if "/issues" in c["path"]]


# release run 47318747215 (4 Dec 2026): f672068 had two `seeds` check runs, success from the push run of dst.yml and
# skipped (by design) from a dispatched soak run of the same commit; the workflow read the skipped one and refused.
@pytest.mark.parametrize("where", ["runs_before", "runs_after"])
@pytest.mark.parametrize("dup", [("completed", "skipped"), ("completed", "neutral")])
def test_a_skipped_or_neutral_duplicate_of_a_passed_check_is_ignored(tmp_path, where, dup):
    r, o, summary, _ = play(tmp_path, "candidate", {}, **{where: [("seeds", *dup), ("web", *dup)]})
    assert r.returncode == 0, r.stdout + r.stderr
    assert o == {"go": "true", "sha": SHA, "soak_run": "60", "seeds": "1302", "required": REQ}, (o, r.stdout, summary)


@pytest.mark.parametrize("where", ["runs_before", "runs_after"])
@pytest.mark.parametrize("dup", [("completed", "failure"), ("completed", "cancelled"), ("completed", "timed_out"),
                                 ("completed", "action_required"), ("in_progress", "null")])
def test_a_bad_duplicate_of_a_passed_check_still_refuses(tmp_path, where, dup):
    r, o, summary, _ = play(tmp_path, "candidate", {}, **{where: [("seeds", *dup)]})
    assert r.returncode == 0, r.stdout + r.stderr
    assert o == {"go": "false"}, (o, summary)
    assert f"the required check 'seeds' is '{dup[0]} {dup[1]}' on ccccccc" in summary, summary


@pytest.mark.parametrize("only", [["skipped"], ["skipped", "skipped"], ["neutral", "skipped"]])
def test_a_check_with_only_skipped_or_neutral_runs_still_refuses(tmp_path, only):
    r, o, summary, _ = play(tmp_path, "candidate", {}, checks={"seeds": only[0]},
                            runs_after=[("seeds", "completed", c) for c in only[1:]])
    assert r.returncode == 0, r.stdout + r.stderr
    assert o == {"go": "false"} and f"the required check 'seeds' is 'completed {only[0]}'" in summary, summary


def test_the_tag_job_makes_one_annotated_tag_that_the_mac_accepts(tmp_path):
    env = {"SHA": SHA, "SOAK_RUN": "60", "SEEDS": "1302", "SERVER": "https://github.com", "RUN_ID": "99",
           "REQUIRED": REQ}
    r, _, summary, calls = play(tmp_path, "tag", env)
    assert r.returncode == 0, r.stdout + r.stderr
    posts = [c for c in calls if c["method"] == "POST"]
    assert [c["path"] for c in posts] == [f"repos/{R}/git/tags", f"repos/{R}/git/refs"]
    day = datetime.now(UTC).strftime("%Y%m%d")
    f = posts[0]["fields"]
    assert f["tag"] == f"rel-{day}-1" and f["object"] == SHA and f["type"] == "commit"
    msg = f["message"]
    assert f"commit: {SHA}" in msg and "soak-run: 60 (https://github.com/falconomad/kaibot/actions/runs/60)" in msg
    assert "soak-seeds: 1302 (0 failed)" in msg and "made-by: release workflow run 99" in msg
    assert f"required-migration: {int(REQ):04d}" in msg and ar.required_migration(msg) == int(REQ)  # #1145
    assert posts[1]["fields"] == {"ref": f"refs/tags/rel-{day}-1", "sha": "e" * 40}
    # the same message on a real tag: release.sh --verify accepts it, and so does the Mac's job
    repo = tmp_path / "r"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPTS / "release.sh", repo / "scripts/release.sh")
    git(tmp_path, "init", "-q", "-b", "main", str(repo))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "x")
    sha = git(repo, "rev-parse", "HEAD")
    git(repo, "tag", "-a", f["tag"], "-m", msg.replace(SHA, sha))
    sh(["bash", "scripts/release.sh", "--verify", f["tag"]], repo, check=True)
    assert ar.ci_record(git(repo, "for-each-ref", "--format=%(contents)", f"refs/tags/{f['tag']}"), sha) is None


def test_the_tag_job_makes_no_second_release_on_one_day(tmp_path):
    env = {"SHA": SHA, "SOAK_RUN": "60", "SEEDS": "1302", "SERVER": "https://github.com", "RUN_ID": "99",
           "REQUIRED": REQ}
    day = datetime.now(UTC).strftime("%Y%m%d")
    r, _, summary, calls = play(tmp_path, "tag", env, today=[{"ref": f"refs/tags/rel-{day}-1"}])
    assert r.returncode == 0 and "at most one release a day" in summary
    assert not [c for c in calls if c["method"] == "POST"]


@pytest.mark.parametrize("bad", [{"SHA": "zz"}, {"SEEDS": "1x"}, {"SHA": "c" * 7}, {"REQUIRED": "6x"},
                                 {"REQUIRED": ""}])
def test_the_tag_job_refuses_a_bad_record(tmp_path, bad):
    env = {"SHA": SHA, "SOAK_RUN": "60", "SEEDS": "1302", "SERVER": "https://github.com", "RUN_ID": "99", **bad}
    r, _, _, calls = play(tmp_path, "tag", env)
    assert r.returncode == 1 and not [c for c in calls if c["method"] == "POST"]


# ---------------------------------------------------------------- the soak's record and DST's concurrency
def test_the_soak_writes_its_record():
    sys.path.insert(0, str(ROOT / "tests/dst"))
    from soak import result_record

    g = result_record(SHA, 5, 1302, [], {"refused start loop": "PASS x"})
    assert g["green"] and g["seeds"] == 1302 and g["failed"] == 0 and g["commit"] == SHA
    assert not result_record(SHA, 5, 1302, [7, 9], {})["green"]
    assert not result_record(SHA, 5, 0, [], {})["green"]
    assert not result_record(SHA, 5, 10, [], {"d": "FAIL y"})["green"]
    dst = (ROOT / ".github/workflows/dst.yml").read_text()
    assert '--json "soak-$I.json" --commit "$GITHUB_SHA"' in dst and "            soak.json\n" in dst
    b = result_record(SHA, 5, 40, [], {"d": "PASS"}, book_seeds=2, wide_seeds=1)
    assert (b["book_seeds"], b["wide_seeds"]) == (2, 1)  # T-2: counted apart


def test_the_soak_counts_its_big_book_and_full_index_seeds_by_the_modes_it_runs():
    sys.path.insert(0, str(ROOT / "tests/dst"))
    from soak import seed_mode

    assert [s for s in range(80) if seed_mode(s) == "wide"] == [30, 70]
    assert [s for s in range(80) if seed_mode(s) == "book"] == [10, 50]
    assert [s for s in range(80) if seed_mode(s) == "nets_off"] == [5, 25, 45, 65]  # M38 Q1 (#1916)


@pytest.mark.parametrize("shards, drills, ok", [
    ([(320, []), (300, []), (310, []), (290, [])], True, True),
    ([(320, []), (300, [1000123]), (310, []), (290, [])], True, False),  # a failing seed in shard 2
    ([(320, []), (300, []), (310, [])], True, False),  # a shard that never reported
    ([(320, []), (300, []), (310, []), (290, [])], False, False),  # shard 1's drill failed
])
def test_the_nightly_soak_adds_its_shards_up_for_the_release_gate(tmp_path, shards, drills, ok):
    """T-2 (audit 4): the night runs in four shards; `nightly-soak` (the job the release gate reads by name) writes
    one soak.json: every shard on this commit, the seeds summed, none failed, shard 1's drills passed."""
    if not shutil.which("jq"):
        pytest.skip("needs jq (the runner has it)")
    doc = DST["jobs"]
    assert doc["soak-shards"]["strategy"]["matrix"]["shard"] == [1, 2, 3, 4]
    assert doc["nightly-soak"]["needs"] == "soak-shards" and "uses" not in str(doc["nightly-soak"]["steps"][1])
    step = _dst_step("nightly-soak", "added up")
    (tmp_path / "shards").mkdir()
    for i, (n, failed) in enumerate(shards, 1):
        d = ({"refused start loop": "PASS 12/12" if drills else "FAIL 3/12"} if i == 1 else {})
        (tmp_path / "shards" / f"soak-{i}.json").write_text(json.dumps(
            {"format": 1, "commit": SHA, "first_seed": 1000 + i, "seeds": n, "book_seeds": 15, "wide_seeds": 7,
             "failed": len(failed), "failed_seeds": failed, "drills": d}))
        (tmp_path / "shards" / f"soak-{i}.md").write_text(f"{n} seeds")
        (tmp_path / "shards" / f"soak-{i}.log").write_text("log")
    env = {"SHARDS": "4", "GITHUB_SHA": SHA, "PATH": os.environ["PATH"]}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, cwd=tmp_path)
    rec = json.loads((tmp_path / "soak.json").read_text())
    assert (r.returncode == 0) is ok and rec["green"] is ok, (r.stdout, r.stderr, rec)
    assert rec["commit"] == SHA and rec["seeds"] == sum(n for n, _ in shards) and rec["drills_ok"] is drills
    assert rec["wide_seeds"] == 7 * len(shards) and "seeds (" in (tmp_path / "soak.md").read_text()


def test_a_push_never_cancels_the_soak_or_mains_dst():
    doc = yaml.safe_load((ROOT / ".github/workflows/dst.yml").read_text())
    c = doc["concurrency"]
    assert c["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    g = c["group"]
    assert "format('dst-push-{0}', github.sha)" in g and "format('dst-soak-{0}', github.ref)" in g


# ---------------------------------------------------------------- #1154: a dispatch of many fresh seeds
DST = yaml.safe_load((ROOT / ".github/workflows/dst.yml").read_text())


def _dst_step(job: str, name_has: str) -> dict:
    return next(s for s in DST["jobs"][job]["steps"] if "run" in s and name_has in (s.get("name") or s.get("id", "")))


@pytest.mark.parametrize("seeds, sizes", [("10000", [400] * 25), ("2500", [400] * 6 + [100]), ("7", [7])])
def test_the_fresh_seeds_are_split_into_shards_that_fit_the_job(tmp_path, seeds, sizes):
    on = DST.get(True, DST.get("on"))
    assert on["workflow_dispatch"]["inputs"]["seeds"]["default"] == "0"
    step = _dst_step("fresh-plan", "plan")
    out, summ = tmp_path / "out", tmp_path / "summ"
    out.write_text("")
    env = {**{k: v for k, v in step["env"].items() if "${{" not in str(v)}, "SEEDS": seeds,
           "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summ), "PATH": os.environ["PATH"]}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    o = dict(ln.split("=", 1) for ln in out.read_text().splitlines())
    shards = json.loads(o["shards"])
    first = int(o["first"])
    assert [s["seeds"] for s in shards] == sizes and [s["i"] for s in shards] == list(range(1, len(sizes) + 1))
    assert [s["first"] for s in shards] == [first + 400 * k for k in range(len(sizes))]  # no seed twice
    assert first >= 2_000_000_000  # above the nightly soak's range
    # T-11 (audit 4): a shard of 400 seeds (17 to 40 minutes measured) inside its time box, the box inside the job's
    assert DST["jobs"]["fresh-seeds"]["timeout-minutes"] <= 90 and "--minutes 60" in \
        _dst_step("fresh-seeds", "shard")["run"] and DST["jobs"]["fresh-seeds"]["timeout-minutes"] >= 60 + 10
    assert len(shards) <= 256  # the matrix limit


@pytest.mark.parametrize("seeds", ["0x", "-3", "40001", "0"])
def test_a_bad_seed_count_is_refused(tmp_path, seeds):
    step = _dst_step("fresh-plan", "plan")
    env = {**{k: v for k, v in step["env"].items() if "${{" not in str(v)}, "SEEDS": seeds,
           "GITHUB_OUTPUT": str(tmp_path / "o"), "GITHUB_STEP_SUMMARY": str(tmp_path / "s"),
           "PATH": os.environ["PATH"]}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 1


@pytest.mark.parametrize("shards, ok", [
    ([(1000, []), (1000, [])], True),
    ([(1000, []), (1000, [2000000123])], False),  # a failing seed
    ([(1000, []), (640, [])], False),  # a shard stopped at its time limit before its seeds
    ([(1000, [])], False),  # a shard that never reported
])
def test_the_fresh_seed_total_is_green_only_when_every_seed_ran_and_passed(tmp_path, shards, ok):
    if not shutil.which("jq"):
        pytest.skip("needs jq (the runner has it)")
    step = _dst_step("fresh-seeds-total", "added up")
    (tmp_path / "shards").mkdir()
    for i, (n, failed) in enumerate(shards, 1):
        (tmp_path / "shards" / f"shard-{i}.json").write_text(json.dumps(
            {"format": 1, "commit": SHA, "seeds": n, "failed": len(failed), "failed_seeds": failed,
             "green": not failed}))
        (tmp_path / "shards" / f"shard-{i}.md").write_text(f"{n} seeds")
    plan = [{"i": 1, "first": 2_000_000_000, "seeds": 1000}, {"i": 2, "first": 2_000_001_000, "seeds": 1000}]
    env = {"SEEDS": "2000", "SHARDS": json.dumps(plan), "GITHUB_SHA": SHA,
           "GITHUB_STEP_SUMMARY": str(tmp_path / "s"), "PATH": os.environ["PATH"]}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, cwd=tmp_path)
    rec = json.loads((tmp_path / "fresh.json").read_text())
    assert (r.returncode == 0) is ok and rec["green"] is ok, (r.stdout, r.stderr, rec)
    assert "Fresh seeds on" in (tmp_path / "s").read_text()
    n = sum(k for k, _ in shards)  # T-11: says honestly how many of the requested seeds ran
    assert f"ran {n} of 2000 seeds" in (tmp_path / "s").read_text()
    assert ("NOT all seeds ran" in (tmp_path / "s").read_text()) is (n < 2000)
    if not ok and any(f for _, f in shards):
        assert rec["failed_seeds"] == [2000000123] and "2000000123" in (tmp_path / "s").read_text()
# ---------------------------------------------------------------------------------------------- #1145 (audit G1)
def needs(name: str, sha: str, required: int) -> str:
    return ci_message(name, sha) + f"required-migration: {required:04d}\n"


def test_a_tag_that_needs_a_migration_production_lacks_is_skipped(mac):
    """#1145: a release whose `required-migration` is above production's schema level is skipped, the next older
    good one is chosen; an unknown level skips every tag that names a number (fail closed); a tag made before #1145
    (no number) is judged as before."""
    work, shas = mac["work"], mac["shas"]
    git(work, "checkout", "-q", "main")
    (work / "f.txt").write_text("c6\n")
    git(work, "commit", "-qam", "c6")
    c6 = git(work, "rev-parse", "HEAD")
    git(work, "tag", "-a", "rel-20261206-1", "-m", needs("rel-20261206-1", c6, 65))
    git(work, "push", "-q", str(mac["origin"]), "main", "--tags")
    git(mac["eng"], "fetch", "-q", "--tags")
    lo = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1", ar.Schema(64, "test"))}
    assert not lo["rel-20261206-1"].ok and "needs migration 0065, production has 0064" in lo["rel-20261206-1"].why
    assert lo["rel-20261202-1"].ok  # no number: a release from before #1145
    hi = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1", ar.Schema(65, "test"))}
    assert hi["rel-20261206-1"].ok and "needs migration 0065" in hi["rel-20261206-1"].why
    unknown = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1", ar.Schema(None, "unknown (x)"))}
    assert not unknown["rel-20261206-1"].ok and "unknown (x)" in unknown["rel-20261206-1"].why
    assert shas  # (the fixture's commits are unchanged)
    r = job(mac, "--dry-run", env={"KAIBOT_SCHEMA_LEVEL": "64"})
    assert r.returncode == 0, r.stderr
    assert "schema:   production at 0064" in r.stdout
    assert "rel-20261206-1: skipped: it needs migration 0065, production has 0064" in r.stdout
    assert "WOULD PIN rel-20261202-1" in r.stdout


def test_the_schema_level_is_read_with_the_publishable_key_and_never_raises(monkeypatch, tmp_path):
    monkeypatch.delenv("KAIBOT_SCHEMA_LEVEL", raising=False)
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:9")  # nothing listens: unknown, not an exception
    s = ar.schema_level(None)
    assert s.level is None and "0066" in s.why
    monkeypatch.setenv("KAIBOT_SCHEMA_LEVEL", "63")
    assert ar.schema_level(None).level == 63
    assert ar.required_migration("commit: x\nrequired-migration: 0064\n") == 64
    assert ar.required_migration("commit: x\n") is None


def test_a_commit_without_a_readable_required_migration_gets_no_release(tmp_path):
    """#1145: the candidate job reads REQUIRED_MIGRATION at the commit; none readable, no release."""
    bad = tmp_path / "schema.py"
    bad.write_text("REQUIRED_MIGRATION = int('63')\n")
    r, o, summary, _ = play(tmp_path, "candidate", {}, schema_file=str(bad))
    assert r.returncode == 0, r.stdout + r.stderr
    assert o == {"go": "false"} and "has no readable REQUIRED_MIGRATION" in summary, summary


# ---------------------------------------------------------------- audit v1 safety, finding 3
# Auto-release: a start that failed for an outside cause is tried again; the new code's own failure is not
# (audit v1 safety, finding 3; scripts/auto_release.py `failure_cause`, `refused_tags`, `lease_unconfirmed`).
# 
# - the cause of a failed start, from what the job saw: exit code 3 (the lease could not be checked), a degraded
#   start that never confirmed its lease, a restart that timed out, a pip or Docker failure before the engine ran are
#   outside causes; a traceback, another exit code, a crash loop or a start that said nothing are the code's own;
# - data/auto_release/refused records the cause; an outside-cause failure is tried again at the next window (not in
#   the window it failed in), at most MAX_TRIES (3) times; a code failure and every line from before (no `cause=`)
#   are refused for good;
# - the whole job on a real checkout (the fake launchctl of test_auto_release): a degraded start and an exit code 3
#   are rolled back as before, recorded `cause=outside`, skipped in the same window and promoted at the next;
# - no promotion is started while the running engine's own lease is not confirmed (engine.log's last lease line, or
#   its rotated copies' when the daily job emptied it).
TAG, SHA = "rel-20261202-1", "c" * 40


def refused(m, *lines):
    d = m["eng"] / "data/auto_release"
    d.mkdir(parents=True, exist_ok=True)
    (d / "refused").write_text("".join(ln + "\n" for ln in lines))


# ---------------------------------------------------------------- the cause
def test_outside_causes():
    up = f"Release: {TAG}@ccccccc\n"
    assert ar.failure_cause("the start failed: 12:00 service engine exited with code 3: launchd starts it again",
                            up + "ERROR Supabase unreachable. No degraded start: ...\n", TAG, SHA) == "outside"
    assert ar.failure_cause("service.sh restart failed: Still running after 90 s: see ./scripts/service.sh logs",
                            "", TAG, SHA) == "outside"
    assert ar.failure_cause("the start failed: Still running after 90 s", "", TAG, SHA) == "outside"
    degraded = (up + "WARNING The engine lease could not be checked (Supabase unreachable?). Starting REDUCING ONLY: "
                "...\nINFO engine up (code rel-20261202-1@ccccccc). Ctrl-C to stop\n")
    assert ar.failure_cause("no healthy start within 10 min (missing: lease taken)", degraded, TAG, SHA) == "outside"
    pip = up + "Starting with Python 3.13.1…\nERROR: Could not find a version that satisfies the requirement x\n"
    assert ar.failure_cause("the start failed: service engine exited with code 1: launchd", pip, TAG, SHA) == "outside"
    docker = up + "Starting with Docker…\nCannot connect to the Docker daemon at unix:///var/run/docker.sock\n"
    assert ar.failure_cause("the start failed: engine exited with code 1", docker, TAG, SHA) == "outside"


def test_the_codes_own_failures():
    up = f"Release: {TAG}@ccccccc\n"
    crash = up + "Traceback (most recent call last):\nImportError: x\n"
    assert ar.failure_cause("the start failed: engine exited with code 1", crash, TAG, SHA) == "code"
    assert ar.failure_cause("the start failed: engine exited with code 4", up, TAG, SHA) == "code"  # journal
    assert ar.failure_cause("the start failed: engine refused to start", up, TAG, SHA) == "code"
    # the engine ran its code, then pip-looking words: still the code's
    ran = up + "INFO engine up (code rel-20261202-1@ccccccc).\nERROR: boom\n"
    assert ar.failure_cause("the start failed: engine exited with code 1", ran, TAG, SHA) == "code"
    # a start that said nothing at all, or a degraded line next to a traceback
    assert ar.failure_cause("no healthy start within 10 min (missing: Release line, engine up, lease taken)", "",
                            TAG, SHA) == "code"
    assert ar.failure_cause("no healthy start within 10 min (missing: lease taken)",
                            up + "Starting REDUCING ONLY\nTraceback (most recent call last):\n", TAG, SHA) == "code"


# ---------------------------------------------------------------- the record
def test_a_legacy_or_code_line_is_refused_for_good(mac):
    refused(mac, "rel-20261202-1 2026-12-05T17:00:00Z no healthy start",
            "rel-20261201-1 2026-12-05T17:00:00Z cause=code the start failed: Traceback")
    r = ar.refused_tags(mac["eng"], at("2026-12-20T12:00:00-05:00"))
    assert set(r) == {"rel-20261202-1", "rel-20261201-1"}
    assert all("did not start healthy here before" in w for w in r.values())


def test_an_outside_failure_waits_for_the_next_window_then_is_tried_again(mac):
    refused(mac, "rel-20261202-1 2026-12-05T17:00:00Z cause=outside the start failed: exited with code 3")
    # the same weekend window (Saturday 12:00 ET failure, Sunday afternoon): not yet
    r = ar.refused_tags(mac["eng"], at("2026-12-06T15:00:00-05:00"))
    assert "tried again at the next window (try 2 of 3)" in r["rel-20261202-1"]
    found = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1", now=at("2026-12-06T15:00:00-05:00"))}
    assert not found["rel-20261202-1"].ok and found["rel-20261201-1"].ok
    # Monday evening: the window closed on Monday 00:00 New York and opened again at 16:30
    assert ar.refused_tags(mac["eng"], at("2026-12-07T17:00:00-05:00")) == {}
    found = {v.tag: v for v in ar.candidates(mac["eng"], "rel-20261130-1", now=at("2026-12-07T17:00:00-05:00"))}
    assert found["rel-20261202-1"].ok


def test_three_outside_failures_are_refused_for_good(mac):
    refused(mac, *(f"rel-20261202-1 2026-12-0{d}T22:00:00Z cause=outside exited with code 3" for d in (3, 4, 5)))
    r = ar.refused_tags(mac["eng"], at("2026-12-20T17:00:00-05:00"))
    assert "failed for an outside cause 3 times" in r["rel-20261202-1"] and "refused for good" in r["rel-20261202-1"]
    refused(mac, *(f"rel-20261202-1 2026-12-0{d}T22:00:00Z cause=outside exited with code 3" for d in (3, 4)))
    assert ar.refused_tags(mac["eng"], at("2026-12-20T17:00:00-05:00")) == {}


def test_an_older_installed_copy_still_reads_every_line_as_refused(mac):
    """Older copies take the first word only: they keep refusing (and retry nothing), as before."""
    refused(mac, "rel-20261202-1 2026-12-05T17:00:00Z cause=outside exited with code 3")
    first_words = {ln.split()[0] for ln in (mac["eng"] / "data/auto_release/refused").read_text().splitlines()}
    assert first_words == {"rel-20261202-1"}


# ---------------------------------------------------------------- the whole job
DEGRADED_START = FAKE_LAUNCHCTL.replace(
    'if grep -qx "$tag" "$F/bad" 2>/dev/null; then',
    'if grep -qx "$tag" "$F/degraded" 2>/dev/null; then\n'
    '      mkdir -p data/live; echo "$c" > data/live/running_commit\n'
    '      { echo "Release: $tag@$s"; echo "2026-12-05 12:00:30 WARNING The engine lease could not be checked '
    '(Supabase unreachable?). Starting REDUCING ONLY: x"\n'
    '        echo "2026-12-05 12:00:55 INFO engine up (code $tag@$s). Ctrl-C to stop"; } '
    '>> "$KAIBOT_LOG_DIR/engine.log"\n'
    '      echo running > "$F/state"\n'
    '    elif grep -qx "$tag" "$F/exit3" 2>/dev/null; then\n'
    '      { echo "Release: $tag@$s"; echo "ERROR Supabase unreachable. No degraded start: no journal record"\n'
    '        echo "2026-12-05 12:00:40 service engine exited with code 3: launchd starts it again"; } '
    '>> "$KAIBOT_LOG_DIR/engine.log"\n'
    '      echo stopped > "$F/state"\n'
    '    elif grep -qx "$tag" "$F/bad" 2>/dev/null; then')


def settle(m):
    old = datetime.now().timestamp() - 600
    os.utime(m["eng"] / "data/live/running_release", (old, old))


def test_a_degraded_start_is_rolled_back_and_retried_at_the_next_window(mac):
    eng, fake = mac["eng"], mac["fake"]
    (fake / "bin/launchctl").write_text(DEGRADED_START)
    (fake / "degraded").write_text("rel-20261202-1\n")
    r = job(mac)
    assert r.returncode == 1, r.stdout + r.stderr
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261130-1"  # rolled back, as before
    line = (eng / "data/auto_release/refused").read_text()
    assert line.startswith("rel-20261202-1 2026-12-05T17:00:00Z cause=outside no healthy start within")
    h = history(mac)
    assert "an outside cause (not the new code): tried again at the next window (try 2 of 3)" in h
    assert "auto-release: rollback to rel-20261130-1: healthy" in h
    fails = [b for p, b in mac["got"] if p == "/check/fail"]
    assert len(fails) == 1 and "try 2 of 3" in fails[0]
    # later in the same window the tag is not tried again (an older verified release would be)
    found = {v.tag: v for v in ar.candidates(eng, "rel-20261130-1", now=at("2026-12-05T12:30:00-05:00"))}
    assert not found["rel-20261202-1"].ok and "try 2 of 3" in found["rel-20261202-1"].why
    # the next window (Monday evening), Supabase back: promoted
    (fake / "degraded").unlink()
    settle(mac)
    r = job(mac, env={"KAIBOT_AUTO_RELEASE_NOW": "2026-12-07T17:00:00-05:00"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert (eng / "data/RELEASE").read_text().strip() == "rel-20261202-1"
    assert "auto-release: rel-20261202-1 is healthy" in history(mac)


def test_exit_code_3_is_an_outside_cause(mac):
    fake = mac["fake"]
    (fake / "bin/launchctl").write_text(DEGRADED_START)
    (fake / "exit3").write_text("rel-20261202-1\n")
    r = job(mac)
    assert r.returncode == 1, r.stdout + r.stderr
    assert " cause=outside the start failed: " in (mac["eng"] / "data/auto_release/refused").read_text()
    assert (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261130-1"


def test_a_crash_of_the_new_code_stays_refused_for_good(mac):
    (mac["fake"] / "bad").write_text("rel-20261202-1\n")
    r = job(mac)
    assert r.returncode == 1
    assert " cause=code the start failed: " in (mac["eng"] / "data/auto_release/refused").read_text()
    assert "did not start healthy here before" in ar.refused_tags(mac["eng"], at("2026-12-20T17:00:00-05:00"))[TAG]


def test_the_third_outside_failure_refuses_it_for_good(mac):
    fake = mac["fake"]
    (fake / "bin/launchctl").write_text(DEGRADED_START)
    (fake / "exit3").write_text("rel-20261202-1\n")
    refused(mac, *(f"rel-20261202-1 2026-12-0{d}T22:00:00Z cause=outside exited with code 3" for d in (3, 4)))
    r = job(mac)
    assert r.returncode == 1
    assert "refused for good after 3 tries" in history(mac)
    assert "refused for good" in ar.refused_tags(mac["eng"], at("2026-12-20T17:00:00-05:00"))[TAG]


# ---------------------------------------------------------------- the running engine's lease
def test_no_promotion_while_the_running_engines_lease_is_not_confirmed(mac):
    log = mac["logs"] / "engine.log"
    log.write_text(log.read_text() + "2026-12-05 11:55:00 ERROR engine lease renewal failed (timeout): no new "
                   "entries until it works again\n")
    r = job(mac)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (mac["fake"] / "calls").exists()
    note = (mac["eng"] / "data/auto_release/note").read_text()
    assert "the running engine's lease is not confirmed now" in note and "rel-20261202-1 is waiting" in note
    d = job(mac, "--dry-run")
    assert "busy:     the running engine's lease is not confirmed now" in d.stdout
    assert "decision: WAIT, then pin rel-20261202-1" in d.stdout
    # renewed again: promoted
    log.write_text(log.read_text() + "2026-12-05 11:58:00 INFO engine lease renewed again: entries allowed\n")
    r = job(mac)
    assert r.returncode == 0 and (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261202-1"


def test_a_reducing_only_engine_is_not_promoted_from(mac):
    log = mac["logs"] / "engine.log"
    log.write_text("2026-12-05 11:50:00 WARNING The engine lease could not be checked (Supabase unreachable?). "
                   "Starting REDUCING ONLY: x\n")
    assert job(mac).returncode == 0 and not (mac["fake"] / "calls").exists()
    assert "not confirmed now" in (mac["eng"] / "data/auto_release/note").read_text()


def test_the_lease_line_is_read_from_the_rotated_copies_too(mac):
    logs = mac["logs"]
    (logs / "engine.log").write_text("2026-12-05 00:01:00 INFO a quiet day\n")  # the daily job emptied it
    assert "no lease line" in ar.lease_unconfirmed(logs)
    (logs / "engine.log.2.gz").write_bytes(gzip.compress(b"INFO engine lease taken (host m, 90 s)\n"))
    (logs / "engine.log.1.gz").write_bytes(gzip.compress(b"ERROR engine lease renewal failed (x): no new\n"))
    assert "not confirmed now" in ar.lease_unconfirmed(logs)  # the newest copy's line wins
    (logs / "engine.log.1.gz").write_bytes(gzip.compress(b"INFO engine lease renewed again: entries allowed\n"))
    assert ar.lease_unconfirmed(logs) is None
    assert job(mac).returncode == 0
    assert (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261202-1"



# ---------------------------------------------------------------- #1175: the engine's lease state file
# The engine writes data/live/lease_state.json at every change of its lease and once a minute while it renews
# (src/kaibot/engine/lease.py `EngineLease.publish`); the job reads it before engine.log, which has a lease line only
# at a start or a change and none after KAIBOT_LOG_KEEP days of a quiet lease.
# Unit cases: tests/test_lease_state_file.py.
def lease_file(m, state, ts=None):
    (m["eng"] / "data/live/lease_state.json").write_text(json.dumps(
        {"state": state, "epoch": 12, "host": "m", "pid": 1, "ts": (ts or datetime.now(UTC)).isoformat()}))


def test_a_long_quiet_lease_is_promoted_from_by_the_state_file(mac):
    (mac["logs"] / "engine.log").write_text("2026-12-20 00:01:00 INFO 15 days after the start: no lease line left\n")
    assert job(mac).returncode == 0 and not (mac["fake"] / "calls").exists()
    assert "no lease line" in (mac["eng"] / "data/auto_release/note").read_text()
    lease_file(mac, "confirmed")
    r = job(mac)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261202-1"


def test_a_fresh_state_file_that_is_not_confirmed_wins_over_an_old_log_line(mac):
    lease_file(mac, "failing")  # the fixture's engine.log says confirmed at the start
    assert job(mac).returncode == 0 and not (mac["fake"] / "calls").exists()
    note = (mac["eng"] / "data/auto_release/note").read_text()
    assert "lease_state.json says failing" in note and "rel-20261202-1 is waiting" in note


def test_a_stale_state_file_is_ignored_for_the_log(mac):
    lease_file(mac, "failing", datetime.now(UTC) - timedelta(hours=2))  # a release before a roll-back wrote it
    r = job(mac)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (mac["eng"] / "data/RELEASE").read_text().strip() == "rel-20261202-1"
