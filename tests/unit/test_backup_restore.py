"""Audit 2 ticket 7.5 (#715): the nightly backup includes the research stores and the runner's done.json, writes an
encrypted off-box copy when one is set up (never a plain one), and the restore drill rebuilds the engine and the
runner state from it in a temporary folder and checks them.

Audit 3 O-20 (#890): the runner's own stores (reports/, alarm/, fundamentals/, trials.jsonl in its checkout since
#733) are in the archive; the off-box copy is the default (iCloud Drive); the drill compares each restored registry
with the live file and can write the dated drill record. Until an off-box copy is set up the backup keeps the local
archive and ends with a WARNING (exit 3, a Healthchecks /log from the daily job); once it is set up, a copy that
cannot be written is a failure (exit 1, the /fail alarm).

No network and no real secret: the off-box folder is a temp folder, the age key is made here (a stand-in `age`
when the binary is not installed, so the test never skips), openssl is the system's."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from kaibot.engine.journal import Journal, JournalStore

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"

FAKE_AGE = r"""#!/bin/bash
# stand-in for age: -R recipients -o out in | -d -i identity -o out in; "encrypts" by prefixing a header
set -e
if [ "$1" = -d ]; then id="$3"; out="$5"; in="$6"; [ "$out" != - ] || out=/dev/stdout
  grep -q AGE-SECRET-KEY "$id"; tail -c +9 "$in" > "$out"
