"""Audit 8 O8-10 (#2043): the log names the setting that is missing, also for the daily and the release check."""

from __future__ import annotations

import shutil

import pytest
from test_backup_restore import SCRIPTS, sh


@pytest.mark.parametrize("check, says", [
    ("engine", "HEALTHCHECKS_PING_URL is not set: alarms are off"),
    ("daily", "neither HEALTHCHECKS_DAILY_URL nor HEALTHCHECKS_PING_URL is set: the daily job's alarms are off"),
    ("release", "neither HEALTHCHECKS_RELEASE_URL nor HEALTHCHECKS_PING_URL is set: the release job's alarms are off")])
def test_o8_10_the_missing_setting_is_named(tmp_path, check, says):
    x = sh([shutil.which("python3"), str(SCRIPTS / "healthcheck.py"), "--check", check, "log", "x"], tmp_path, {})
    assert says in x.stderr, x.stderr
