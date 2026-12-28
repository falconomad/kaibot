"""S6-6 (#1570): `--trials ''` ("no registry") is for the committed fixture only. Six research scripts took it on
the real store, ran, printed and wrote their numbers, and logged no trial row. Now each refuses it without
--fixture, before any data is read; and every script appends its rows before it writes a report (S6-3, #1567)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import trials as trials_mod

SCRIPTS = ROOT / "scripts"
NAMES = ("trend_momentum_gbm", "trend_momentum_band", "index_core", "index_core_book", "near_close_1550_rerun",
         "screen_batch", "trend_momentum_ensemble")


def test_s6_6_script_registry():
    assert trials_mod.script_registry("", "d", fixture=True) is None
    assert trials_mod.script_registry(None, "d", fixture=False) == Path("d") / "trials.jsonl"
    assert trials_mod.script_registry("x.jsonl", "d", fixture=False) == Path("x.jsonl")
    with pytest.raises(SystemExit, match="fixture only"):
        trials_mod.script_registry("", "d", fixture=False)


@pytest.mark.parametrize("name", NAMES)
def test_s6_6_no_registry_on_the_store_is_refused_before_any_read(name, tmp_path, monkeypatch):
    if name == "trend_momentum_gbm":
        pytest.importorskip("sklearn")
    sys.path.insert(0, str(SCRIPTS))
    mod = importlib.import_module(name)
    from kaibot.engine import daily_report as dr

    def never(*a, **k):
        raise AssertionError("data was read")

    monkeypatch.setattr(dr, "load_store", never)
    monkeypatch.setattr(dr, "load_fixture", never)
    argv = ["--data", str(tmp_path / "d"), "--trials", ""]
    if name == "screen_batch":
        f = tmp_path / "b.yaml"
        f.write_text(yaml.safe_dump({"id": "s66", "date": "2026-12-17", "family": "cross_sectional_momentum",
                                     "candidates": [{"name": "screen_x", "signal": "momentum"}]}))
        argv += ["--batch", str(f), "--committed", "no"]
    with pytest.raises(SystemExit, match="fixture only"):
        mod.main(argv)
    assert not (tmp_path / "d").exists()


@pytest.mark.parametrize("name", NAMES)
def test_s6_6_rows_are_appended_before_the_report_is_written(name):
    """Source order: the trial append comes before the report's write_text in every script."""
    src = (SCRIPTS / f"{name}.py").read_text()
    main = src[src.index("def main("):]
    assert "trials_mod.script_registry(" in main
    # S6-11 (#1596): the append that checks the row's pre-registration hash counts as the append
    appends = [i for i in (main.find("trials_mod.append("), main.find("trials_mod.append_verified(")) if i >= 0]
    assert appends and min(appends) < main.index(".write_text(")
    assert 'a.trials == ""' not in src


def test_s6_16_a_screen_batch_with_trial_rows_runs_once(tmp_path):
    """S6-16 (#1596): the ledger line is appended by hand later; the run's own trial rows already mark it as run."""
    sys.path.insert(0, str(SCRIPTS))
    import screen_batch

    t = tmp_path / "t.jsonl"
    screen_batch.ran_before("b1", t)  # no file: never ran
    t.write_text('{"variant": "screen", "batch": "b2", "strategy": "screen:b2:x", "n_trials": 1}\n')
    screen_batch.ran_before("b1", t)
    with pytest.raises(SystemExit, match="a batch runs once"):
        screen_batch.ran_before("b2", t)
    screen_batch.ran_before("b2", None)
