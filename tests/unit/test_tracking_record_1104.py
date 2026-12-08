"""#1104 (follow-up of #837): the weekly Gate C job (scripts/tracking_report.py) under the runner's own macOS user.

That user's secrets folder holds no Supabase key (#837 decision 1), so the job reads the paper record (the run and
its ledger_day rows) from a read-only copy of the engine journal, where the engine wrote them, or from the copy the
owner's daily job shares with that user (scripts/share_journal.py, decision 2). With nothing to read it stops BEFORE
its hold-out read: no read of the opening's 13 is spent and no page is written."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from kaibot.engine.config import ROOT
from kaibot.engine.journal import Journal, live_store

sys.path.insert(0, str(ROOT / "scripts"))
import runner_isolation_check as ric  # noqa: E402
import share_journal  # noqa: E402
import tracking_report  # noqa: E402

RULE = "trend_momentum"
SESSIONS = ("2026-11-16", "2026-11-17", "2026-11-18")


def engine_journal(data: Path, *, run: bool = True, days=SESSIONS, started_on="2026-11-16") -> Path:
    """An engine's data/live/journal.sqlite as the engine writes it: a run row, its ledger_day rows, md_decision."""
    path = data / "live" / "journal.sqlite"
    j = Journal(path)
    store = live_store(j, None)
    if run:
        r = store.insert("run", {"amount_usd": 95_000, "status": "running", "kind": "paper", "level": "aggressive",
                                 "label": "Paper", "started_on": started_on, "peak_equity": 95_000})
        rid = (r[0] if isinstance(r, list) else r)["id"]
        eq = 95_000.0
        for s in days:
            store.upsert("ledger_day", {"run_id": rid, "session": s, "start_equity": eq, "close_equity": eq + 10,
                                        "cash": 0, "invested": 0}, on_conflict="run_id,session")
            eq += 10
        for s in days:
            j.append("md_decision", {"run_id": rid, "strategy": RULE, "session": s, "target": {"AAPL": 1.0}})
    j.db.close()
    return path


class HoldoutRead(Exception):
    """The job reached its hold-out read (the test stops it there: CI never reads the hold-out)."""


