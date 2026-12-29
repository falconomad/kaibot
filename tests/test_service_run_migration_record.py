"""#888: the Mac's daily job compares the migration record with production once a week (scripts/service_run.sh).

Runs `service_run.sh daily` in a copy of the scripts it needs, with the backup already done today, the bar refresh
off, the weekday forced, and a stand-in `psql` on PATH. No database and no network; the Healthchecks pings go to a
local stand-in where a test checks them.

Until KAIBOT_MIGRATIONS_PGSERVICE is set up the weekly check is a WARNING (Healthchecks /log, no alarm); once it is
set up, a difference or a history it cannot read (psql cannot connect) fails the daily job (/fail)."""

from __future__ import annotations

import datetime as dt
import http.server
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

# 0001-0059 and 0061-0063 (applied by 5 Dec 2026), then production's real rows of 12-14 Dec 2026 (Product, 14 Dec):
# several out of number order (0060, 0065 and 0069 on 14 Dec; 0070-0071 after 0072; 0076 before 0075), each dated in
# the record, so the check prints them as notes and finds 0 differences
ROWS = [(str(20261101000000 + n), f"{n:04d}_m") for n in [*range(1, 60), 61, 62, 63]] + [
    ("20261212123342", "0064_m"), ("20261212123417", "0066_m"), ("20261212150355", "0067_m"),
    ("20261212174102", "0068_m"), ("20261212194303", "0072_m"), ("20261212194349", "0070_m"),
    ("20261212194406", "0071_m"), ("20261214080549", "0060_m"), ("20261214080926", "0065_m"),
    ("20261214081005", "0069_m"), ("20261214170006", "0073_m"), ("20261214170119", "0074_m"),
    ("20261214171038", "0081_m"),
    ("20261214190805", "0076_m"), ("20261214201639", "0075_m"), ("20261214201728", "0077_m"),
    ("20261214211721", "0078_m"), ("20261214211737", "0079_m"), ("20261215112755", "0080_m"),
    ("20261215113409", "0082_m"), ("20261215120342", "0083_m"), ("20261216164946", "0084_m"),
    ("20261216174525", "0085_m"), ("20261217154720", "0086_m"),
    ("20261218020852", "0087_m"), ("20261218025116", "0088_m"),
    ("20261218033400", "0089_m"),
    ("20261218050516", "0090_m"),
    ("20261218055755", "0091_m"), ("20261218055757", "0092_m"),
    ("20261218071234", "0093_m"),
    ("20261221213422", "0094_m"),
    ("20261221231625", "0095_m"),
    ("20261222065331", "0096_m"),
    ("20261222065355", "0097_m"),
    ("20261222065435", "0098_m"),
    ("20261222065437", "0099_m"),
    ("20261222065712", "0100_m"),
    ("20261222082211", "0101_m"),
    ("20261222092927", "0102_m"),
    ("20261223233201", "0103_m"),
    ("20261223233202", "0104_m"),
    ("20261223233203", "0105_m"),
    ("20261223233204", "0106_m"),
    ("20261223233205", "0107_m"),
    ("20261223233206", "0108_m"),
    ("20261223233207", "0109_m"),
    ("20261225074647", "0110_m"),
    ("20261225074804", "0111_m"),
    ("20261225074956", "0112_m"),
    ("20261225075055", "0113_m"),
    ("20261225075146", "0114_m"),
    ("20261225075148", "0115_m"),
    ("20261225075150", "0116_m"),
    ("20261225075152", "0117_m"),
    ("20261225075153", "0118_m"),
    ("20261225075327", "0119_m"),
    ("20261225154317", "0121_m"),
    ("20261225235000", "0120_m"),
    ("20261225235859", "0122_m"), ("20261226051932", "0124_m"), ("20261226051957", "0125_m"),
    ("20261226081800", "0123_m"), ("20261226171132", "0126_m"), ("20261226171227", "0127_m"),
    ("20261226223811", "0128_m"), ("20261227005706", "0129_m"),
    ("20261227031122", "0130_m"), ("20261227093132", "0131_m"),
    ("20261227150419", "0132_m"), ("20261227220801", "0133_m"),
    ("20261228034825", "0134_m"), ("20261228034905", "0135_m"), ("20261228044741", "0136_m"),
    ("20261228070814", "0137_m"), ("20261228080452", "0138_m"),
    ("20261228130220", "0139_m"), ("20261228140124", "0140_m"),
    ("20261228211157", "0141_m"), ("20261228211300", "0142_m"),
    ("20261228222221", "0143_m")]


