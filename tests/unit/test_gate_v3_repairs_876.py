"""M26 ticket 12.7 (#876; audit 3 S-6, S-7, S-8, S-11, S-12, S-17): gate repairs, decision 18 section 12.

Done when: the re-score prints each book's figures at blocks of 20, 60 and 120 sessions; the engine-path intraday
row shows its intraday exposure and no S4 pass (or unknown without the column); a run without the 15:50 fill reads
"provisional"."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import results

sys.path.insert(0, str(ROOT / "tests" / "unit"))
sys.path.insert(0, str(ROOT / "scripts"))
import gate_v3_rescore as rescore  # noqa: E402
import spy_engine  # noqa: E402
from test_gate_v3 import FINAL, GATE, IDX, judge, sleeve  # noqa: E402
from test_gate_v3_1_books import entry, gate_with, reg, spy  # noqa: E402
from test_gate_v3_1_control_book import pairs  # noqa: E402

NO_FILL = {k: v for k, v in FINAL.items() if k != "fill"}


# ---------------------------------------------------------------- S-8: the fill a pass needs


def test_the_config_names_the_1550_fill_for_sleeves_and_books_and_decision_18_explains_it():
    assert GATE.cfg["sleeve"]["final_requires"]["fill"] == "at_1550"
    assert GATE.cfg["book"]["final_requires"]["fill"] == "at_1550"
    text = (ROOT / "docs" / "decisions" / "18_gate_v3_1.md").read_text()
    assert "## 12. M26 ticket 12.7 (#876)" in text and "`final_requires.fill: at_1550`" in text


def test_a_selection_run_without_the_1550_fill_is_provisional():
    rep = judge(source=NO_FILL)
    assert rep["verdict"] == "provisional"
    assert any("fill is 'not stated', a pass needs 'at_1550'" in r for r in rep["provisional_reasons"])
    close = judge(source={**FINAL, "fill": "close"})
    assert close["verdict"] == "provisional"
    assert judge()["verdict"] != "provisional" or not any("fill" in r for r in judge()["provisional_reasons"])


def test_a_timing_sleeve_is_not_held_to_the_near_close_fill():
    assert "fill" not in g3.final_requires(GATE, "sleeve", "timing")
    assert g3.final_requires(GATE, "sleeve", "selection")["fill"] == "at_1550"
    assert g3.final_requires(GATE, "book")["fill"] == "at_1550"


def test_holm_needs_the_fill_too():
    c = {"percentile": 99.95, "runs": 2000, "matched": True, "p_value": 1 / 2001, "pool": "candidate_pool"}
    _, why = g3.holm_input(GATE, "trend_momentum", c, NO_FILL, 0)
    assert any("fill" in w and "at_1550" in w for w in why)
    _, why = g3.holm_input(GATE, "trend_momentum", c, FINAL, 0)
    assert not any("fill" in w for w in why)


def test_a_book_without_the_fill_is_provisional():
    s = spy(11)
    acc = g3.Account(0.6 * s + 0.0003, s, costs=pd.Series(0.00001, index=IDX), universe="point_in_time")
    gate = gate_with({"core_book": entry("core")})
    rep = g3.evaluate_book(gate, book="core_book", account=acc, sleeves={}, source=NO_FILL,
                           registry=reg({"core_book": 6}), first_run_at=datetime(2026, 11, 25, tzinfo=UTC),
                           as_of=datetime(2026, 12, 1, tzinfo=UTC), ran_budgets={})
    assert any("fill is 'not stated'" in r for r in rep["provisional_reasons"])


# ---------------------------------------------------------------- S-6: the block sensitivity (#709)


def test_each_book_prints_b2_at_blocks_20_60_120_and_the_judged_numbers_do_not_move():
    s = spy(11)
    acc = g3.Account(0.6 * s + 0.0003, s, costs=pd.Series(0.00001, index=IDX), universe="point_in_time")
    gate = gate_with({"core_book": entry("core")})
    kw = dict(book="core_book", account=acc, sleeves={}, source=FINAL, registry=reg({"core_book": 6}),
              first_run_at=datetime(2026, 11, 25, tzinfo=UTC), as_of=datetime(2026, 12, 1, tzinfo=UTC))
    plain = g3.evaluate_book(gate, **kw)
    rep = g3.evaluate_book(gate, **kw, blocks=True)
    sens = rep["block_sensitivity"]
    assert set(k for k in sens if k.isdigit()) == {"20", "60", "120"}
    for b in ("20", "60", "120"):
        for k in ("se", "hurdle", "dsr", "cagr_vs_spy_points_interval", "max_drawdown_vs_spy_interval",
                  "total_return_vs_spy_points_interval", "bootstrap_share_beating_spy",
                  "bootstrap_share_shallower_drawdown"):
            assert sens[b][k] is not None, (b, k)
    ch = rep["marks"]["b2"]["numbers"]["chance"]
    assert sens["20"]["dsr"] == pytest.approx(ch["dsr"]) and sens["20"]["se"] == pytest.approx(ch["se"])
    assert sens["60"]["se"] != pytest.approx(sens["20"]["se"])  # another block resamples differently
    assert rep["verdict"] == plain["verdict"] and rep["marks"] == plain["marks"], "printed, never judged"
    assert plain["block_sensitivity"] is None


def test_each_sleeve_prints_s1_at_the_three_blocks():
    rep = judge(blocks=True)
    s1 = rep["block_sensitivity"]["s1"]
    assert set(s1) == {"20", "60", "120"}
    assert s1["20"]["interval"] == pytest.approx(rep["marks"]["s1"]["numbers"]["interval"])


def test_with_block_changes_only_the_block():
    g = g3.with_block(GATE, 120)
    assert g.cfg["bootstrap"]["mean_block_sessions"] == 120 and GATE.cfg["bootstrap"]["mean_block_sessions"] == 20
    assert {k: v for k, v in g.cfg["bootstrap"].items() if k != "mean_block_sessions"} == \
        {k: v for k, v in GATE.cfg["bootstrap"].items() if k != "mean_block_sessions"}


# ---------------------------------------------------------------- S-7: intraday fills on the engine path


def test_an_intraday_engine_run_without_its_intraday_exposure_is_unknown_not_a_pass():
    flat = sleeve(0.05, exposure=0.0, intraday_fills=True)  # flat at every close, as the intraday rules are
    rep = judge(flat, kind="timing")
    for k in ("s1", "s2", "s4"):
        assert rep["marks"][k]["met"] is None and "exposure_intraday" in rep["marks"][k]["why"]
    assert rep["verdict"] != "pass"
    # with the column the marks are scored again (against SPY at its time in the market, not cash)
    tw = sleeve(0.05, exposure=0.0, intraday_fills=True, intraday_exposure=pd.Series(0.13, index=IDX))
    rep = judge(tw, kind="timing")
    assert all(rep["marks"][k]["met"] is not None for k in ("s1", "s2", "s4"))
    assert rep["statistics"]["mean_exposure"] == pytest.approx(0.13, abs=0.01)


def test_spy_engine_writes_the_time_weighted_exposure_from_its_fills():
    t = lambda d, hh, mm: pd.Timestamp(f"{d} {hh:02d}:{mm:02d}", tz="America/New_York").tz_convert("UTC")  # noqa: E731
    daily = [{"date": "2024-01-02", "start": 100_000.0}, {"date": "2024-01-03", "start": 100_000.0},
             {"date": "2024-01-04", "start": 100_000.0}]
    fills = [  # 13% of equity from 10:30 to 15:30 on the 2nd; from 15:00 on the 3rd to the close of the 4th
        {"side": "buy", "t": t("2024-01-02", 10, 30), "price": 100.0, "qty": 130.0},
        {"side": "sell", "t": t("2024-01-02", 15, 30), "price": 100.0, "qty": 130.0},
        {"side": "buy", "t": t("2024-01-03", 15, 0), "price": 100.0, "qty": 130.0},
        {"side": "sell", "t": t("2024-01-04", 15, 59), "price": 100.0, "qty": 130.0, "venue": "close"}]
    e = spy_engine.intraday_exposure(fills, daily)
    assert e[0] == pytest.approx(0.13 * 300 / 390, abs=1e-6)
    assert e[1] == pytest.approx(0.13 * 60 / 390, abs=1e-6)
    assert e[2] == pytest.approx(0.13, abs=1e-6)


def test_the_rescore_marks_the_engine_spy_sets_as_intraday_fills():
    assert set(rescore.INTRADAY_ENGINE_SETS) == {"spy_engine", "spy_cost_rerun"}


# ---------------------------------------------------------------- S-11: B7's interval


def test_b7_prints_a_paired_bootstrap_interval_beside_the_median_and_judges_the_median():
    m = g3.b7(GATE, ["s"], pairs(0.02, 0.0))
    lo, hi = m["numbers"]["cagr_points_over_control_interval"]
    assert lo < hi and m["numbers"]["interval_offset"] == 0
    assert m["met"] is True  # judged on the median, as before
    assert "90% interval" in rescore._control_cell(m)


# ---------------------------------------------------------------- S-12: the tier's odds on its label


def test_the_evidence_label_carries_its_odds():
    assert "one time in three" in g3.EVIDENCE_ODDS and "not evidence of skill" in g3.EVIDENCE_ODDS


# ---------------------------------------------------------------- S-17: the row labels


def _near_close_report(tmp_path):
    tag = "near_close_1550_trend_momentum_balanced_pit_20261129T220939"
    (tmp_path / tag).mkdir()
    for lab in ("close_1x", "at_1550_1x", "close_2x", "at_1550_2x"):
        (tmp_path / tag / f"daily_{lab}.csv").write_text("date,start,pnl,exposure\n2024-01-02,100,1,0.8\n")
    rows = [{"label": f"{n}|{c:g}x", "spec": "trend_momentum", "execution": n, "cost": c}
            for n in ("close", "at_1550") for c in (1.0, 2.0)]
    rep = {"set": "near_close_1550", "run_at": "2026-11-29T22:09:39+00:00", "rule": "trend_momentum",
           "universe_mode": "point_in_time", "costs": "v2", "rows": rows}
    f = tmp_path / f"{tag}.json"
    f.write_text(json.dumps(rep))
    return f, rep


def test_the_1550_report_shows_one_row_per_fill_and_reads_simbroker(tmp_path):
    f, rep = _near_close_report(tmp_path)
    rows = results.rows(f, rep)
    base = {results.run_kind(r): r for r in rows if r.role == "base"}
    assert set(base) == {"near_close_1550, point_in_time, costs v2, fill close",
                         "near_close_1550, point_in_time, costs v2, fill at_1550"}
    assert all(r.meta["engine"] == "simbroker" for r in rows)
    src = rescore.source_of(base["near_close_1550, point_in_time, costs v2, fill at_1550"], "spy_total_return")
    assert src["fill"] == "at_1550" and src["engine"] == "simbroker"
    assert rescore.source_of(base["near_close_1550, point_in_time, costs v2, fill close"], None)["fill"] \
        == "close"


def test_the_cost_rerun_reads_simbroker_and_its_cost_model(tmp_path):
    rep = {"set": "spy_cost_rerun", "run_at": "2026-11-26T17:00:00+00:00", "bucket": {"bp": 0.2}}
    m = results._meta(tmp_path / "spy_cost_rerun_balanced_20261126T170000.json", rep)
    assert m["engine"] == "simbroker" and m["cost_model"] == "v2_index"


def test_walk_forward_experiments_are_scored_as_dip_reversal():
    row = results.Row("walkforward_balanced_wf_A_exp-control_20261126T160000.json", "walkforward", "control",
                      "control|default", "base", None, 1.0, None, None, {}, {"report_rule": "control"})
    assert rescore.gate_rule(GATE, row) == "dip_reversal" and GATE.family_of("dip_reversal")
    np.testing.assert_equal(GATE.family_of("control"), None)
