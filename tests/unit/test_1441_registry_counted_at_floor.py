"""#1441 follow-up (Product, 14 Dec 2026): a short trial registry with a known floor is scored, with the lost trials
counted against the result.

data/trials.jsonl lost 367 rows (893 -> 526) in the 10 Dec workspace reset; they cannot be recovered. Leaving S4 and a
book's chance test "incomplete" on every short registry would leave every future test incomplete. Instead, when the
floor is known, the K missing rows are counted: each lost row was at least one configuration and could have belonged
to any family or book idea, so K is added to the N the deflated Sharpe uses for the family and for the book's idea
(the whole registry is then counted at the floor). The mark is scored as normal and carries the visible note
"registry short by K rows; at least C configurations counted for them" (S6-15: C is the larger of K and the
configuration floor's shortfall, test_s6_15_configuration_floor.py). Only a registry that is short with no known
floor stays incomplete (test_1441_registry_floor.py)."""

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
NOTE = "registry short by 3 rows; at least 3 configurations counted for them"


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


def test_load_records_the_floor_and_how_many_rows_are_missing(tmp_path):
    reg = tr.load(None, write(tmp_path / "trials.jsonl", 5), floor=8)
    assert reg.short is not None and reg.floor == 8 and reg.missing == 3
    assert reg.short_note == NOTE
    assert reg.summary()["short_by"] == 3 and reg.summary()["floor"] == 8
    full = tr.load(None, write(tmp_path / "t9.jsonl", 9), floor=8)
    assert full.short is None and full.missing == 0 and full.short_note is None


def test_s4_on_a_short_registry_with_a_floor_is_scored_with_the_lost_trials_counted(tmp_path):
    short = tr.load(None, write(tmp_path / "short.jsonl", 5), floor=8)
    got = g3.s4(GATE, RULE, _active(), short)
    assert got["met"] is not None, got["why"]
    n = got["numbers"]
    assert n["family_configurations"] == 5 + 3 and n["configurations"] == 8
    assert n["registry_short_by"] == 3 and n["registry_note"] == NOTE
    assert n["whole_registry_configurations"] == 8
    # N as if the 3 lost trials had been logged in this family
    complete = g3.s4(GATE, RULE, _active(), tr.load(None, write(tmp_path / "full.jsonl", 8), floor=8))
    assert n["configurations"] == complete["numbers"]["configurations"]
    plain = g3.s4(GATE, RULE, _active(), tr.load(None, write(tmp_path / "plain.jsonl", 5)))
    assert n["dsr"] <= plain["numbers"]["dsr"] + 1e-12  # more trials: never an easier mark


def test_the_note_is_printed_in_the_markdown_line():
    rows = tuple({"trial_id": f"a{i}", "strategy": RULE, "n_trials": 1, "metrics": {tr.ACTIVE_SHARPE: 0.1 * i}}
                 for i in range(4))
    reg = Registry(rows, ("t",), 0, short="short", floor=7, missing=3)
    n4 = g3.s4(GATE, RULE, _active(), reg)["numbers"]
    assert g3.registry_line(n4) == f"- Trial registry: {NOTE} (#1441)."
    assert g3.registry_line({"configurations": 4}) is None


def test_the_books_chance_test_counts_the_lost_rows_in_its_n():
    book = next(iter(GATE.cfg.get("books") or {}), "index_core")
    rows = ({"trial_id": "a", "strategy": book, "n_trials": 1},)
    base = g3.book_configurations(GATE, book, Registry(rows, ("t",), 0))["configurations"]
    got = g3.book_configurations(GATE, book, Registry(rows, ("t",), 0, short="short", floor=370, missing=367))
    assert got["configurations"] == base + 367
    assert got["short_by"] == 367
    assert got["note"] == "registry short by 367 rows; at least 367 configurations counted for them"


def test_a_short_registry_without_a_floor_stays_incomplete():
    rows = ({"trial_id": "a", "strategy": RULE, "n_trials": 1, "metrics": {tr.ACTIVE_SHARPE: 0.3}},)
    reg = Registry(rows, ("t",), 0, short="the registry is not the complete one")
    assert reg.missing == 0 and reg.short_note is None
    assert g3.s4(GATE, RULE, _active(), reg)["met"] is None
    assert g3.book_configurations(GATE, RULE, reg)["configurations"] is None


@pytest.mark.parametrize("missing", [1, 367])
def test_the_counted_n_is_never_below_the_floor_for_the_whole_registry(missing):
    rows = tuple({"trial_id": f"a{i}", "strategy": RULE, "n_trials": 1} for i in range(10))
    reg = Registry(rows, ("t",), 0, short="short", floor=10 + missing, missing=missing)
    assert reg.counted_configurations == reg.configurations + missing >= reg.floor