def _repo(tmp_path: Path, rows: list[tuple[str, str]]) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "docs" / "ops").mkdir(parents=True)
    for f in ("service_run.sh", "migration_record_check.py", "healthcheck.py"):
        shutil.copy2(ROOT / "scripts" / f, repo / "scripts" / f)
    shutil.copytree(ROOT / "migrations", repo / "migrations")
    shutil.copy2(ROOT / "docs" / "ops" / "migrations_pending.md", repo / "docs" / "ops" / "migrations_pending.md")
    (repo / "data" / "live").mkdir(parents=True)
    today = dt.datetime.now(dt.UTC).date()  # the script runs with TZ=UTC below: the same day as its `date`
    (repo / "data" / "live" / f"daily_job.{today:%Y-%m-%d}").touch()  # the backup ran today
    env_file = tmp_path / ".env"
    env_file.write_text("")
    env_file.chmod(0o600)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    psql = bindir / "psql"
    # B6-9 (#1588): the `net` question gets $NET_ANSWER (default: closed to anon and authenticated)
    psql.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$PSQL_ARGV\"\n"
                    "case \"$*\" in *has_schema_privilege*) printf '%s\\n' \"${NET_ANSWER:-f\tf\tf}\"; exit 0 ;; esac\n"
                    "cat <<'EOF'\n" + "".join(f"{v}\t{n}\n" for v, n in rows) + "EOF\n")
    psql.chmod(psql.stat().st_mode | stat.S_IXUSR)
    env = {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path),
           "KAIBOT_ENV_FILE": str(env_file), "KAIBOT_LOG_DIR": str(tmp_path / "logs"), "KAIBOT_DAILY_FETCH": "0",
           "KAIBOT_AV_EARNINGS": "0",
           "KAIBOT_MIGRATIONS_WEEKDAY": str(today.isoweekday()), "PSQL_ARGV": str(tmp_path / "argv"), "TZ": "UTC"}
    return repo, env


def _daily(repo: Path, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "scripts/service_run.sh", "daily"], cwd=repo, env=env, capture_output=True,
                          text=True, timeout=120)


def test_a_full_history_passes_and_the_service_name_is_all_psql_gets(tmp_path):
    repo, env = _repo(tmp_path, ROWS)
    env["KAIBOT_MIGRATIONS_PGSERVICE"] = "kaibot-prod"
    r = _daily(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "daily job finished" in r.stdout
    assert "migration record: 0 differences" in (repo / "logs" / "migration_record.log").read_text()
    assert (tmp_path / "argv").read_text().splitlines()[0] == "service=kaibot-prod"


def test_a_history_that_stops_early_fails_the_daily_job(tmp_path):
    repo, env = _repo(tmp_path, ROWS[:47])  # production as the third audit found it
    env["KAIBOT_MIGRATIONS_PGSERVICE"] = "kaibot-prod"
    r = _daily(repo, env)
    assert r.returncode == 1 and "daily job FAILED: migration_record" in r.stdout
    log = (repo / "logs" / "migration_record.log").read_text()
    # 34 for 0048-0059, 0061-0064 and 0066, + two each for 0060, 0065, 0067-0143 (applied 14-28 Dec)
    assert "history: 0048 has no row" in log and "migration record: 192 differences" in log


@pytest.fixture
def pings():
    """A local Healthchecks stand-in: the paths the daily job pings, with their bodies."""
    got: list[tuple[str, str]] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            got.append((self.path, self.rfile.read(n).decode()))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/uuid", got
    srv.shutdown()


def test_no_service_set_up_warns_with_a_log_ping_and_says_how(tmp_path, pings):
    """Not set up yet (the owner's Mac today): the daily job finishes with a WARNING and pings /log, never /fail."""
    repo, env = _repo(tmp_path, ROWS[:47])  # a drifted history is not read at all: nothing is set up to read it
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARNING migration record check not set up (KAIBOT_MIGRATIONS_PGSERVICE" in r.stdout
    assert "daily job finished; WARNING: migration record check not set up" in r.stdout
    assert "FAILED" not in r.stdout and not (tmp_path / "argv").exists()  # psql never ran
    assert [p for p, _ in got] == ["/uuid/log"], got
    assert "WARNING: migration record check not set up" in got[0][1]


def test_once_set_up_a_difference_is_a_fail_ping(tmp_path, pings):
    repo, env = _repo(tmp_path, ROWS[:47])
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url, "KAIBOT_MIGRATIONS_PGSERVICE": "kaibot-prod"})
    assert r.returncode == 1 and "daily job FAILED: migration_record" in r.stdout, r.stdout + r.stderr
    assert "WARNING" not in r.stdout
    assert [p for p, _ in got] == ["/uuid/fail"], got
    assert "kaibot daily job failed: migration_record" in got[0][1]


