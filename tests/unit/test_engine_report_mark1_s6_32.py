"""Audit 6 S6-32 (#1597): the engine's research report printed "Gate B mark 1: pass" (and "All marks pass: yes")
from the harness's loose reading (net return positive and 6 positive calendar years, whatever their number, a
part-year counted), where the pre-declared mark (`gate_v2.mark_1`, config/gate_v2.yaml) needs 10 counted years and 6
of 10 positive. The engine's runs now carry gate_v2's reading, and every use of mark 1 in the report reads it."""

from __future__ import annotations

import numpy as np
import pandas as pd

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v2
from kaibot.replay import multiday_core as mc


def series() -> pd.Series:
    """2017-05 to 2024-12 (the research window before the hold-out): 8 calendar years, 6 of them positive."""
    idx = pd.bdate_range("2017-05-01", "2024-12-31")
    r = pd.Series(0.0008, index=idx)
    r[(idx.year == 2018) | (idx.year == 2022)] = -0.0004
    return r


def test_s6_32_the_engine_reports_mark_1_as_the_pre_declared_mark_reads_it():
    r = series()
    st = mc.series_stats(r.index.values.astype("datetime64[D]"), r.to_numpy())
    assert st["positive_years"] == 6 and mc.mark1(st), "the harness's reading: 6 positive years pass"
    pre = dr.mark_1_pre_declared(r)
    assert pre["met"] is False and "the mark needs 10" in pre["why"]
    assert pre == gate_v2.mark_1(gate_v2.GateV2.load(ROOT), r)
    got = mc.gate_b({**st, "mark_1_gate_v2": pre}, None, None, st, None, {"n": {**st, "mark_1_gate_v2": pre}}, None)
    assert got[0]["verdict"] == "fail" and "the mark needs 10" in got[0]["detail"]
    assert got[5]["verdict"] == "fail", "mark 6 reads the neighbours' mark 1 the same way"
    assert mc.mark1({**st, "mark_1_gate_v2": {**pre, "met": True}})


def test_s6_32_each_engine_run_carries_the_pre_declared_mark_1():
    m, _ = dr.load_fixture()
    from kaibot.engine.daily import DailyData, run_daily
    from kaibot.risk.profiles import load_profiles
    from kaibot.strategies import momentum as mom

    data = DailyData.from_market(m)
    run = run_daily(mom.VERSIONS["trend_momentum"], data, load_profiles()["aggressive"], 300, len(data.dates) - 1)
    st = dr.run_stats(run)
    assert st["mark_1_gate_v2"]["met"] is False and "calendar years" in st["mark_1_gate_v2"]["why"]
    assert not mc.mark1(st)
    assert np.isfinite(st["mark_1_gate_v2"]["numbers"]["total_return"])
