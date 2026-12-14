"""#1441: the gate refuses to score on a trial registry that is not the complete one.

The research runner's data/trials.jsonl held 893 rows on 9 Dec 2026 (job gate-v3-1-rescore-870-c5, sha256 736ca47e...,
976,723 bytes) and 526 rows from 12 Dec on (sha256 00cf5aee..., 572,689 bytes): an append-only file lost 367 rows.
Every logged test raises the pass mark, so a gate scored on the short file would deflate by too few trials. The
registry is append-only, so its row count never goes down: a committed floor (the most rows a committed result read)
tells a short copy, and `load` marks it (`Registry.short`); S4 and the book's chance test then are not scored."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import mtm
from kaibot.evaluation import trials as tr
from kaibot.evaluation.trials import Registry

GATE = g3.GateV3.load(ROOT)
RULE = "trend_momentum_gbm"


def write(path, n):
    path.write_text("".join(json.dumps({"trial_id": f"t{i}", "strategy": RULE, "n_trials": 1,
                                        "prereg_sha256": "x"}) + "\n" for i in range(n)))
    return path


def test_a_registry_file_shorter_than_the_floor_is_marked_short(tmp_path):
    reg = tr.load(None, write(tmp_path / "trials.jsonl", 5), floor=8)
    assert reg.short is not None
    assert "5 rows" in reg.short and "8" in reg.short and "not the complete" in reg.short
    assert reg.summary()["short"] == reg.short


def test_a_registry_at_or_above_the_floor_is_not_short(tmp_path):
    for n in (8, 9):
        assert tr.load(None, write(tmp_path / f"t{n}.jsonl", n), floor=8).short is None


def test_a_missing_file_with_a_floor_is_short(tmp_path):
    assert tr.load(None, tmp_path / "nope.jsonl", floor=3).short is not None


def test_the_committed_floor_is_at_least_the_893_rows_of_the_9_december_rescore():
    assert tr.committed_floor() >= 893


def test_load_uses_the_committed_floor_for_the_machines_registry(tmp_path, monkeypatch):
    """The runner's 526-row file of 12 Dec is short against what was committed. The default floor is for this
    machine's registry (`registry_file`); a file elsewhere (a test's, a scratch copy) has none unless one is given."""
    f = write(tmp_path / "trials.jsonl", 526)
    assert tr.load(None, f).short is None
    monkeypatch.setenv(tr.TRIALS_ENV, str(f))
    reg = tr.load(None, f)
    assert reg.short is not None and "526 rows" in reg.short


def _active():
    idx = pd.bdate_range("2017-05-01", "2024-12-31")
    rng = np.random.default_rng(7)
    spy = pd.Series(rng.normal(0.0005, 0.011, len(idx)), index=idx)
    e = pd.Series(0.8, index=idx)
    own = rng.normal(0.03 / 252, 0.002, len(idx))
    acc = g3.Account(pd.Series(mtm.exposure_matched(spy, e) + own, index=idx), spy, e, universe="point_in_time")
    return g3.active_return(GATE, "selection", acc, None)["active"]


def test_s4_is_not_scored_on_a_short_registry():
    rows = ({"trial_id": "a", "strategy": RULE, "n_trials": 1, "metrics": {tr.ACTIVE_SHARPE: 0.3}},)
    full = g3.s4(GATE, RULE, _active(), Registry(rows, ("t",), 0))
    assert full["met"] is not None
    short = g3.s4(GATE, RULE, _active(), Registry(rows, ("t",), 0, short="the registry is not the complete one"))
    assert short["met"] is None and "not the complete one" in short["why"]


def test_the_books_chance_test_has_no_n_on_a_short_registry():
    book = next(iter(GATE.cfg.get("books") or {}), "index_core")
    rows = ({"trial_id": "a", "strategy": book, "n_trials": 1},)
    assert g3.book_configurations(GATE, book, Registry(rows, ("t",), 0))["configurations"] is not None
    got = g3.book_configurations(GATE, book, Registry(rows, ("t",), 0, short="not the complete one"))
    assert got["configurations"] is None and got["short"] == "not the complete one"