def test_b6_9_anon_usage_on_net_is_a_fail_ping(tmp_path, pings):
    """Audit 6 B6-9 (#1588): `anon` with USAGE on `net` (or EXECUTE on net.http_post for anon or authenticated) fails
    the Saturday run, so adding `net` to the exposed schemas can never go unnoticed while #892 is open."""
    repo, env = _repo(tmp_path, ROWS)
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url, "KAIBOT_MIGRATIONS_PGSERVICE": "kaibot-prod",
                      "NET_ANSWER": "t\tf\tf"})
    assert r.returncode == 1 and "daily job FAILED: migration_record" in r.stdout, r.stdout + r.stderr
    log = (repo / "logs" / "migration_record.log").read_text()
    assert "net: anon has USAGE on schema net" in log and "migration record: 1 differences" in log
    assert [p for p, _ in got] == ["/uuid/fail"], got


def test_once_set_up_a_connection_failure_is_a_fail_ping(tmp_path, pings):
    """psql cannot connect (wrong host, no network, a bad ~/.pgpass): the check exits 2, the daily job fails."""
    repo, env = _repo(tmp_path, ROWS)
    psql = tmp_path / "bin" / "psql"
    psql.write_text('#!/bin/sh\necho \'psql: error: connection to server failed: Network is unreachable\' >&2\n'
                    "exit 2\n")
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url, "KAIBOT_MIGRATIONS_PGSERVICE": "kaibot-prod"})
    assert r.returncode == 1 and "daily job FAILED: migration_record" in r.stdout, r.stdout + r.stderr
    assert "WARNING" not in r.stdout
    log = (repo / "logs" / "migration_record.log").read_text()
    assert "FAILED to read the history" in log and "Network is unreachable" in log
    assert [p for p, _ in got] == ["/uuid/fail"], got


def test_a_clean_set_up_check_pings_log_without_a_warning(tmp_path, pings):
    repo, env = _repo(tmp_path, ROWS)
    shutil.copy2(ROOT / "scripts" / "migration_body_check.py", repo / "scripts")
    _live_bodies(tmp_path, repo / "migrations", ROWS, {})
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url, "KAIBOT_MIGRATIONS_PGSERVICE": "kaibot-prod"})
    assert r.returncode == 0 and "WARNING" not in r.stdout, r.stdout + r.stderr
    assert [p for p, _ in got] == ["/uuid/log"] and "WARNING" not in got[0][1]


def test_the_service_name_can_come_from_the_env_file(tmp_path):
    repo, env = _repo(tmp_path, ROWS)
    Path(env["KAIBOT_ENV_FILE"]).write_text("KAIBOT_MIGRATIONS_PGSERVICE=kaibot-prod\n")
    assert _daily(repo, env).returncode == 0


def test_other_days_do_not_run_it(tmp_path):
    repo, env = _repo(tmp_path, ROWS[:47])
    env["KAIBOT_MIGRATIONS_WEEKDAY"] = "8"  # no such day
    r = _daily(repo, env)
    assert r.returncode == 0 and not (repo / "logs" / "migration_record.log").exists()


# ---- audit loop R4-OPS-2: the installed release may be older than main; production is brought up from main's files.
NEWEST = ("0121", "0119")  # in this section the installed release has no 0121 and calls 0119 pending; main has both
BODY = "create or replace function kaibot.r4_probe() returns integer language sql as $$ select {} $$;\n"


def _git(at: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=at,
                          capture_output=True, text=True, check=True).stdout


