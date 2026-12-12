"""Audit 4 O-6 (#1255): `release.sh --show` says how far main is ahead of the pinned release and the auto-release
job's last reason, from the clone alone (no fetch: --show stays read-only, #832)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_show_counts_the_commits_main_is_ahead_and_says_why(tmp_path):
    r = tmp_path / "kaibot"
    (r / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "release.sh", r / "scripts" / "release.sh")
    logs = tmp_path / "logs"
    logs.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("KAIBOT_")}
    env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@x", "KAIBOT_LOG_DIR": str(logs), "HOME": str(tmp_path)})

    def run(*a):
        return subprocess.run(a, cwd=r, env=env, capture_output=True, text=True, timeout=60)

    run("git", "init", "-q", "-b", "main")
    for i in range(3):
        (r / "f.txt").write_text(str(i))
        run("git", "add", "-A")
        run("git", "commit", "-qm", f"c{i}")
        if i == 0:
            run("git", "tag", "-a", "rel-20261211-1", "-m", "a release")
    (r / "data").mkdir()
    (r / "data" / "RELEASE").write_text("rel-20261211-1\n")
    (logs / "auto_release.log").write_text("2026-12-12 21:00 nothing to do: no newer verified release than "
                                           "rel-20261211-1 (none newer)\n\n")
    x = run("bash", "scripts/release.sh", "--show")
    assert x.returncode == 0, x.stdout + x.stderr
    assert "main ahead:  2 commit(s) on heads/main are not in rel-20261211-1" in x.stdout, x.stdout
    assert "auto-release: 2026-12-12 21:00 nothing to do: no newer verified release" in x.stdout, x.stdout
