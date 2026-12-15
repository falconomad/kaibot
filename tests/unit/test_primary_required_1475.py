"""#1475 (audit 4 R-3 follow-up; the owner's decision #1273 option C, decision 24 section 8.2): a rule first
pre-registered after the 31 Jan 2027 review must say `- **Primary hypothesis:** true` or `false` before its run;
a family may have at most one `true`. `prereg.require` (the one call every research entry point makes before it
reads any data) refuses otherwise, with a sentence naming the missing line. Rules pre-registered or run on or before
that date are unchanged."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import prereg
from kaibot.evaluation.prereg import PreregError

sys.path.insert(0, str(ROOT / "tests" / "unit"))
from test_prereg import filled, put  # noqa: E402

LINE = "- **Primary hypothesis:** "


def text(rule: str, primary: str | None, day: str) -> str:
    t = filled(rule, day=day)
    if primary is None:  # the line left out entirely
        return re.sub(r"^- \*\*Primary hypothesis:\*\*.*$\n?", "", t, flags=re.M)
    return t.replace(LINE + "Filled in for the test.", LINE + primary)


def commit(root: Path, when: str) -> None:
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
    for args in (["add", "-A"], ["commit", "-qm", "prereg"]):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, env=env)


def repo(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config" / "gate_v3.yaml", tmp_path / "config" / "gate_v3.yaml")
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    return tmp_path


def test_the_review_day_is_the_owners():
    assert date(2027, 1, 31) == prereg.PRIMARY_REQUIRED_AFTER
    text_ = (ROOT / "docs" / "decisions" / "24_b2_beat_spy.md").read_text()
    assert "31 Jan 2027" in text_ and "#1475" in text_


# ---------------------------------------------------------------- after the review: the line is required


@pytest.mark.parametrize("said", [None, "Filled in for the test.", "maybe"])
def test_a_rule_registered_after_the_review_without_the_line_is_refused(tmp_path: Path, said):
    put(tmp_path, "my_rule", text("my_rule", said, "2027-02-03") if said != "Filled in for the test."
        else filled("my_rule", day="2027-02-03"))
    with pytest.raises(PreregError) as e:
        prereg.require("my_rule", tmp_path, committed=False)
    msg = str(e.value)
    assert "Primary hypothesis" in msg and "true" in msg and "false" in msg and "31 Jan 2027" in msg


@pytest.mark.parametrize("said", ["true", "false"])
def test_a_rule_registered_after_the_review_with_the_line_runs(tmp_path: Path, said):
    put(tmp_path, "my_rule", text("my_rule", said, "2027-02-03"))
    assert len(prereg.require("my_rule", tmp_path, committed=False)) == 64


def test_the_commit_time_decides_not_a_backdated_date_line(tmp_path: Path):
    """In a git checkout the first commit dates the registration: a Date line written as 2027-01-15 on a file first
    committed on 3 Feb 2027 is still after the review."""
    root = repo(tmp_path)
    put(root, "my_rule", text("my_rule", None, "2027-01-15"))
    commit(root, "2027-02-03T10:00:00+00:00")
    with pytest.raises(PreregError, match="Primary hypothesis"):
        prereg.require("my_rule", root)


# ---------------------------------------------------------------- on or before the review: unchanged


@pytest.mark.parametrize("day", ["2026-11-12", "2027-01-31"])
def test_a_rule_registered_on_or_before_the_review_is_unchanged(tmp_path: Path, day):
    put(tmp_path, "my_rule", text("my_rule", None, day))
    assert len(prereg.require("my_rule", tmp_path, committed=False)) == 64


def test_a_rule_committed_before_the_review_is_unchanged_whenever_it_runs(tmp_path: Path):
    root = repo(tmp_path)
    put(root, "my_rule", text("my_rule", None, "2027-01-20"))
    commit(root, "2027-01-20T10:00:00+00:00")
    assert len(prereg.require("my_rule", root)) == 64


def test_every_pre_registration_on_main_still_loads():
    """No retroactive refusal: every committed pre-registration on main is dated before the review."""
    for f in sorted((ROOT / "docs" / "prereg").glob("*.md")):
        if f.name == "TEMPLATE.md":
            continue
        try:
            p = prereg.load(f.stem, ROOT, committed=False)
        except PreregError:
            continue  # a file that does not load today is not this story's
        assert not prereg.primary_required(p), f.name


# ---------------------------------------------------------------- one primary per family


def test_a_second_true_in_a_family_is_refused_before_its_run(tmp_path: Path):
    root = repo(tmp_path)
    # both rules are in the cross_sectional_momentum family of config/gate_v3.yaml
    put(root, "mom_12_1_band", text("mom_12_1_band", "true", "2027-02-02"))
    put(root, "trend_momentum_gbm", text("trend_momentum_gbm", "true", "2027-02-03"))
    with pytest.raises(PreregError) as e:
        prereg.require("trend_momentum_gbm", root, committed=False)
    assert "cross_sectional_momentum" in str(e.value) and "mom_12_1_band" in str(e.value)
    assert "one primary" in str(e.value)


def test_one_true_and_one_false_in_a_family_both_run(tmp_path: Path):
    root = repo(tmp_path)
    put(root, "mom_12_1_band", text("mom_12_1_band", "true", "2027-02-02"))
    put(root, "trend_momentum_gbm", text("trend_momentum_gbm", "false", "2027-02-03"))
    assert len(prereg.require("trend_momentum_gbm", root, committed=False)) == 64
    assert len(prereg.require("mom_12_1_band", root, committed=False)) == 64


def test_the_template_says_the_line_is_required_after_the_review():
    t = (ROOT / "docs" / "prereg" / "TEMPLATE.md").read_text()
    assert "- **Primary hypothesis:** <<true or false" in t
    assert "Required for a rule pre-registered after the 31 Jan 2027 review" in " ".join(t.split())


def test_the_rule_builder_writes_the_line_into_the_pre_registration_it_generates():
    """Decision 25 point 2: the builder's frozen pre-registration (0073's `kaibot.rule_plan`) says `false`; a user
    rule is exploratory (decision 23)."""
    sql = (ROOT / "migrations" / "0073_rule_builder_store.sql").read_text()
    body = sql.split("create or replace function kaibot.rule_plan", 1)[1].split("end $$;", 1)[0]
    assert "'- **Primary hypothesis:** false" in body
    assert prereg.primary_of("- **Primary hypothesis:** false (a user rule is exploratory)\n") is False
