"""S6-11 (#1596): `trials.append` treated any non-empty `prereg_sha256` as registered; the check against the
committed pre-registration existed but was off everywhere. The research scripts now append through
`trials.append_verified`; the engine's own appends keep the standard-library `append`."""

from __future__ import annotations

import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import prereg
from kaibot.evaluation import trials as trials_mod

SCRIPTS = ("trend_momentum_gbm", "trend_momentum_band", "index_core", "index_core_book", "near_close_1550_rerun",
           "trend_momentum_ensemble", "trend_momentum_overlay")


def test_s6_11_a_made_up_hash_is_refused_and_the_committed_one_is_written(tmp_path):
    f = tmp_path / "t.jsonl"
    with pytest.raises(ValueError, match="not a committed version"):
        trials_mod.append_verified(f, {"strategy": "trend_momentum", "prereg_sha256": "ab" * 32})
    assert not f.exists()
    sha = prereg.require("trend_momentum", ROOT)
    assert trials_mod.append_verified(f, {"strategy": "trend_momentum", "prereg_sha256": sha})["prereg_sha256"] == sha
    # a screen row has no pre-registration to check: written as before
    trials_mod.append_verified(f, {"strategy": "screen:b:x", "variant": "screen", "batch": "b"})
    assert len(f.read_text().splitlines()) == 2


@pytest.mark.parametrize("name", SCRIPTS)
def test_s6_11_the_engine_research_scripts_verify_the_hash(name):
    src = (ROOT / "scripts" / f"{name}.py").read_text()
    assert "trials_mod.append_verified(" in src and "trials_mod.append(" not in src


def test_s6_11_the_intraday_research_command_verifies_the_hash():
    src = (ROOT / "src" / "kaibot" / "engine" / "research.py").read_text()
    assert "trials_mod.append_verified(" in src and "trials_mod.append(" not in src
