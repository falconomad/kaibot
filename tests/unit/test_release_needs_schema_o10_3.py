"""Audit 8, round 3, O10-3: once production has migration 0103, a release from before the run profiles cannot run on it
(docs/ops/migrations_pending.md, step 89). `release.sh <tag>` refuses to pin one and says why; `--force` pins it anyway.
A level nobody can read only warns: a roll-back must work while Supabase is down."""

from __future__ import annotations

import shutil

import pytest
from test_release_promotion import OUTSIDE, ROOT, SCRIPTS, ci_msg, git, sh
from test_release_promotion import repo as repo  # noqa: F401  (the fixture)

NEEDS = "src/kaibot/engine/run_profile.py"
OLD, NEW = "rel-20261201-2", "rel-20261224-1"


@pytest.fixture
def pinned(repo):  # noqa: F811
    r, env, _ = repo
    for n in ("auto_release.py", "healthcheck.py"):
        shutil.copy(SCRIPTS / n, r / "scripts" / n)
    # the real script for the schema level; GitHub's word on the tag is not this test's matter: always yes
    (r / "scripts/auto_release.py").rename(r / "scripts/auto_release_real.py")
    (r / "scripts/auto_release.py").write_text(
        "import runpy, sys\nif '--verify-origin' in sys.argv: sys.exit(0)\n"
        "runpy.run_path(__file__.replace('auto_release.py', 'auto_release_real.py'), run_name='__main__')\n")
    shutil.copy(ROOT / "src/kaibot/ingest/nyse_sessions.py", r / "scripts")  # as in the installed copy
    (r / NEEDS).parent.mkdir(parents=True)
    (r / NEEDS).write_text("# the run profiles\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "run profiles")
    git(r, "tag", "-a", NEW, "-m", ci_msg(r))

    def pin(tag, level, *args):
        x = sh(["bash", "scripts/release.sh", tag, *args], r, {**env, **OUTSIDE, "KAIBOT_SCHEMA_LEVEL": level})
        f = r / "data/RELEASE"
        return x, f.read_text().strip() if f.exists() else ""

    return pin


def test_a_release_from_before_0103_is_refused_once_0103_is_applied(pinned):
    assert pinned(NEW, "103")[1] == NEW
    for level in ("103", "111"):
        x, now = pinned(OLD, level)
        assert x.returncode == 1 and now == NEW, x.stdout
        assert "Refused" in x.stdout and "0103" in x.stdout and "--force" in x.stdout
        assert "Nothing was changed" in x.stdout
    x, now = pinned(OLD, "103", "--force")
    assert x.returncode == 0 and now == OLD


def test_before_0103_any_release_can_be_pinned(pinned):
    x, now = pinned(OLD, "102")
    assert x.returncode == 0 and now == OLD and "0103" not in x.stdout + x.stderr


def test_an_unknown_level_warns_and_pins(pinned):
    x, now = pinned(OLD, "unknown")
    assert x.returncode == 0 and now == OLD and "WARNING" in x.stdout + x.stderr


def test_the_file_the_check_looks_for_is_in_this_repo():
    """Renamed or moved, the check in release.sh would fall silent."""
    assert (ROOT / NEEDS).exists() and NEEDS in (SCRIPTS / "release.sh").read_text()
