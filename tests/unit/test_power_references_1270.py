"""#1270 R-13 (audit 4): the book's power reference (a Sharpe gain over SPY) and the sleeve's (an information ratio)
were one constant read as one thing; each now has its own name and both print the power at 0.1, 0.2 and 0.3 too."""

from __future__ import annotations

import math
import sys
from datetime import UTC, datetime

import pandas as pd

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import mtm

sys.path.insert(0, str(ROOT / "tests" / "unit"))
from test_power_line_875 import FINAL, IDX, entry, gate_with, reg, spy  # noqa: E402
from test_gate_v3 import judge, sleeve  # noqa: E402


def test_two_names_and_a_grid():
    assert mtm.POWER_IR == 0.5 and mtm.POWER_SHARPE_GAIN == 0.5 and mtm.POWER_GRID == (0.1, 0.2, 0.3, 0.5)
    g = mtm.dsr_power_grid(0.4, 0.36, 0.9)
    assert list(g) == ["0.1", "0.2", "0.3", "0.5"] and g["0.5"] == mtm.dsr_power(0.5, 0.4, 0.36, 0.9)
    assert g["0.1"] < g["0.2"] < g["0.3"] < g["0.5"]


def test_the_sleeve_prints_its_ir_grid():
    n4 = judge(sleeve(0.02))["marks"]["s4"]["numbers"]
    assert n4["power_ir"] == 0.5 and set(n4["power_grid"]) == {"0.1", "0.2", "0.3", "0.5"}
    assert math.isclose(n4["power_grid"]["0.5"], n4["power"])
    line = g3.power_line(n4, "information ratio")
    assert "a true information ratio of 0.5 a year" in line and "; at 0.1: " in line and "0.3: " in line


def test_the_book_says_sharpe_gain_not_ir():
    s = spy(11)
    acc = g3.Account(0.6 * s + 0.0003, s, costs=pd.Series(0.00001, index=IDX), universe="point_in_time")
    rep = g3.evaluate_book(gate_with({"core_book": entry("core")}), book="core_book", account=acc, sleeves={},
                           source=FINAL, registry=reg({"core_book": 6}),
                           first_run_at=datetime(2026, 11, 25, tzinfo=UTC), as_of=datetime(2026, 12, 1, tzinfo=UTC))
    ch = rep["marks"]["b2"]["numbers"]["chance"]
    assert ch["power_sharpe_gain"] == 0.5 and "power_ir" not in ch and set(ch["power_grid"]) == {"0.1", "0.2", "0.3",
                                                                                                "0.5"}
    assert "a true Sharpe gain over SPY of 0.5 a year" in g3.render_book(rep)
