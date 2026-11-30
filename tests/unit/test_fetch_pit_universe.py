"""#847 (audit 3, D-4): the night fetch builds its point-in-time key list from the checkout's membership itself, so
an index change is fetched the night after it is committed; data/universe/former_members.csv no longer has to be
rebuilt by hand first (a forgotten rebuild left a new member without bars, silently)."""

from __future__ import annotations

import argparse
import os
import subprocess
from datetime import date

import pytest
from daily_helpers import load_script
from test_fetch_daily_sh import repo, sh  # noqa: F401 - the fixture

from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit

TODAY = date(2026, 11, 30)


def args(**kw) -> argparse.Namespace:
    base = {"start": db.START.isoformat(), "key": None, "symbols": "", "symbols_file": None, "no_universe": True,
            "universe": "", "pit_universe": True}
    return argparse.Namespace(**{**base, **kw})


def test_the_list_is_the_memberships_own_lines():
    reqs = load_script().build_requests(args(), TODAY)
    m = pit.Membership.load(today=TODAY)
    assert [(r.symbol, r.asof) for r in reqs] == m.former_members() and len(reqs) == 442
    assert all(r.key == f"{r.symbol}@{r.asof.isoformat()}" for r in reqs)


def test_a_committed_addition_is_asked_without_rebuilding_any_csv(monkeypatch):
    real = pit.Membership.load

    def load(cls, *a, today=None, **k):  # a row as the Data team commits it for the 21 Dec rebalance
        m = real(today=today)
        return pit.Membership([*m.changes, pit.Change(date(2026, 12, 21), ("NEWCO",), ("ACGL",), "planted")],
                              m.aliases, m.universe, today)

    monkeypatch.setattr(pit.Membership, "load", classmethod(load))
    keys = {r.key for r in load_script().build_requests(args(), date(2026, 12, 21))}
    assert "NEWCO@2026-12-21" in keys  # its first day in the index (which key the removed ACGL keeps: #846)


def test_pit_universe_does_not_go_with_key():
    with pytest.raises(SystemExit, match="not with --symbols, --symbols-file, --pit-universe"):
        load_script().build_requests(args(key=["SKYD@2026-11-05"], no_universe=False), TODAY)


ECHO = """#!/bin/sh
case "$*" in
  *"-m certifi"*) echo /dev/null; exit 0 ;;
  *--check*) mkdir -p data/daily/check; echo ok > data/daily/check/integrity.txt; exit 0 ;;
  *) echo "ARGS: $*"; exit 0 ;;
esac
"""


def test_the_night_fetch_asks_the_membership_unless_a_csv_is_named(repo):  # noqa: F811
    (repo / ".venv" / "bin" / "python").write_text(ECHO)
    env = {**os.environ, "KAIBOT_ENV_FILE": str(repo / ".env")}
    env.pop("KAIBOT_FORMER_MEMBERS", None)
    p = subprocess.run(["bash", str(repo / "scripts" / "fetch_daily.sh")], cwd=repo, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=60)
    assert p.returncode == 0, p.stdout
    (line,) = [x for x in p.stdout.splitlines() if x.startswith("ARGS: scripts/fetch_daily.py")]  # #843: also the check
    assert "--pit-universe" in line and "--symbols-file" not in line
    (repo / "mine.csv").write_text("symbol,asof_date\nACGL,2026-11-05\n")
    p = subprocess.run(["bash", str(repo / "scripts" / "fetch_daily.sh")], cwd=repo,
                       env={**env, "KAIBOT_FORMER_MEMBERS": str(repo / "mine.csv")}, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=60)
    (line,) = [x for x in p.stdout.splitlines() if x.startswith("ARGS: scripts/fetch_daily.py")]  # #843: also the check
    assert f"--symbols-file {repo / 'mine.csv'}" in line and "--pit-universe" not in line
    assert sh(repo).returncode == 0  # a CSV that does not exist: today's universe only, as before
