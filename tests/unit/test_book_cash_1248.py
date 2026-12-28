"""#1248 (audit 4 R-9): one idle-cash convention for books, written in config/gate_v3.yaml with its date (decision
23 row 5) and printed on every row of the re-score."""

from __future__ import annotations

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3

GATE = g3.GateV3.load(ROOT)


def test_the_config_dates_decision_23s_convention():
    c = g3.book_cash_config(GATE.cfg)
    assert c == {"judged": "zero", "reported": "tbill", "decided": "tbill", "decided_from": date(2026, 12, 4)}


@pytest.mark.parametrize("run_at, conv, words", [
    ("2026-11-27T20:57:34+00:00", "zero", "run before 04 Dec 2026"),
    (datetime(2026, 12, 9, 14, 56, tzinfo=UTC), "tbill", "decision 23's T-bills on the hold-out"),
    ("2026-12-04T00:00:00Z", "tbill", "on or after 04 Dec 2026"),
    (None, "zero", "run time unknown"),
    ("not a time", "zero", "run time unknown"),
])
def test_each_book_row_says_its_convention(run_at, conv, words):
    c = GATE.book_cash(run_at)
    assert c["judged"] == "zero" and c["convention"] == conv and words in c["text"]
    assert c["text"].startswith("0% judged here, T-bills shown")


def test_a_bad_or_undated_convention_is_refused_and_the_old_plain_value_still_reads():
    cfg = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
    for bad in ({"judged": "half"}, {**cfg["book"]["cash"], "decided_from": "soon"}, ["zero"]):
        cfg["book"]["cash"] = bad
        with pytest.raises(ValueError):
            g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())
    cfg["book"]["cash"] = "zero"
    old = g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())
    assert old.book_cash("2026-12-09T00:00:00Z")["convention"] == "zero"


def test_the_rescore_prints_the_idle_cash_on_every_row():
    src = (ROOT / "scripts" / "gate_v3_rescore.py").read_text()
    assert "| Rule | Run | Exposure | Idle cash |" in src
    assert "| Book | Index cap at Hunter | Universe | Idle cash |" in src
    assert '"cash": gate.book_cash(rep.get("run_at"))' in src
    assert "books judged at 0% on this table" in src


# ---------------------------------------------------------------- engine audit A1-D5: bills are no skill


def test_the_loader_refuses_to_judge_bills_until_the_marks_can():
    cfg = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
    cfg["book"]["cash"]["judged"] = "tbill"
    with pytest.raises(ValueError, match="above the bill rate"):
        g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())


def test_a_mix_of_spy_and_bills_shows_no_skill_above_the_bill_rate():
    gate = g3.GateV3.load(ROOT)
    idx = pd.bdate_range("2017-05-01", periods=1900)
    spy = pd.Series(np.random.default_rng(4).normal(0.0004, 0.011, 1900), index=idx)
    bills = pd.Series(0.05 / 252, index=idx)
    mix = 0.4 * spy + 0.6 * bills
    raw = g3.b2_chance(gate, mix, spy, 1)
    assert raw["met"] is True  # raw Sharpes: a book is "better" for holding bills
    above = g3.b2_chance(gate, mix, spy, 1, rf=bills)
    assert above["numbers"]["sharpe_over_spy"] == pytest.approx(0.0, abs=1e-9) and above["met"] is False
    zero = g3.b2_chance(gate, mix, spy, 1, rf=0.0 * bills)
    assert zero == raw  # cash at 0%, as judged today: nothing changes
