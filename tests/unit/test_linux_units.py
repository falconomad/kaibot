"""Audit 4 O-7 (#1256): every launchd job the Mac installs has a Linux counterpart (or a stated reason in the table
of docs/ops/linux/README.md), and the unit files are well formed: the cloud runbook names no unit that does not
exist. Static checks only; the units run for the first time at the owner's rehearsal on a throwaway VM."""

from __future__ import annotations

import configparser
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINUX = ROOT / "docs" / "ops" / "linux"
README = (LINUX / "README.md").read_text()


def _units() -> dict[str, configparser.ConfigParser]:
    out = {}
    for p in sorted(LINUX.glob("kaibot-*.*")):
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.optionxform = str  # keys are case-sensitive in systemd
        cp.read_string(p.read_text())
        out[p.name] = cp
    return out


def test_every_launchd_label_in_scripts_has_a_row():
    labels = set()
    for p in (ROOT / "scripts").iterdir():
        if p.suffix in (".sh", ".py") and p.is_file():
            labels |= set(re.findall(r"com\.kaibot\.[a-z][a-z-]*[a-z]", p.read_text()))
    missing = sorted(lb for lb in labels if f"`{lb}`" not in README)
    assert not missing, f"launchd jobs with no row in docs/ops/linux/README.md: {missing}"


def test_every_unit_in_the_table_exists_and_every_file_is_in_the_table():
    named = set(re.findall(r"`(kaibot-[a-z-]+\.(?:service|timer))`", README))
    named |= {n.replace(".service", ".timer") for n in re.findall(r"`(kaibot-[a-z-]+\.service)` \+ `\.timer`", README)}
    files = {p.name for p in LINUX.glob("kaibot-*.*")}
    assert named == files


def test_units_are_well_formed():
    units = _units()
    assert units
    for name, cp in units.items():
        assert cp.has_section("Unit") and cp["Unit"].get("Description"), name
        if name.endswith(".service"):
            s = cp["Service"]
            assert s.get("ExecStart") and s.get("WorkingDirectory") == "/opt/kaibot", name
            assert s.get("User") == "kaibot", name  # never root
        else:
            t = cp["Timer"]
            assert t.get("Persistent") == "true", name
            assert t.get("Unit") == name.replace(".timer", ".service") and t.get("Unit") in units, name
            assert "America/New_York" in t.get("OnCalendar", ""), name


def test_the_engine_unit_honours_the_hold_and_the_promoted_image():
    s = _units()["kaibot-engine.service"]["Service"]
    assert "data/HOLD" in s["ExecStartPre"]
    assert "--no-build" in s["ExecStart"] and "engine" in s["ExecStart"].split()
    assert s["Restart"] == "on-failure" and s["RestartSec"] == "60"
    w = _units()["kaibot-watchdog.service"]
    assert "kaibot-engine" not in (w["Unit"].get("Requires", "") + w["Unit"].get("After", ""))


def test_no_secret_in_a_unit():
    for p in LINUX.glob("kaibot-*.*"):
        text = p.read_text()
        assert not re.search(r"(?i)(api[_-]?key|secret|password|token)\s*=", text), p.name
        assert "Environment=KAIBOT_ENV_FILE=/run/kaibot/" in text or p.suffix == ".timer", p.name


def test_the_cloud_runbook_states_the_region_fact_and_links_the_units():
    text = (ROOT / "docs" / "ops" / "cloud_move.md").read_text()
    assert "eu-central-1" in text and "next to Alpaca's and Supabase's US regions" not in text
    assert "linux/README.md" in text
