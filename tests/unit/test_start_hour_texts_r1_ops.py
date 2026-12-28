"""Audit loop, round 1, R1-OPERATIONS-4: the engine starts at 13:00 on weekdays (O6-11), and the texts say so."""

from __future__ import annotations

from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def test_the_texts_name_the_hour_that_the_installer_uses():
    hour = 13
    text = (SCRIPTS / "install_service.sh").read_text()
    assert f'START_HOUR="${{KAIBOT_START_HOUR:-{hour}}}"' in text or f"KAIBOT_START_HOUR:-{hour}" in text
    for name in ("service.sh", "run_engine.sh", "install_service.sh"):
        bad = [ln for ln in (SCRIPTS / name).read_text().splitlines()
               if "15:00" in ln and ("weekday" in ln or "starts" in ln) and "O6-11" not in ln]
        assert not bad, bad
