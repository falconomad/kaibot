"""Audit 6 O6-1 (#1549): no person reviews a change to the auto-release job before it replaces its own installed copy
(owner decision #1274: merges stay autonomous while the account is paper only). The installed copy now checks the new
copy's behaviour first (`vet_job`): the market-hours refusal, the hand-made-tag refusals, `provenance` in
`candidates` and the 1,000-seed floor. A copy that lost one is not installed, and the job's check gets one /fail."""

from __future__ import annotations

import importlib.util
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_ar():
    spec = importlib.util.spec_from_file_location("kaibot_auto_release_vet", ROOT / "scripts" / "auto_release.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kaibot_auto_release_vet"] = mod
    spec.loader.exec_module(mod)
    return mod


ar = load_ar()
FILES = {name: (ROOT / path).read_text() for path, name in ar.INSTALLED}
SRC = FILES["auto_release.py"]
DAY = datetime(2027, 1, 4, 22, 0, tzinfo=UTC)  # a Monday evening: three weeks of sessions follow


def with_job(text: str) -> dict[str, str]:
    return {**FILES, "auto_release.py": text}


def test_o6_1_todays_job_passes_its_own_check():
    assert ar.vet_job(FILES, DAY) is None


WIDE_EVENING = "EVENING = (dtime(0, 0), dtime(23, 59))"
SHORT_QUIET = "QUIET = (dtime(9, 0), dtime(9, 1))"


def drop_provenance_in_candidates(src: str) -> str:
    start = src.index("def candidates(")
    end = src.index("\ndef ", start)
    return src[:start] + re.sub(r"provenance\(", "(lambda *a, **k: None)(", src[start:end]) + src[end:]


@pytest.mark.parametrize(("name", "mutate", "said"), [
    ("market hours", lambda s: s.replace("EVENING = (dtime(16, 30), dtime(21, 0))", WIDE_EVENING)
     .replace("QUIET = (dtime(9, 0), dtime(16, 15))", SHORT_QUIET), "window() lets it act"),
    ("tagger", lambda s: s.replace('if tagger.strip().strip("<>") != ACTIONS_BOT:', "if False:"),
     "a tagger that is not GitHub Actions"),
    ("seed floor", lambda s: s.replace("MIN_SOAK_SEEDS = 1000", "MIN_SOAK_SEEDS = 10"), "below 1000"),
    ("no provenance", drop_provenance_in_candidates, "candidates() no longer asks provenance"),
    ("does not import", lambda s: s.replace("def window(", "def window(((", 1), "SyntaxError"),
])
def test_o6_1_a_copy_that_lost_a_gate_is_refused(name, mutate, said):
    text = mutate(SRC)
    assert text != SRC, name
    lost = ar.vet_job(with_job(text), DAY)
    assert lost and said in lost, lost


def test_o6_1_a_refused_copy_is_not_installed_and_alarms_once(tmp_path, monkeypatch):
    why = f"{ar.VET_REFUSED}: rel-20270105-1's auto_release.py fails the installed copy's check (x)"
    monkeypatch.setattr(ar, "refresh_install", lambda *a, **k: (False, why))
    monkeypatch.setattr(ar, "install_home", lambda: tmp_path / "home")
    job = ar.Job(repo=tmp_path, dry=False, env_file=None, log_dir=tmp_path / "logs", now=DAY)
    alarms: list[str] = []
    monkeypatch.setattr(job, "alarm", alarms.append)
    job.self_update(None)
    job.self_update(None)  # the next run: the same refused copy, no second alarm
    assert alarms == [why]
    assert why in (tmp_path / "logs" / "auto_release.log").read_text()
