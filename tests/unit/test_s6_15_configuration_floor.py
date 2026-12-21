"""S6-15 (#1596; Product, 21 Dec 2026, decision 18 section 13 amendment): lost registry rows are counted at the
CONFIGURATION floor, not as one configuration each.

The committed floor (`registry_floor.json`) records rows and configurations. A registry short by K rows adds the
larger of K and (floor configurations - configurations read) to N, for every family and book idea. A larger N only
raises the hurdle, so no verdict gets easier; the note says "at least"."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import mtm
from kaibot.evaluation import trials as tr
from kaibot.evaluation.trials import Registry

GATE = g3.GateV3.load(ROOT)
RULE = "trend_momentum_gbm"


def write(path, n, strategy=RULE):
    path.write_text("".join(json.dumps({"trial_id": f"t{i}", "strategy": strategy, "n_trials": 1,
                                        "metrics": {tr.ACTIVE_SHARPE: 0.1 * (i % 5)}}) + "\n" for i in range(n)))
    return path


def _active():
    idx = pd.bdate_range("2017-05-01", "2024-12-31")
    rng = np.random.default_rng(7)
    spy = pd.Series(rng.normal(0.0005, 0.011, len(idx)), index=idx)
    e = pd.Series(0.8, index=idx)
    own = rng.normal(0.03 / 252, 0.002, len(idx))
    acc = g3.Account(pd.Series(mtm.exposure_matched(spy, e) + own, index=idx), spy, e, universe="point_in_time")
    return g3.active_return(GATE, "selection", acc, None)["active"]


def test_load_takes_the_configuration_floor_and_counts_the_larger_shortfall(tmp_path):
    reg = tr.load(None, write(tmp_path / "trials.jsonl", 5), floor=8, floor_configurations=40)
    assert reg.missing == 3 and reg.floor_configurations == 40
    assert reg.lost_configurations == 40 - 5  # configurations shortfall beats the 3 rows
    assert reg.counted_configurations == 40
    assert reg.short_note == "registry short by 3 rows; at least 35 configurations counted for them"
    s = reg.summary()
    assert s["short_by"] == 3 and s["short_by_configurations"] == 35 and s["floor_configurations"] == 40


def test_without_a_configuration_floor_each_lost_row_still_counts_at_least_once(tmp_path):
    reg = tr.load(None, write(tmp_path / "trials.jsonl", 5), floor=8)
    assert reg.floor_configurations == 0 and reg.lost_configurations == 3
    assert reg.short_note == "registry short by 3 rows; at least 3 configurations counted for them"


def test_a_small_configuration_shortfall_never_counts_fewer_than_the_lost_rows():
    rows = tuple({"trial_id": f"a{i}", "strategy": RULE, "n_trials": 1} for i in range(10))
    reg = Registry(rows, ("t",), 0, short="short", floor=13, missing=3, floor_configurations=11)
    assert reg.lost_configurations == 3


def test_a_complete_registry_adds_nothing_whatever_the_configuration_floor(tmp_path):
    reg = tr.load(None, write(tmp_path / "trials.jsonl", 9), floor=8, floor_configurations=10_000)
    assert reg.short is None and reg.lost_configurations == 0 and reg.short_note is None
    assert reg.counted_configurations == reg.configurations


def test_s4_and_the_book_test_use_the_configuration_floor(tmp_path):
    short = tr.load(None, write(tmp_path / "short.jsonl", 5), floor=8, floor_configurations=40)
    n = g3.s4(GATE, RULE, _active(), short)["numbers"]
    assert n["family_configurations"] == 5 + 35
    assert n["registry_short_by"] == 35 and n["whole_registry_configurations"] == 40
    rows_only = g3.s4(GATE, RULE, _active(), tr.load(None, write(tmp_path / "r.jsonl", 5), floor=8))["numbers"]
    assert n["dsr"] <= rows_only["dsr"] + 1e-12  # stricter, never looser
    book = next(iter(GATE.cfg.get("books") or {}), "index_core")
    reg = Registry(({"trial_id": "a", "strategy": book, "n_trials": 1},), ("t",), 0, short="short", floor=370,
                   missing=367, floor_configurations=9876)
    base = g3.book_configurations(GATE, book, Registry(reg.rows, ("t",), 0))["configurations"]
    got = g3.book_configurations(GATE, book, reg)
    assert got["configurations"] == base + 9875 and got["short_by"] == 367 and got["short_by_configurations"] == 9875


@pytest.mark.parametrize("have,cfg_floor", [(1, 2), (5, 9876), (526, 9876)])
def test_the_counted_whole_registry_is_never_below_either_floor(have, cfg_floor):
    rows = tuple({"trial_id": f"a{i}", "strategy": RULE, "n_trials": 1} for i in range(have))
    reg = Registry(rows, ("t",), 0, short="short", floor=893, missing=893 - have, floor_configurations=cfg_floor)
    assert reg.counted_configurations >= max(cfg_floor, reg.configurations + reg.missing)


def test_the_committed_configuration_floor_reads_the_floor_file_and_committed_results(tmp_path):
    assert tr.committed_floor_configurations() >= json.loads(tr.FLOOR_FILE.read_text())["configurations"]
    res = tmp_path / "docs" / "research" / "results"
    res.mkdir(parents=True)
    (res / "x.json").write_text(json.dumps({"registry": {"rows": 1, "configurations": 10**7}}))
    (res / "bad.json").write_text("{")
    assert tr.committed_floor_configurations(tmp_path) == 10**7
