"""D4-8 (#1269): the read-only count of special cash dividends before the amendment is decided (written before the
code). Rows come from the store's corporate-actions table (special = true, repeats skipped); the size is cash / P,
P the payer's last raw close before the ex-date; rows at or above 2% are value kept in the signals only (the draft's
item 1); the count compares the payer's decision inputs with and without that, and never runs a rule."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from daily_helpers import load_script
from test_core_pit import raw_market

from kaibot.ingest import special_dividends as sd
from kaibot.ingest.daily_store import DailyStore
from kaibot.replay import multiday_core as mc

EX = 430
ck = load_script("check_special_dividends")


def paid(panel, sym: str, frac: float) -> float:
    """The payer's raw prices fall by `frac` of the close before EX from EX on; returns the cash per share."""
    j = panel.col(sym)
    cash = float(panel.c[EX - 1, j]) * frac
    for a in (panel.o, panel.h, panel.l, panel.c):
        a[EX:, j] -= cash
    return cash


def table(rows) -> pd.DataFrame:
    return pd.DataFrame([{"key": k, "type": t, "ex_date": d, "cash": c, "special": s, "dup": dup}
                         for k, t, d, c, s, dup in rows])


def build(panel):
    return mc.Market.from_panel(panel, [s for s in panel.symbols if s != "SPY"], "SPY")


def test_rows_sizes_and_the_floor():
    panel, _ = raw_market()
    d = str(panel.dates[EX])
    big = paid(panel, "P20", 0.20)
    acts = table([("P20", "cash_dividend", d, big, True, False),
                  ("P20", "cash_dividend", d, big, True, True),  # a repeat: skipped
                  ("P05", "cash_dividend", d, float(panel.c[EX - 1, panel.col("P05")]) * 0.01, True, False),
                  ("P06", "cash_dividend", d, 1.0, False, False),  # regular: not counted
                  ("P07", "cash_dividend", d, 1e6, True, False),  # larger than the price: bad
                  ("P08", "forward_split", d, None, False, False)])
    rows = {r["key"]: r for r in sd.special_rows(acts, panel)}
    assert set(rows) == {"P20", "P05", "P07"}
    assert rows["P20"]["applied"] and rows["P20"]["pct"] == pytest.approx(0.20, rel=1e-6)
    assert rows["P20"]["row"] == EX
    assert not rows["P05"]["applied"] and rows["P05"]["reason"].startswith("below")
    assert not rows["P07"]["applied"] and rows["P07"]["reason"].startswith("bad")


def test_the_special_view_moves_only_the_payers_signal_prices_before_the_ex_date():
    panel, _ = raw_market()
    j = panel.col("P20")
    cash = paid(panel, "P20", 0.20)
    rows = sd.special_rows(table([("P20", "cash_dividend", str(panel.dates[EX]), cash, True, False)]), panel)
    f = sd.special_factor(panel.c.shape, rows, panel._col)
    base, alt = build(panel), build(sd.with_specials(panel, f))
    np.testing.assert_allclose(alt.sig.c[:EX, j], base.sig.c[:EX, j] * 0.8)
    np.testing.assert_array_equal(alt.sig.c[EX:, j], base.sig.c[EX:, j])
    others = [k for k in range(panel.c.shape[1]) if k != j]
    np.testing.assert_array_equal(alt.sig.c[:, others], base.sig.c[:, others])
    np.testing.assert_array_equal(alt.raw.c, base.raw.c)  # market side (orders, costs, dividends) untouched
    np.testing.assert_array_equal(alt.actions[1], base.actions[1])
    assert base.sig.c[EX, j] / base.sig.c[EX - 1, j] < 0.85  # today: a 20% fall
    assert alt.sig.c[EX, j] / alt.sig.c[EX - 1, j] > 0.9  # value kept


def test_a_large_special_changes_decision_inputs_and_is_counted():
    panel, _ = raw_market()
    cash = paid(panel, "P20", 0.20)
    acts = table([("P20", "cash_dividend", str(panel.dates[EX]), cash, True, False)])
    rep = ck.count(panel, acts, build)
    assert rep["special_rows"] == 1 and rep["at_or_above_floor"] == 1
    (ch,) = rep["changes"]
    tm = ch["trend_momentum"]
    assert tm["sessions"] > 0 and tm["by_input"].get("move_lockout", 0) > 0  # a 20% fall locked it out
    assert tm["first"] >= str(panel.dates[EX - 1])
    assert rep["rows_that_changed_a_decision_input"]["trend_momentum"] == 1
    assert "no rule run" in rep["read"]


def test_without_special_rows_nothing_changes():
    panel, _ = raw_market()
    acts = table([("P06", "cash_dividend", str(panel.dates[EX]), 1.0, False, False)])
    rep = ck.count(panel, acts, build)
    assert rep["special_rows"] == 0 and rep["changes"] == []
    assert rep["decision_sessions_changed"] == {"trend_momentum": 0, "mom_12_1_band": 0}
    assert ck.count(panel, None, build)["special_rows"] == 0


def test_the_panel_patch_is_undone():
    orig = DailyStore.panel
    with pytest.raises(RuntimeError), sd.patched_panel(lambda p: p):
        assert DailyStore.panel is not orig
        raise RuntimeError
    assert DailyStore.panel is orig


def test_the_store_run_builds_both_views_through_the_research_loader(tmp_path, monkeypatch):
    from kaibot.engine import daily_report as dr

    panel, _ = raw_market()
    cash = paid(panel, "P20", 0.20)
    acts = table([("P20", "cash_dividend", str(panel.dates[EX]), cash, True, False)])
    monkeypatch.setattr(DailyStore, "__init__", lambda self, root: None)
    monkeypatch.setattr(DailyStore, "actions", lambda self, *a, **kw: acts)
    monkeypatch.setattr(DailyStore, "panel", lambda self, *a, **kw: panel)
    modes = []

    def load_store(data, uni, mode, start, end, **kw):
        modes.append(mode)
        return build(DailyStore(data).panel()), {}

    monkeypatch.setattr(dr, "load_store", load_store)
    rep = ck.run_store(tmp_path, tmp_path / "u.yaml", "2016-01-01", "2026-12-15")
    assert modes == ["pit", "pit"]
    assert rep["at_or_above_floor"] == 1 and rep["changes"][0]["trend_momentum"]["sessions"] > 0
    assert rep == ck.count(panel, acts, build)


def test_the_command_is_held_to_the_research_years(tmp_path, monkeypatch):
    """The hold-out guard sees every run (the real guard is tested in test_holdout); the default --end is the last
    research date."""
    from kaibot.evaluation import holdout

    seen = []

    def enforce(**kw):
        seen.append(kw)
        raise SystemExit("hold-out: refused")

    monkeypatch.setattr(holdout, "enforce", enforce)
    with pytest.raises(SystemExit, match="hold-out"):
        ck.main(["--data", str(tmp_path)])
    assert seen[0]["end"] == str(holdout.load().research_end) and seen[0]["opening"] is None