def _live_bodies(tmp_path: Path, migrations: Path, rows: list[tuple[str, str]], more: dict[str, str]) -> None:
    """The stand-in psql answers the body check's query with the functions of the applied files, and `more` bodies."""
    spec = importlib.util.spec_from_file_location("migration_body_check", ROOT / "scripts/migration_body_check.py")
    bc = importlib.util.module_from_spec(spec)
    sys.modules["migration_body_check"] = bc
    spec.loader.exec_module(bc)
    folder = tmp_path / "applied"
    applied = {n[:4] for _, n in rows}
    folder.mkdir()
    for f in migrations.iterdir():
        if f.name[:4] in applied:
            shutil.copy2(f, folder)
    fns = {k: d.fingerprint for k, d in bc.expected(folder).items()}
    fns.update({k: bc.fingerprint(body) for k, body in more.items()})
    out = []
    for k, fp in fns.items():
        name, args = k[:-1].split("(", 1)
        schema, name = name.split(".", 1)
        out.append({"schema": schema, "name": name, "args": args, "fingerprint": fp})
    (tmp_path / "live.json").write_text(json.dumps(out))
    psql = tmp_path / "bin" / "psql"
    psql.write_text(psql.read_text().replace("case \"$*\" in ", "case \"$*\" in *json_agg*) cat '"
                                             f"{tmp_path}/live.json'; exit 0 ;; ", 1))


def _behind(tmp_path: Path, rows: list[tuple[str, str]], live: int | None = None) -> tuple[Path, dict[str, str]]:
    """`repo` pinned to an older release, its `origin` holding main: a 0121 that changes kaibot.r4_probe from 1 to 2,
    and a 0122 (pending) that changes it to 3. `live`: what the database's r4_probe answers, beside main's functions."""
    rows = [r for r in rows if not "0121" < r[1][:4] < "0990"]  # this small world ends at its own 0122
    repo, env = _repo(tmp_path, rows)
    env["KAIBOT_MIGRATIONS_PGSERVICE"] = "kaibot-prod"
    shutil.copy2(ROOT / "scripts" / "migration_body_check.py", repo / "scripts")
    mig, record = repo / "migrations", repo / "docs" / "ops" / "migrations_pending.md"
    for f in mig.glob("*.sql"):
        if f.name[:4] > "0121":
            f.unlink()
    full = "\n".join(ln for ln in record.read_text().splitlines()
                     if not (re.match(r"- \d{4}: ", ln) and ln[2:6] > "0121"))
    new = next(mig.glob("0121_*"))
    text = new.read_text()
    new.unlink()
    first = next(mig.glob("0001_*"))
    first.write_text(first.read_text() + "\n" + BODY.format(1))
    record.write_text("\n".join("- 0119: **pending** (x)." if ln.startswith("- 0119") else ln
                                for ln in full.splitlines() if not ln.startswith("- 0121")) + "\n")
    _git(repo, "init", "-q", "-b", "release")
    _git(repo, "add", "migrations", "docs", "scripts")
    _git(repo, "commit", "-qm", "the installed release")
    origin = tmp_path / "origin"
    _git(tmp_path, "clone", "-q", str(repo), str(origin))
    _git(origin, "checkout", "-qb", "main")
    (origin / "migrations" / new.name).write_text(text + "\n" + BODY.format(2))
    (origin / "migrations" / "0122_later.sql").write_text(BODY.format(3))
    (origin / "docs" / "ops" / "migrations_pending.md").write_text(full.replace(
        "\n- 0121:", "\n- 0122: **pending** (x).\n- 0121:", 1) + "\n")
    _git(origin, "add", "-A")
    _git(origin, "commit", "-qm", "main")
    _git(repo, "remote", "add", "origin", str(origin))
    if live is not None:
        _live_bodies(tmp_path, origin / "migrations", rows, {"kaibot.r4_probe()": f" select {live} "})
    return repo, env


