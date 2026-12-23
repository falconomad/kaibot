"""scripts/fetch_daily.sh (#230, PR A): the nightly refresh writes the integrity summary into logs/fetch_daily.log
once, keeps earlier nights in that log, and passes the check's exit code on. Python and pip are stubs: no network,
no keys (the .env holds placeholders), nothing installed."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STUB = """#!/bin/sh
case "$*" in
  *"-m certifi"*) echo /dev/null; exit 0 ;;
  *check_pit_store*) [ "${PIT_RC:-0}" = 0 ] && echo "OK: live path would trade 2 stocks" \
                     || echo "FAIL: live path would trade only 437 stocks — 63 current members have no key in the store"
                     exit "${PIT_RC:-0}" ;;
  *check_session_envelope*) [ "${ENVELOPE_RC:-0}" = 0 ] && echo "OK: 2026-12-07: 2 daily bars inside the session" \
                     || echo "FAIL: 2026-12-07: 2 of 2 daily bars have a high or low outside the regular session"
                     exit "${ENVELOPE_RC:-0}" ;;
  *fetch_index_holdings*) [ "${HOLDINGS_RC:-0}" = 0 ] && echo "WARN: 2026-12-07: NEWCO held, not ours" \
                     || echo "UNREADABLE: download failed"
                     exit "${HOLDINGS_RC:-0}" ;;
  *fetch_crosscheck*) [ "${SECOND_RC:-0}" = 0 ] && echo "OK: 2 keys compared for 2026-12-07" \
                     || echo "UNAVAILABLE: no MASSIVE_API_KEY"
                     exit "${SECOND_RC:-0}" ;;
  *fetch_daily_close*) [ "${CLOSE_RC:-0}" = 0 ] && echo "OK: 2 held stocks' closes written" \
                     || echo "FAIL: daily_close not written"
                     exit "${CLOSE_RC:-0}" ;;
  *fetch_alarms*) echo "$*" >> alarms.txt; echo "${ALARMS_OUT:-OK: no data alarm tonight}"
                 [ -n "${ALARMS_OUT:-}" ] && exit 1; exit 0 ;;
  *healthcheck*) echo "$*" >> pinged.txt; exit 0 ;;
  *--check*) mkdir -p data/daily/check
             echo "Bar integrity: 2 keys: 2 clean, 0 warn, 0 error." > data/daily/check/integrity.txt
             cat data/daily/check/integrity.txt; exit "${CHECK_RC:-0}" ;;
  *) echo "fetched 2 keys"; exit "${FETCH_RC:-0}" ;;