else r="$2"; out="$4"; in="${5:--}"; grep -q '^age1' "$r"; { printf 'FAKEAGE\n'; cat "$in"; } > "$out"; fi
"""


def sh(args, cwd, env, check=False):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(env)
    r = subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)
    if check and r.returncode != 0:
        raise AssertionError(r.stdout + r.stderr)
    return r


@pytest.fixture
def mac(tmp_path):
    """A checkout with an engine journal, the research stores and a runner checkout with done.json."""
    home = tmp_path / "home"
    r = home / "Projects" / "kaibot"
    (r / "scripts").mkdir(parents=True)
    for n in ("backup_local.sh", "restore_drill.sh", "backup_rights.sql", "backup_guards.sql"):
        shutil.copy(SCRIPTS / n, r / "scripts")
    live = r / "data" / "live"
    (live / "history").mkdir(parents=True)
    (live / "history" / "SPY.parquet").write_text("cache")
    (live / "engine_holder_id").write_text("holder-1\n")
    st = JournalStore(Journal(live / "journal.sqlite"), live=True)
    run = st.insert("run", {"amount_usd": 5000, "status": "running", "level": "balanced"})
    st.insert("signal", {"run_id": run["id"], "symbol": "A", "mode": "live"})
    st.journal.close()
    d = r / "data"
    (d / "fundamentals" / "facts").mkdir(parents=True)
    pq.write_table(pa.table({"cik": ["1", "2", "3"], "value": [1.0, 2.0, 3.0]}),
                   d / "fundamentals" / "facts" / "cik=0000000001.parquet")
    (d / "fundamentals" / "build.json").write_text("{}")
    (d / "fundamentals" / "raw" / "companyfacts").mkdir(parents=True)
    (d / "fundamentals" / "raw" / "companyfacts" / "CIK1.json.gz").write_text("big download cache")
    (d / "listings").mkdir()
    (d / "listings" / "ipos.parquet").write_text("x")
    (d / "reports" / "gate").mkdir(parents=True)
    (d / "reports" / "gate" / "r.md").write_text("report")
    (d / "alarm").mkdir()
    (d / "alarm" / "top10.csv").write_text("month,rank\n")
    (d / "daily").mkdir()
    (d / "daily" / "SPY.parquet").write_text("downloaded again")
    (d / "trials.jsonl").write_text('{"id": "a", "n_trials": 3}\n{"id": "b"}\n')
    runner = home / "Projects" / "kaibot-runner" / "data" / "runner"
    runner.mkdir(parents=True)
    (runner / "done.json").write_text(json.dumps({"job-1": {"ok": True}, "job-2": {"ok": False}}))
    (runner / "healthchecks_url").write_text("https://hc-ping.com/secret\n")
    rd = runner.parent  # the runner's own stores (#733): what its jobs write
    (rd / "reports" / "gate").mkdir(parents=True)
    (rd / "reports" / "gate" / "after812.md").write_text("runner report")
    (rd / "alarm").mkdir()
    (rd / "alarm" / "top10.csv").write_text("month,rank\n")
    (rd / "fundamentals" / "facts").mkdir(parents=True)
    pq.write_table(pa.table({"cik": ["1", "2", "3", "4"], "value": [1.0, 2.0, 3.0, 4.0]}),
                   rd / "fundamentals" / "facts" / "cik=0000000001.parquet")
    (rd / "fundamentals" / "raw").mkdir()
    (rd / "fundamentals" / "raw" / "big.json.gz").write_text("download cache")
    (rd / "trials.jsonl").write_text('{"id": "a", "n_trials": 3}\n{"id": "b"}\n{"id": "c"}\n')
    (rd / "daily").symlink_to(d / "daily")  # linked from the engine's data/ by install_runner.sh: not backed up
    secrets = home / "Projects" / "kaibot-secrets"
    secrets.mkdir()
    (secrets / ".env").write_text("ALPACA_API_SECRET=never-in-a-backup\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    if not shutil.which("age"):
        (bin_ / "age").write_text(FAKE_AGE)
        (bin_ / "age").chmod(0o755)
    env = {"HOME": str(home), "KAIBOT_LOG_DIR": str(tmp_path / "svc"), "KAIBOT_BACKUP_DB": "0",  # the dump: below
           "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    return r, env, home


def names(archive: Path) -> list[str]:
    with tarfile.open(archive) as t:
        return t.getnames()


def age_key(home: Path) -> Path:
    """An age identity outside the checkout; its public key in the secrets folder."""
    ident = home.parent / "usb" / "kaibot-backup.agekey"
    ident.parent.mkdir()
    if shutil.which("age-keygen"):
        subprocess.run(["age-keygen", "-o", str(ident)], check=True, capture_output=True)
        pub = subprocess.run(["age-keygen", "-y", str(ident)], check=True, capture_output=True, text=True).stdout
    else:
        ident.write_text("AGE-SECRET-KEY-1FAKE\n")
        pub = "age1fakepublickey\n"
    (home / "Projects" / "kaibot-secrets" / "backup_age_recipients.txt").write_text(pub)
    return ident


def drill(r, env, *args):
    """restore_drill.py from this repo (its code and the clone source), the paths as restore_drill.sh gives them."""
    home = Path(env["HOME"])
    return sh([sys.executable, str(SCRIPTS / "restore_drill.py"), "--backup-dir",
               str(home / "Projects" / "kaibot-backups"), "--runner-checkout", str(home / "Projects" / "kaibot-runner"),
               "--engine-checkout", str(r), *args], r, env)


def backup(r, env):
    """backup_local.sh with no off-box folder and no iCloud Drive: the archive is written, then a WARNING (exit 3)."""
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3 and "backup: WARNING no off-box copy, not set up" in x.stdout, x.stdout + x.stderr
    return x


# ---------------------------------------------------------------- what the archive holds


def test_the_archive_has_the_research_stores_done_json_and_a_manifest_and_no_secret(mac):
    r, env, home = mac
    backup(r, env)
    (arch,) = (home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz")
    got = names(arch)
    for want in ("kaibot/data/live/journal.sqlite", "kaibot/data/live/engine_holder_id",
                 "kaibot/data/fundamentals/facts/cik=0000000001.parquet", "kaibot/data/fundamentals/build.json",
                 "kaibot/data/listings/ipos.parquet", "kaibot/data/reports/gate/r.md", "kaibot/data/alarm/top10.csv",
                 "kaibot/data/trials.jsonl", "kaibot/runner/data/runner/done.json", "kaibot/MANIFEST.sha256",
                 # #890: the runner's own stores, from its checkout
                 "kaibot/runner/data/trials.jsonl", "kaibot/runner/data/reports/gate/after812.md",
                 "kaibot/runner/data/alarm/top10.csv", "kaibot/runner/data/fundamentals/facts/cik=0000000001.parquet"):
        assert want in got, want
    assert not any(n.startswith(("kaibot/runner/data/daily", "kaibot/runner/data/fundamentals/raw")) for n in got)
    assert not any(s in n for n in got for s in ("history", "fundamentals/raw", "data/daily", "healthchecks_url",
                                                 ".env", "kaibot-secrets"))
    with tarfile.open(arch) as t:
        man = t.extractfile("kaibot/MANIFEST.sha256").read().decode()
        files = {m.name.removeprefix("kaibot/") for m in t.getmembers() if m.isfile()}
    listed = {ln.split(None, 1)[1] for ln in man.splitlines()}
    assert listed == files - {"MANIFEST.sha256"}


def test_setup_prints_the_commands_and_changes_nothing(mac):
    r, env, home = mac
    x = sh(["bash", "scripts/backup_local.sh", "--setup"], r, env, check=True)
    assert "the nightly backup WARNS until it is" in x.stdout and "FAILS the nightly backup" in x.stdout
    for s in ("./scripts/backup_new_key.sh", "backup_age_recipients.txt", "KAIBOT_BACKUP_OFFBOX_DIR=",
              "com~apple~CloudDocs", "/Volumes/", "restore_drill.sh --offbox --ask-key", "Secrets"):
        assert s in x.stdout, s
    assert "age-keygen" not in x.stdout and ".agekey" not in x.stdout  # no step writes the private key to a file
    assert not (home / "Projects" / "kaibot-backups").exists()


# ---------------------------------------------------------------- the off-box copy


def test_the_off_box_copy_is_age_encrypted_and_the_drill_restores_it(mac, tmp_path):
    r, env, home = mac
    ident = age_key(home)
    off = tmp_path / "icloud" / "kaibot backups"  # a space, as iCloud Drive's path has
    (home / "Projects" / "kaibot-secrets" / ".env").write_text(f'KAIBOT_BACKUP_OFFBOX_DIR="{off}"\n')
    x = sh(["bash", "scripts/backup_local.sh"], r, env, check=True)
    (enc,) = off.glob("kaibot-*.tar.gz.age")
    assert "off-box copy:" in x.stdout and b"holder-1" not in enc.read_bytes()
    assert not list(off.glob("*.tar.gz"))  # never a plain copy
    y = drill(r, env, "--offbox", "--offbox-dir", str(off), "--identity", str(ident), "--no-code")
    assert y.returncode == 0, y.stdout + y.stderr
    assert "PASSED" in y.stdout and "decrypted .age copy" in y.stdout


def test_the_openssl_copy_without_age_and_the_drill_restores_it(mac, tmp_path):
    r, env, home = mac
    pf = home / "Projects" / "kaibot-secrets" / "backup.pass"
    pf.write_text("correct horse battery staple\n")
    off = tmp_path / "disk"
    env = {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(off)}
    sh(["bash", "scripts/backup_local.sh"], r, env, check=True)
    (enc,) = off.glob("kaibot-*.tar.gz.enc")
    y = drill(r, env, "--offbox", "--offbox-dir", str(off), "--passfile", str(pf), "--no-code")
    assert y.returncode == 0 and "decrypted .enc copy" in y.stdout, y.stdout + y.stderr
    pf.write_text("a wrong passphrase\n")
    assert drill(r, env, "--offbox", "--offbox-dir", str(off), "--passfile", str(pf), "--no-code").returncode == 1


def test_no_key_means_no_off_box_copy_and_a_failure_the_daily_job_reports(mac, tmp_path):
    r, env, home = mac
    off = tmp_path / "icloud"
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(off)})
    assert x.returncode == 1 and "nothing is copied in plain" in x.stderr
    assert not off.exists() or not any(off.iterdir())
    assert list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))  # the local archive is kept


@pytest.mark.parametrize("where", ["checkout", "runner"])
def test_a_key_inside_a_checkout_is_refused(mac, tmp_path, where):
    r, env, home = mac
    inside = r if where == "checkout" else home / "Projects" / "kaibot-runner"
    pf = inside / "backup.pass"
    pf.write_text("pw\n")
    x = sh(["bash", "scripts/backup_local.sh"], r,
           {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(tmp_path / "off"), "KAIBOT_BACKUP_PASSFILE": str(pf)})
    assert x.returncode == 1 and "inside the checkout" in x.stderr
    assert not (tmp_path / "off").exists()


def test_an_unreachable_off_box_folder_fails_loudly(mac, tmp_path):
    r, env, home = mac
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    blocker = tmp_path / "not-a-disk"
    blocker.write_text("a file where the folder should be")
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(blocker / "kaibot")})
    assert x.returncode == 1 and "cannot make" in x.stderr


# ---------------------------------------------------------------- the restore drill


def test_the_drill_rebuilds_the_engine_at_its_release_and_the_runner_state(mac):
    r, env, home = mac
    backup(r, env)
    into = home / "restore"
    y = drill(r, env, "--into", str(into), "--keep")
    assert y.returncode == 0, y.stdout + y.stderr
    out = y.stdout
    for s in ("PASSED", "manifest:", "every sha256 matches", "engine code: checked out HEAD", "engine holder id",
              "journal: verified and folded", "run 1", "signal 1", "trials.jsonl: 2 rows",
              "fundamentals: 1 parquet files, 3 rows", "runner: done.json restored", "2 done job ids",
              "runner: trials.jsonl: 3 rows", "runner: fundamentals: 1 parquet files, 4 rows",
              "runner: reports: 1 files", "runner: alarm: 1 files", "the same as"):
        assert s in out, s
    assert (into / "kaibot" / "src" / "kaibot" / "engine" / "journal.py").is_file()  # the code, cloned
    assert (into / "kaibot" / "data" / "live" / "journal.sqlite").is_file()
    assert json.loads((into / "kaibot-runner" / "data" / "runner" / "done.json").read_text())["job-1"]["ok"]
    assert (into / "kaibot-runner" / "data" / "trials.jsonl").read_text().count("\n") == 3
    # the live install is untouched: no file appeared in the checkout's data/
    assert sorted(p.name for p in (r / "data").iterdir()) == ["alarm", "daily", "fundamentals", "listings", "live",
                                                              "reports", "trials.jsonl"]


def test_the_drill_finds_a_changed_file_and_a_damaged_journal(mac, tmp_path):
    r, env, home = mac
    backup(r, env)
    (arch,) = (home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz")
    work = tmp_path / "edit"
    with tarfile.open(arch) as t:
        t.extractall(work, filter="data")
    db = sqlite3.connect(work / "kaibot" / "data" / "live" / "journal.sqlite")
    db.execute("drop trigger entry_no_update")  # a damaged disk, not SQL
    db.execute("update entry set body = replace(body, 'balanced', 'hunter') where seq = (select max(seq) - 1 "
               "from entry)")
    db.commit()
    db.close()
    (work / "kaibot" / "runner" / "data" / "runner" / "done.json").write_text("[not json")
    bad = tmp_path / "kaibot-bad.tar.gz"
    with tarfile.open(bad, "w:gz") as t:
        t.add(work / "kaibot", arcname="kaibot")
    y = drill(r, env, "--archive", str(bad), "--no-code")
    assert y.returncode == 1, y.stdout
    assert "FAIL  manifest:" in y.stdout and "2 changed" in y.stdout
    assert "FAIL  journal: JournalCorrupt" in y.stdout
    assert "FAIL  runner: done.json does not parse" in y.stdout


def test_the_drill_refuses_an_archive_that_writes_outside_its_folder(mac, tmp_path):
    r, env, home = mac
    evil = tmp_path / "kaibot-evil.tar.gz"
    (tmp_path / "x").write_text("x")
    with tarfile.open(evil, "w:gz") as t:
        t.add(tmp_path / "x", arcname="../escaped")
    y = drill(r, env, "--archive", str(evil), "--no-code")
    assert y.returncode == 1 and "refused archive member" in y.stdout
    assert not (tmp_path / "escaped").exists()


def test_the_wrapper_passes_the_folders_from_the_env_file(mac, tmp_path):
    r, env, home = mac
    (r / "scripts" / "restore_drill.py").symlink_to(SCRIPTS / "restore_drill.py")
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r,
           {**env, "KAIBOT_BACKUP_DIR": str(tmp_path / "empty")})
    assert y.returncode == 2 and f"no backup found in {tmp_path / 'empty'}" in y.stderr


# ---------------------------------------------------------------- audit 3 O-20 (#890)


def test_icloud_drive_is_the_off_box_default(mac):
    r, env, home = mac
    icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    icloud.mkdir(parents=True)
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    x = sh(["bash", "scripts/backup_local.sh"], r, env, check=True)
    assert "iCloud Drive (the default)" in x.stdout
    (enc,) = (icloud / "kaibot-backups").glob("kaibot-*.tar.gz.enc")
    assert b"holder-1" not in enc.read_bytes()


def test_icloud_default_without_a_key_warns_and_copies_nothing_in_plain(mac):
    """iCloud Drive is on but no key was made: not set up yet, so a warning (exit 3), and nothing in plain."""
    r, env, home = mac
    icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    icloud.mkdir(parents=True)
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3 and "no key for iCloud Drive" in x.stdout, x.stdout + x.stderr
    assert "FAILED" not in x.stdout + x.stderr
    assert not [p for p in icloud.rglob("*") if p.is_file()]
    assert list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))  # the local archive is kept


def test_a_key_without_a_folder_or_icloud_drive_warns(mac):
    """A key but no target (no KAIBOT_BACKUP_OFFBOX_DIR, no iCloud Drive): still not set up, a warning."""
    r, env, home = mac
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3 and "no KAIBOT_BACKUP_OFFBOX_DIR and no iCloud Drive" in x.stdout, x.stdout + x.stderr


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


def daily(r, env, url, **extra):
    shutil.copy(SCRIPTS / "service_run.sh", r / "scripts")
    shutil.copy(SCRIPTS / "healthcheck.py", r / "scripts")
    return sh(["bash", "scripts/service_run.sh", "daily"], r,
              {**env, "KAIBOT_DAILY_FETCH": "0", "KAIBOT_AV_EARNINGS": "0", "KAIBOT_MIGRATIONS_WEEKDAY": "8",
               "HEALTHCHECKS_PING_URL": url,
               **extra})


def test_the_daily_job_warns_with_a_log_ping_while_no_off_box_copy_is_set_up(mac, pings):
    """#890 follow-up: nothing set up yet (the owner's Mac tonight): the local archive is written, the daily job
    finishes with a WARNING and pings Healthchecks /log, never /fail."""
    r, env, home = mac
    url, got = pings
    x = daily(r, env, url)
    assert x.returncode == 0, x.stdout + x.stderr
    assert "backup: WARNING no off-box copy, not set up" in x.stdout
    assert "daily job finished; WARNING: backup without off-box copy or database dump (not set up" in x.stdout
    assert "FAILED" not in x.stdout
    assert [p for p, _ in got] == ["/uuid/log"], got
    assert "WARNING: backup without off-box copy" in got[0][1]
    assert list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))


@pytest.mark.parametrize("case", ["unreachable folder", "named folder without a key", "icloud with a key, no access"])
def test_the_daily_job_fails_with_a_fail_ping_once_the_off_box_copy_is_set_up(mac, pings, tmp_path, case):
    """Once a target is set up, an off-box copy that cannot be written is a real failure: exit 1, /fail."""
    r, env, home = mac
    url, got = pings
    secrets = home / "Projects" / "kaibot-secrets"
    extra = {}
    if case == "unreachable folder":
        (secrets / "backup.pass").write_text("pw\n")
        blocker = tmp_path / "not-a-disk"
        blocker.write_text("a file where the disk should be")
        extra["KAIBOT_BACKUP_OFFBOX_DIR"] = str(blocker / "kaibot-backups")
    elif case == "named folder without a key":
        extra["KAIBOT_BACKUP_OFFBOX_DIR"] = str(tmp_path / "icloud")
    else:
        (secrets / "backup.pass").write_text("pw\n")
        icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
        icloud.mkdir(parents=True)
        (icloud / "kaibot-backups").write_text("a file where the folder should be")  # mkdir fails, as no access
    x = daily(r, env, url, **extra)
    assert x.returncode == 1 and "daily job FAILED: backup" in x.stdout, x.stdout + x.stderr
    assert "off-box copy FAILED" in x.stderr and "WARNING no off-box copy" not in x.stdout
    assert [p for p, _ in got] == ["/uuid/fail"], got
    assert "kaibot daily job failed: backup" in got[0][1]
    assert list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))  # the local archive is kept


def test_the_daily_job_finishes_clean_when_the_off_box_copy_is_written(mac, pings, tmp_path):
    r, env, home = mac
    url, got = pings
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    off = tmp_path / "disk" / "kaibot-backups"
    x = daily(r, env, url, KAIBOT_BACKUP_OFFBOX_DIR=str(off))
    assert x.returncode == 0 and "WARNING" not in x.stdout, x.stdout + x.stderr
    assert list(off.glob("kaibot-*.tar.gz.enc"))
    assert [p for p, _ in got] == ["/uuid/log"] and "WARNING" not in got[0][1]


def test_the_restored_registry_may_be_the_start_of_a_grown_live_file(mac):
    r, env, home = mac
    backup(r, env)
    live = home / "Projects" / "kaibot-runner" / "data" / "trials.jsonl"
    live.write_text(live.read_text() + '{"id": "d"}\n')  # a job ran after the backup
    y = drill(r, env, "--no-code")
    assert y.returncode == 0, y.stdout
    assert "runner: trials.jsonl: 3 rows" in y.stdout and "has 4 (1 appended since the backup)" in y.stdout


def test_a_restored_registry_that_is_not_the_live_one_fails(mac):
    """O-20's scenario: the archive's registry is not the file the runner writes (rewritten, or another copy)."""
    r, env, home = mac
    backup(r, env)
    (home / "Projects" / "kaibot-runner" / "data" / "trials.jsonl").write_text('{"id": "other"}\n')
    y = drill(r, env, "--no-code")
    assert y.returncode == 1 and "is not the start of" in y.stdout


def test_an_archive_without_the_runners_stores_fails_the_drill(mac, tmp_path):
    """An archive as before #890: research stores from the engine's checkout only."""
    r, env, home = mac
    backup(r, env)
    (arch,) = (home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz")
    work = tmp_path / "old"
    with tarfile.open(arch) as t:
        t.extractall(work, filter="data")
    top = work / "kaibot"
    for p in ("trials.jsonl",):
        (top / "runner" / "data" / p).unlink()
    for d in ("reports", "alarm", "fundamentals"):
        shutil.rmtree(top / "runner" / "data" / d)
    man = top / "MANIFEST.sha256"
    man.write_text("".join(ln + "\n" for ln in man.read_text().splitlines()
                           if not ln.split(None, 1)[1].startswith("runner/data/") or "runner/data/runner/" in ln))
    old = tmp_path / "kaibot-old.tar.gz"
    with tarfile.open(old, "w:gz") as t:
        t.add(top, arcname="kaibot")
    y = drill(r, env, "--archive", str(old), "--no-code")
    assert y.returncode == 1 and "runner: its research stores" in y.stdout and "O-20" in y.stdout


def test_record_writes_the_dated_block_without_the_home_folder(mac, tmp_path):
    r, env, home = mac
    backup(r, env)
    rec = tmp_path / "drill_records" / "2026-11-30-restore.md"
    y = drill(r, env, "--no-code", "--record", str(rec))
    assert y.returncode == 0, y.stdout
    text = rec.read_text()
    assert text.startswith("# Restore drill, ") and ": PASSED" in text and "```text\nrestore drill " in text
    assert str(home) not in text and "~/Projects/kaibot-backups" in text
    assert drill(r, env, "--no-code", "--record", str(rec)).returncode == 2  # never overwrites a record


def test_only_the_owner_can_read_what_the_backup_writes(mac):
    """Owner's audit, Dec 2026: the archive holds the database and the journal; a loose umask must not open it."""
    r, env, home = mac
    before = os.umask(0o022)
    try:
        backup(r, env)
    finally:
        os.umask(before)
    dest = home / "Projects" / "kaibot-backups"
    made = [p for p in dest.rglob("*") if p.is_file()]
    assert any(p.name.endswith(".tar.gz") for p in made)
    assert {p.name: oct(p.stat().st_mode & 0o077) for p in made if p.stat().st_mode & 0o077} == {}
    assert dest.stat().st_mode & 0o077 == 0
