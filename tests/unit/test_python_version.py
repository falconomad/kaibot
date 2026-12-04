"""Audit 3 T-14 (#867): the checks run on the engine image's Python.

The engine runs in the image of the Dockerfile (`FROM python:3.13...`); CI's `uv sync` took the runner's newest
Python instead (3.14 on ubuntu-latest in Nov 2026: the mutation run's log shows `.venv/lib/python3.14`). The
repository's `.python-version` names the image's minor version, uv and setup-uv follow it, and in CI this test
fails when the interpreter is another one (each job's log also prints it: ci.yml, "the interpreter").
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def image_python() -> tuple[int, int]:
    m = re.search(r"^FROM python:(\d+)\.(\d+)", (ROOT / "Dockerfile").read_text(), re.M)
    assert m, "the Dockerfile's base is python:X.Y..."
    return int(m.group(1)), int(m.group(2))


def test_python_version_file_names_the_images_python():
    pinned = (ROOT / ".python-version").read_text().strip()
    assert tuple(int(x) for x in pinned.split(".")[:2]) == image_python(), pinned


def test_the_suite_runs_on_the_images_python_in_ci():
    if not os.environ.get("GITHUB_ACTIONS"):
        return  # a laptop may run any supported Python; CI must run the image's
    assert sys.version_info[:2] == image_python(), sys.version