def test_r4_ops_2_production_ahead_of_the_installed_release_is_no_failure(tmp_path, pings):
    """The Saturday after a migration was applied before its release: main's record says so, the release's cannot."""
    repo, env = _behind(tmp_path, ROWS, live=2)
    head = _git(repo, "rev-parse", "HEAD")
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url})
    log = (repo / "logs" / "migration_record.log").read_text()
    assert r.returncode == 0 and "WARNING" not in r.stdout, r.stdout + r.stderr + log
    assert "compared with: origin/main at " in log and "migration record: 0 differences" in log
    assert "body check: 0 differences" in log  # 0122 is on main and not applied: its body is not expected yet
    assert [p for p, _ in got] == ["/uuid/log"], got
    assert _git(repo, "rev-parse", "HEAD") == head and _git(repo, "status", "--porcelain", "migrations", "docs") == ""


@pytest.mark.parametrize("live", [1, 9])  # the old body although 0121 has its row; a body no file ever had
def test_r4_ops_2_a_function_that_is_not_the_applied_files_is_red(tmp_path, live):
    repo, env = _behind(tmp_path, ROWS, live=live)
    r = _daily(repo, env)
    log = (repo / "logs" / "migration_record.log").read_text()
    assert r.returncode == 1 and "daily job FAILED: migration_record" in r.stdout, r.stdout + log
    assert "differs: kaibot.r4_probe()" in log and "body check: 1 differences" in log


@pytest.mark.parametrize("main_read", [True, False])
def test_r4_ops_2_function_bodies_that_could_not_be_read_are_a_warning(tmp_path, pings, main_read):
    """The history answers and the query for the bodies fails: half a check, so never plain green."""
    repo, env = _behind(tmp_path, ROWS if main_read else [r for r in ROWS if r[1][:4] not in NEWEST], live=2)
    if not main_read:
        _git(repo, "remote", "set-url", "origin", str(tmp_path / "gone"))
    psql = tmp_path / "bin" / "psql"
    broken = psql.read_text().replace(f"cat '{tmp_path}/live.json'; exit 0", "echo boom >&2; exit 2")
    assert broken != psql.read_text()
    psql.write_text(broken)
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url})
    log = (repo / "logs" / "migration_record.log").read_text()
    assert "migration record: 0 differences" in log and "body check: could not run: psql exited 2: boom" in log, log
    assert r.returncode == 0 and "FAILED" not in r.stdout, r.stdout + r.stderr + log
    assert "WARNING: the migration record could not be checked in full" in r.stdout, r.stdout
    assert [p for p, _ in got] == ["/uuid/log"] and "WARNING" in got[0][1], got


def test_r4_ops_2_a_row_that_main_does_not_know_is_still_red(tmp_path):
    repo, env = _behind(tmp_path, [*ROWS, ("20261225200000", "0990_m")])
    r = _daily(repo, env)
    log = (repo / "logs" / "migration_record.log").read_text()
    assert r.returncode == 1 and "history: 0990 has a row" in log and "migration record: 1 differences" in log, log


def test_r4_ops_2_without_github_it_warns_and_says_what_it_compared_with(tmp_path, pings):
    repo, env = _behind(tmp_path, ROWS, live=2)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "gone"))
    url, got = pings
    r = _daily(repo, {**env, "HEALTHCHECKS_PING_URL": url})
    log = (repo / "logs" / "migration_record.log").read_text()
    assert r.returncode == 0 and "FAILED" not in r.stdout, r.stdout + r.stderr + log
    assert "compared with: the installed release's own files (origin/main could not be read" in log
    assert "not judged: production has 0119, 0121" in log
    assert [p for p, _ in got] == ["/uuid/log"] and "GitHub" in got[0][1] and "WARNING" in got[0][1], got


def test_r4_ops_2_without_github_a_real_difference_is_still_red(tmp_path):
    repo, env = _behind(tmp_path, [r for r in ROWS if r[1] != "0090_m"], live=2)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "gone"))
    r = _daily(repo, env)
    log = (repo / "logs" / "migration_record.log").read_text()
    assert r.returncode == 1 and "history: 0090 has no row" in log, r.stdout + log


def test_r4_ops_2_without_github_a_changed_function_is_red_when_nothing_is_ahead(tmp_path):
    repo, env = _behind(tmp_path, [r for r in ROWS if r[1][:4] not in NEWEST], live=9)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "gone"))
    r = _daily(repo, env)
    log = (repo / "logs" / "migration_record.log").read_text()
    assert r.returncode == 1 and "differs: kaibot.r4_probe()" in log, r.stdout + log