@pytest.fixture
def no_supabase(monkeypatch, tmp_path):
    """The runner's user: no Supabase key anywhere, and a runner .env holding only the jobs' names (#837)."""
    for k in ("SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY",
              "SUPABASE_HELPER_EMAIL", "SUPABASE_HELPER_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / "runner-secrets" / ".env"
    env.parent.mkdir()
    env.write_text("SEC_USER_AGENT=kaibot research\nFRED_API_KEY=x\n")
    reads: list[dict] = []

    def enforce(**kw):
        reads.append(kw)
        raise HoldoutRead

    monkeypatch.setattr(tracking_report.holdout, "enforce", enforce)
    return env, reads


def run_job(data: Path, env: Path, journal: Path | None = None, out: Path | None = None):
    args = ["--data", str(data), "--env", str(env), "--out", str(out or data / "out"),
            "--open-holdout", "2026-11-30.trend_momentum.gate_c_tracking"]
    return tracking_report.main(args + (["--journal", str(journal)] if journal else []))


# ---------------------------------------------------------------- the job finds its data under the runner's user


def test_the_paper_record_comes_from_the_journal_with_no_supabase_key(tmp_path, no_supabase):
    env, reads = no_supabase
    data = tmp_path / "engine" / "data"
    journal = engine_journal(data)
    before = journal.read_bytes()
    rec = tracking_report.journal_record(journal, RULE)
    assert rec["problem"] is None and rec["source"] == journal
    assert rec["run"]["amount_usd"] == 95_000 and rec["run"]["level"] == "aggressive"
    assert [d["session"] for d in rec["days"]] == list(SESSIONS)
    assert rec["days"][-1]["close_equity"] == 95_030.0
    assert sorted(rec["decisions"]) == list(SESSIONS)
    with pytest.raises(HoldoutRead):  # it gets as far as the hold-out read, with nothing from Supabase
        run_job(data, env, journal)
    assert len(reads) == 1 and reads[0]["opening"] == "2026-11-30.trend_momentum.gate_c_tracking"
    assert journal.read_bytes() == before  # the engine's journal is never written


def test_without_the_journal_it_reads_the_daily_copy_shared_with_the_runner(tmp_path, no_supabase):
    """#837 decision 2: the runner's user cannot read data/live/journal.sqlite; the owner's daily copy it can."""
    env, reads = no_supabase
    owner = tmp_path / "owner-data"
    engine_journal(owner)
    data = tmp_path / "engine" / "data"
    (data / "live").mkdir(parents=True)
    assert share_journal.share_from(owner / "live" / "journal.sqlite", data, os.getgid()).endswith("mode 640)")
    rec = tracking_report.journal_record(data / "live" / "journal.sqlite", RULE)
    assert rec["problem"] is None and rec["source"] == data / "journal_share" / "journal.sqlite"
    assert [d["session"] for d in rec["days"]] == list(SESSIONS)
    with pytest.raises(HoldoutRead):
        run_job(data, env)
    assert len(reads) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file of mode 000")
def test_an_unreadable_journal_falls_back_to_the_copy(tmp_path, no_supabase):
    data = tmp_path / "engine" / "data"
    journal = engine_journal(data)
    share_journal.share(data, os.getgid())
    journal.chmod(0)
    try:
        rec = tracking_report.journal_record(journal, RULE)
    finally:
        journal.chmod(0o600)
    assert rec["problem"] is None and rec["source"].parent.name == "journal_share"


# ---------------------------------------------------------------- no hold-out read when the data is missing


@pytest.mark.parametrize(("make", "why"), [
    (lambda d: None, "no readable engine journal"),
    (lambda d: engine_journal(d, run=False), "no paper run"),
    (lambda d: engine_journal(d, days=()), "no ledger_day row yet"),
    (lambda d: engine_journal(d, started_on="2026-11-10"), "holds its ledger_day rows only from 2026-11-16"),
    (lambda d: (d / "live").mkdir(parents=True) or (d / "live" / "journal.sqlite").write_bytes(b"not sqlite"),
     "no readable engine journal"),
])
def test_missing_data_stops_before_the_holdout_read_and_writes_no_page(tmp_path, no_supabase, make, why):
    env, reads = no_supabase
    data = tmp_path / "engine" / "data"
    data.mkdir(parents=True)
    make(data)
    with pytest.raises(SystemExit) as e:
        run_job(data, env, out=tmp_path / "out")
    assert why in str(e.value) and "No hold-out read was spent" in str(e.value)
    assert reads == [] and not (tmp_path / "out").exists()


def test_a_run_id_the_journal_does_not_hold_stops_before_the_read(tmp_path, no_supabase):
    env, reads = no_supabase
    data = tmp_path / "engine" / "data"
    engine_journal(data)
    with pytest.raises(SystemExit, match="no paper run .* with id 7"):
        tracking_report.main(["--data", str(data), "--run-id", "7", "--out", str(tmp_path / "out")])
    assert reads == []


def test_the_job_reads_no_supabase_key_and_the_runner_passes_no_env():
    src = (ROOT / "scripts" / "tracking_report.py").read_text()
    assert "SUPABASE" not in src and "Store(" not in src
    import research_runner as rr

    assert rr.load_allowed().specs["scripts/tracking_report.py"].env is False


# ---------------------------------------------------------------- the shared copy, and isolation still holds


def test_the_copy_is_group_readable_only_and_not_written_without_the_group(tmp_path):
    data = tmp_path / "engine" / "data"
    engine_journal(data)
    assert "not written (no group" in share_journal.share(data, None)
    assert not (data / "journal_share").exists()
    line = share_journal.share(data, os.getgid())
    out = data / "journal_share" / "journal.sqlite"
    assert line.endswith("(group kaibot-trials, mode 640)") and out.is_file()
    assert stat.S_IMODE(out.stat().st_mode) == 0o640 and stat.S_IMODE(out.parent.stat().st_mode) == 0o750
    assert not list(out.parent.glob(".journal.sqlite.*")) and not list(out.parent.glob("*-wal"))
    assert "h old, mode 0o640" in share_journal.check(data)
    assert "WARNING not written" in share_journal.share(tmp_path / "nothing", os.getgid())


def test_the_isolation_check_still_passes_with_the_shared_copy(tmp_path):
    """#837's check, run as the runner's user on a correct setup: the copy's folder (750) and file (640) are the
    owner's, so nothing there can be created or opened for writing by the runner's user: every line OK."""
    sys.path.insert(0, str(ROOT / "tests" / "unit"))
    from test_runner_isolation_837 import Denying, engine_tree

    engine, secrets = engine_tree(tmp_path)
    (engine / "data" / "journal_share").mkdir()
    (engine / "data" / "journal_share" / "journal.sqlite").write_bytes(b"copy")
    rows = ric.check(engine, secrets, Denying(engine, secrets))
    assert [r for r in rows if not r[1]] == []
    names = {n for n, _, _ in rows}
    assert "nothing can be created in the engine's data/journal_share/" in names
    assert "the engine's data/journal_share/journal.sqlite cannot be opened for writing" in names


def test_the_install_never_links_the_copy_and_reads_it_on_a_warning():
    sh = (ROOT / "scripts" / "install_runner.sh").read_text()
    private = next(line for line in sh.splitlines() if line.startswith("PRIVATE="))
    assert " journal_share" in private
    assert 'journal_read "$ENGINE/data/journal_share/journal.sqlite"' in sh
    assert "share_journal.py" in (ROOT / "scripts" / "service_run.sh").read_text()