esac
"""

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "scripts").mkdir()
    for name in ("fetch_daily.sh", "fetch_lock.py"):  # audit 2, 5.12: the script runs itself under the lock
        shutil.copy(ROOT / "scripts" / name, tmp_path / "scripts" / name)
    bin_ = tmp_path / ".venv" / "bin"
    bin_.mkdir(parents=True)
    for name, text in (("python", STUB), ("pip", "#!/bin/sh\nexit 0\n")):
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    (tmp_path / ".env").write_text("ALPACA_API_KEY=placeholder\nALPACA_SECRET=placeholder\n")
    return tmp_path


def sh(repo: Path, *args: str, rc: int = 0, stdout=None, pit: int = 0,
       envelope: int = 0, holdings: int = 0, second: int = 0, close: int = 0,
       fetch: int = 0, alarms: str = "") -> subprocess.CompletedProcess:
    env = {**os.environ, "KAIBOT_ENV_FILE": str(repo / ".env"), "CHECK_RC": str(rc), "PIT_RC": str(pit),
           "ENVELOPE_RC": str(envelope), "HOLDINGS_RC": str(holdings), "SECOND_RC": str(second), "CLOSE_RC": str(close),
           "FETCH_RC": str(fetch), "ALARMS_OUT": alarms,
           "KAIBOT_FORMER_MEMBERS": str(repo / "none.csv")}
    return subprocess.run(["bash", str(repo / "scripts" / "fetch_daily.sh"), *args], cwd=repo, env=env, text=True,
                          stdout=stdout if stdout is not None else subprocess.PIPE, stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL, timeout=60)


def test_a_manual_run_writes_the_summary_into_the_log(repo):
    p = sh(repo)
    assert p.returncode == 0, p.stdout
    log = (repo / "logs" / "fetch_daily.log").read_text()
    assert "fetched 2 keys" in log and "(exit 0)" in log
    assert log.count("Bar integrity: 2 keys") == 1


@pytest.mark.parametrize("rc", [3, 1])
def test_the_check_exit_code_is_passed_on(repo, rc):
    p = sh(repo, rc=rc)
    assert p.returncode == rc
    assert f"(exit {rc})" in (repo / "logs" / "fetch_daily.log").read_text()
    assert ("600-day window" in p.stdout) == (rc == 3)
    assert sh(repo, "--check", rc=rc).returncode == rc  # --check alone (no .env needed)


def test_the_nightly_job_keeps_earlier_nights_and_logs_the_summary_once(repo):
    (repo / "logs").mkdir()
    log = repo / "logs" / "fetch_daily.log"
    log.write_text("== last night\nold line\n")
    with log.open("a") as f:  # what scripts/service_run.sh does: >>logs/fetch_daily.log 2>&1
        f.write("== tonight\n")
        f.flush()
        p = sh(repo, rc=3, stdout=f)
    assert p.returncode == 3
    text = log.read_text()
    assert text.startswith("== last night\nold line\n== tonight\n")
    assert text.count("fetched 2 keys") == 1 and text.count("Bar integrity: 2 keys") == 1


def test_check_runs_without_an_env_file(repo):
    (repo / ".env").unlink()
    assert sh(repo, "--check").returncode == 0


def test_the_pit_store_check_runs_after_every_fetch_and_a_fail_is_pinged(repo):
    """#843 (audit 3, T-1): the store check after each fetch, with its verdict in the log and a /fail ping on FAIL;
    the script's exit code stays the integrity check's."""
    (repo / "scripts" / "healthcheck.py").write_text("# stand-in: the stub python records the call\n")
    p = sh(repo)
    assert p.returncode == 0 and "OK: live path would trade 2 stocks" in p.stdout
    log = (repo / "logs" / "fetch_daily.log").read_text()
    assert "== pit store check" in log and "(exit 0): OK: live path would trade 2 stocks" in log
    assert not (repo / "pinged.txt").exists()  # OK: nothing is sent
    p = sh(repo, pit=1)
    assert p.returncode == 0, "the guard in the engine blocks buys; the fetch itself did not fail"
    (call,) = (repo / "pinged.txt").read_text().splitlines()
    assert "scripts/healthcheck.py --env-file" in call
    assert " fail daily store: FAIL: live path would trade only 437" in call


def test_the_session_envelope_check_runs_after_every_fetch_and_a_fail_is_pinged(repo):
    """23/5 overnight (7 Dec 2026): the daily bars' high and low against the regular session's minutes, after each
    fetch, its verdict in the log, a /fail ping on FAIL; the script's exit code stays the integrity check's."""
    (repo / "scripts" / "healthcheck.py").write_text("# stand-in: the stub python records the call\n")
    p = sh(repo)
    assert p.returncode == 0 and "OK: 2026-12-07: 2 daily bars inside the session" in p.stdout
    log = (repo / "logs" / "fetch_daily.log").read_text()
    assert "== session envelope check" in log and "(exit 0): OK: 2026-12-07" in log
    assert not (repo / "pinged.txt").exists()
    p = sh(repo, envelope=1, rc=3)
    assert p.returncode == 3, "the integrity check's code, not the envelope's"
    pinged = (repo / "pinged.txt").read_text()
    assert "fail daily bars: FAIL: 2026-12-07" in pinged


def test_the_holdings_comparison_is_logged_and_never_changes_the_exit_code(repo):
    """#1238 (D4-4): report only."""
    (repo / "logs").mkdir()
    p = sh(repo)
    assert p.returncode == 0 and "WARN: 2026-12-07: NEWCO" in p.stdout
    assert "== index holdings check" in (repo / "logs" / "fetch_daily.log").read_text()
    p = sh(repo, rc=3, holdings=1)
    assert p.returncode == 3 and "UNREADABLE: download failed" in p.stdout


def test_the_second_source_check_is_logged_and_never_changes_the_exit_code(repo):
    """#1237 (D4-3): report only."""
    (repo / "logs").mkdir()
    p = sh(repo)
    assert p.returncode == 0 and "OK: 2 keys compared" in p.stdout
    assert "== second source check" in (repo / "logs" / "fetch_daily.log").read_text()
    p = sh(repo, rc=3, second=1)
    assert p.returncode == 3 and "UNAVAILABLE: no MASSIVE_API_KEY" in p.stdout


@pytest.mark.parametrize("close", [0, 1])
def test_the_daily_closes_step_logs_its_verdict_and_never_changes_the_exit_code(repo, close):
    """#1375: the held stocks' closes for the chart (fetch_daily_close.py) run after the checks; display only."""
    p = sh(repo, close=close)
    assert p.returncode == 0, p.stdout
    log = (repo / "logs" / "fetch_daily.log").read_text()
    verdict = "OK: 2 held stocks' closes written" if close == 0 else "FAIL: daily_close not written"
    assert "== daily closes " in log and log.rstrip().endswith(verdict)


def test_a_manual_run_keeps_the_earlier_runs_in_the_log(repo):
    """#1494: the engine's failed fetches of 15 Dec 2026 left no text: a later manual run truncated the log."""
    (repo / "logs").mkdir()
    log = repo / "logs" / "fetch_daily.log"
    log.write_text("== the engine's fetch at 11:58 UTC\nAlpaca request failed at XYZ: HTTP 500. Stopped\n")
    assert sh(repo).returncode == 0
    text = log.read_text()
    assert text.startswith("== the engine's fetch at 11:58 UTC\nAlpaca request failed at XYZ")
    assert "fetched 2 keys" in text


def test_a_failed_session_envelope_check_never_makes_the_fetch_fail(repo):
    """#1494: the engine's daily_fetch_failed reads this script's exit code; the envelope check (report only, its
    own /fail ping and the engine's daily_bars_off_session event) never reaches it."""
    (repo / "scripts" / "healthcheck.py").write_text("# stand-in\n")
    p = sh(repo, envelope=1)
    assert p.returncode == 0, p.stdout
    assert "fail daily bars: FAIL" in (repo / "pinged.txt").read_text()


def test_a_failed_download_is_the_exit_code_and_stops_before_the_checks(repo):
    """#1494: what makes daily_fetch_failed: the download's own non-zero exit."""
    p = sh(repo, fetch=1)
    assert p.returncode == 1
    assert "Checking the session envelope" not in p.stdout


def test_d6_5_a_held_store_exits_4_pings_once_and_runs_no_check(repo):
    """#1526 (D6-5): exit 4 of the download = a mass revision holds the store: one /fail ping, exit 4, no checks."""
    (repo / "scripts" / "healthcheck.py").write_text("# stand-in\n")
    p = sh(repo, fetch=4, alarms="ALARM: revisions: Alpaca revised 18000 stored value(s) ... HELD")
    assert p.returncode == 4, p.stdout
    assert "Checking (offline)" not in p.stdout
    assert "--revisions-only" in (repo / "alarms.txt").read_text()
    (call,) = (repo / "pinged.txt").read_text().splitlines()
    assert " fail daily data: ALARM: revisions: Alpaca revised 18000" in call


def test_d6_5_a_second_source_or_holdings_warn_is_pinged_and_never_changes_the_exit_code(repo):
    """#1526 (D6-5): the night's data alarms go out as one /fail ping; the exit code stays the integrity check's."""
    (repo / "scripts" / "healthcheck.py").write_text("# stand-in\n")
    p = sh(repo)
    assert p.returncode == 0 and not (repo / "pinged.txt").exists()
    call = (repo / "alarms.txt").read_text()
    assert "--second-source OK: 2 keys compared" in call and "--holdings WARN: 2026-12-07: NEWCO" in call
    assert "== data alarms" in (repo / "logs" / "fetch_daily.log").read_text()
    p = sh(repo, rc=3, alarms="ALARM: second_source: WARN: 300 closes differ")
    assert p.returncode == 3
    assert " fail daily data: ALARM: second_source: WARN" in (repo / "pinged.txt").read_text()


@pytest.fixture
def pings():
    """A local stand-in for Healthchecks.io: `answers` are its next answers (then "OK"), `got` what arrived."""
    got: list[str] = []
    answers: list[tuple[int, bytes]] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
            code, body = answers.pop(0) if answers else (200, b"OK")
            self.send_response(code)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/uuid", got, answers
    srv.shutdown()


@pytest.mark.parametrize("lost", ["no address", "refused", "unknown check"])
def test_2051_an_outage_is_recorded_as_said_only_when_the_ping_arrived(repo, pings, monkeypatch, lost):
    """QA on #2109, through the real fetch_alarms.py and healthcheck.py: the third night's ping is lost, so the
    outage is still to be said; once a ping arrives it is recorded."""
    url, got, answers = pings
    for k in ("HEALTHCHECKS_PING_URL", "KAIBOT_ENV_FILE"):
        monkeypatch.delenv(k, raising=False)
    py = repo / ".venv" / "bin" / "python"
    real = "".join(f"""  *{n}.py*) shift; exec {sys.executable} {ROOT}/scripts/{n}.py "$@" ;;\n"""
                   for n in ("fetch_alarms", "healthcheck"))
    py.write_text(STUB.replace('case "$*" in\n', 'case "$*" in\n' + real))
    (repo / "scripts" / "healthcheck.py").write_text("# only looked for: the stub python runs the real one\n")
    state = repo / "data" / "daily" / "check" / "alarms_state.json"
    state.parent.mkdir(parents=True)

    def third_night() -> dict:
        doc = json.loads(state.read_text()) if state.exists() else {}
        doc["at"] = datetime.now(UTC).isoformat()
        doc["second_source"] = {**doc.get("second_source", {}), "missing_nights": 3, "alarmed": False}
        state.write_text(json.dumps(doc))
        p = sh(repo, second=1)
        assert p.returncode == 0, p.stdout
        assert "ALARM: second_source: UNAVAILABLE on 3 nights in a row" in p.stdout
        return {"out": p.stdout, **json.loads(state.read_text())["second_source"]}

    env = repo / ".env"
    keys = env.read_text()
    if lost != "no address":
        env.write_text(keys + f"HEALTHCHECKS_PING_URL={url}\n")
        answers.append((500, b"") if lost == "refused" else (200, b"OK (not found)"))
    after = third_night()
    assert "outage_said" not in after and "ping could not be sent" in after["out"]
    env.write_text(keys + f"HEALTHCHECKS_PING_URL={url}\n")
    after = third_night()
    assert after["outage_said"] and "could not be sent" not in after["out"]
    assert "second_source: UNAVAILABLE" in got[-1]
