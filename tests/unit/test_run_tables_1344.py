"""R-12 follow-up (#1344): regime, attribution and capacity tables for scored runs. Reporting only: nothing judged."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from kaibot.evaluation import rescore_series
from kaibot.evaluation import run_tables as rt


def _days(n: int, start: str = "2018-01-02") -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=n)


# ---------------------------------------------------------------- regimes are known at the prior close


def test_the_trend_label_uses_closes_before_the_session_only():
    idx = _days(30)
    close = pd.Series(np.linspace(100, 130, 30), index=idx)
    lab = rt.regimes(idx, spy_close=close, window=10)
    assert lab["trend"].iloc[:10].isna().all(), "fewer than `window` prior closes: unknown"
    assert (lab["trend"].iloc[10:] == "up").all()
    # a crash on session 20 does not change the label of session 20 (known at the close of session 19)
    crashed = close.copy()
    crashed.iloc[20] = 1.0
    lab2 = rt.regimes(idx, spy_close=crashed, window=10)
    assert lab2["trend"].iloc[20] == "up" and lab2["trend"].iloc[21] == "down"


def test_the_vix_label_uses_the_last_value_before_the_session_and_a_fixed_line():
    idx = _days(6)
    vix = pd.Series([15.0, 25.0, 19.99, 20.0, 40.0, 10.0], index=idx)
    lab = rt.regimes(idx, vix=vix)
    assert lab["vix"].tolist()[0] is None or pd.isna(lab["vix"].iloc[0])
    assert lab["vix"].tolist()[1:] == ["low", "high", "low", "high", "high"]
    assert rt.VIX_HIGH == 20.0
    assert lab["trend"].isna().all(), "no SPY closes: trend unknown"


def test_regimes_from_spy_returns_when_no_close_is_given():
    idx = _days(15)
    spy = pd.Series(0.01, index=idx)
    lab = rt.regimes(idx, spy_returns=spy, window=5)
    assert (lab["trend"].iloc[6:] == "up").all()


# ---------------------------------------------------------------- the regime table


def test_max_drawdown_of_daily_returns():
    assert rt.max_drawdown(pd.Series([0.1, -0.5, 0.2])) == pytest.approx(0.5)
    assert rt.max_drawdown(pd.Series([0.01, 0.02])) == 0.0
    assert rt.max_drawdown(pd.Series([], dtype=float)) == 0.0


def test_regime_table_splits_sessions_and_reports_active_return_and_drawdown():
    idx = _days(8)
    net = pd.Series([0.01, -0.02, 0.01, 0.0, 0.02, -0.01, 0.0, 0.01], index=idx)
    spy = pd.Series([0.005, -0.01, 0.0, 0.0, 0.01, 0.0, -0.01, 0.0], index=idx)
    labels = pd.DataFrame({"trend": ["up", "up", "down", "down", None, "up", "down", "up"],
                           "vix": ["low", "high", "high", "low", "low", None, "high", "low"]}, index=idx)
    rows = {r["regime"]: r for r in rt.regime_table(net, spy, labels)}
    assert rows["all"]["sessions"] == 8 and rows["all"]["share"] == 1.0
    assert rows["trend up"]["sessions"] == 4 and rows["trend down"]["sessions"] == 3
    assert rows["trend unknown"]["sessions"] == 1
    assert rows["VIX high"]["sessions"] == 3 and rows["VIX low"]["sessions"] == 4
    assert rows["trend up, VIX low"]["sessions"] == 2
    up = [0, 1, 5, 7]
    act = (net - spy).iloc[up]
    assert rows["trend up"]["active_annualised"] == pytest.approx(act.mean() * 252)
    assert rows["trend up"]["net_annualised"] == pytest.approx(net.iloc[up].mean() * 252)
    assert rows["trend up"]["max_drawdown"] == pytest.approx(rt.max_drawdown(net.iloc[up]))
    rel = (1 + net.iloc[up]).cumprod() / (1 + spy.iloc[up]).cumprod()
    assert rows["trend up"]["active_drawdown"] == pytest.approx(float((1 - rel / rel.cummax()).max()))
    # a regime with no session is still listed, empty
    assert all(r["sessions"] >= 0 for r in rows.values())
    assert sum(rows[k]["sessions"] for k in ("trend up", "trend down", "trend unknown")) == 8


def test_regime_table_needs_matching_sessions():
    idx = _days(5)
    with pytest.raises(ValueError):
        rt.regime_table(pd.Series(0.0, index=idx), pd.Series(0.0, index=_days(5, "2019-01-01")),
                        pd.DataFrame({"trend": [None] * 5, "vix": [None] * 5}, index=idx))


# ---------------------------------------------------------------- attribution: the factor split of the active return


def _factors(n: int, seed: int = 3) -> tuple[pd.DatetimeIndex, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    idx = _days(n)
    f = pd.DataFrame({"market": rng.normal(0.0004, 0.01, n), "size": rng.normal(0.0, 0.005, n),
                      "sector XLK": rng.normal(0.0002, 0.006, n)}, index=idx)
    return idx, f


def test_attribution_recovers_loadings():
    idx, f = _factors(2000)
    noise = np.random.default_rng(9).normal(0, 0.002, len(idx))
    net = 0.0001 + 0.8 * f["market"] + 0.3 * f["size"] - 0.2 * f["sector XLK"] + noise
    a = rt.attribution(net, f)
    by = {x["factor"]: x for x in a["loadings"]}
    assert by["market"]["loading"] == pytest.approx(0.8, abs=0.02)
    assert by["size"]["loading"] == pytest.approx(0.3, abs=0.03)
    assert by["sector XLK"]["loading"] == pytest.approx(-0.2, abs=0.03)
    assert a["beta"] == by["market"]["loading"]
    assert a["sessions"] == 2000 and 0.9 < a["r2"] <= 1.0
    assert a["alpha_annualised"] == pytest.approx(0.0252, abs=0.02)
    assert math.isfinite(a["alpha_t"])


def test_the_split_adds_up_to_the_active_return_exactly():
    idx, f = _factors(500, seed=5)
    net = pd.Series(np.random.default_rng(1).normal(0.0005, 0.012, len(idx)), index=idx)
    a = rt.attribution(net, f)
    parts = a["split"]
    total = sum(p["annualised"] for p in parts)
    assert total == pytest.approx(a["active_annualised"], rel=1e-9, abs=1e-12)
    assert a["active_annualised"] == pytest.approx(float((net - f["market"]).mean() * 252))
    names = [p["part"] for p in parts]
    assert names[0] == "market (beta - 1)" and names[-1] == "alpha (unexplained)"


def test_attribution_needs_a_market_column_and_enough_sessions():
    idx, f = _factors(50)
    with pytest.raises(ValueError):
        rt.attribution(pd.Series(0.0, index=idx), f.drop(columns="market"))
    with pytest.raises(ValueError):
        rt.attribution(pd.Series(0.0, index=idx[:5]), f.iloc[:5])


def test_factor_returns_are_spreads_over_spy():
    idx = _days(4)
    spy = pd.Series([0.01, 0.0, -0.01, 0.02], index=idx)
    iwm = pd.Series([0.02, 0.0, -0.02, 0.01], index=idx)
    xlk = pd.Series([0.0, 0.01, 0.0, 0.02], index=idx)
    f = rt.factor_returns(spy, size=iwm, sectors={"XLK": xlk})
    assert list(f.columns) == ["market", "size", "sector XLK"]
    assert f["size"].tolist() == pytest.approx([0.01, 0.0, -0.01, -0.01])
    assert f["sector XLK"].tolist() == pytest.approx([-0.01, 0.01, 0.01, 0.0])


# ---------------------------------------------------------------- capacity: traded dollars against the name's volume


def test_adv_is_the_mean_dollar_volume_of_the_sessions_before_the_trade():
    idx = _days(25)
    bars = pd.DataFrame({"c": 10.0, "v": 1000.0}, index=idx)
    bars.iloc[22, bars.columns.get_loc("v")] = 1e9  # the trade's own session: not seen
    adv = rt.adv_before(bars, [idx[22]], window=20)
    assert adv.iloc[0] == pytest.approx(10_000.0)
    assert math.isnan(rt.adv_before(bars, [idx[5]], window=20).iloc[0]), "fewer than `window` sessions: unknown"


def test_capacity_shares_at_the_pot_and_at_ten_times():
    idx = _days(30)
    trades = pd.DataFrame({"date": [idx[25], idx[26], idx[27]], "symbol": ["AAA", "AAA", "BBB"],
                           "notional": [1_000.0, -5_000.0, 200.0]})
    bars = {"AAA": pd.DataFrame({"c": 10.0, "v": 10_000.0}, index=idx),  # ADV $100k
            "BBB": pd.DataFrame({"c": 1.0, "v": 1_000.0}, index=idx)}  # ADV $1k
    cap = rt.capacity(trades, bars, pot=100_000.0, scales=(1, 10), window=20)
    names = {r["symbol"]: r for r in cap["names"]}
    assert names["AAA"]["trades"] == 2
    assert names["AAA"]["max_share"]["1x"] == pytest.approx(0.05)
    assert names["AAA"]["max_share"]["10x"] == pytest.approx(0.5)
    assert names["AAA"]["median_share"]["1x"] == pytest.approx(0.03)
    assert names["BBB"]["max_share"]["1x"] == pytest.approx(0.2)
    s = cap["summary"]
    assert s["trades"] == 3 and s["pot"] == 100_000.0
    assert s["above"]["1x"]["0.01"] == 3 and s["above"]["1x"]["0.1"] == 1
    assert s["above"]["10x"]["0.1"] == 3
    assert cap["names"][0]["symbol"] == "BBB", "worst name first"
    assert "informational" in cap["note"]


def test_capacity_counts_trades_without_volume_history():
    idx = _days(30)
    trades = pd.DataFrame({"date": [idx[25], idx[3]], "symbol": ["AAA", "AAA"], "notional": [1.0, 1.0]})
    cap = rt.capacity(trades, {"AAA": pd.DataFrame({"c": 1.0, "v": 1.0}, index=idx)}, pot=1.0)
    assert cap["summary"]["trades"] == 2 and cap["summary"]["without_volume"] == 1
    cap = rt.capacity(trades, {}, pot=1.0)
    assert cap["summary"]["without_volume"] == 2 and cap["names"] == []


# ---------------------------------------------------------------- the report for scored runs (committed series only)


def _table(tmp_path, rows):
    (tmp_path / "gate_v3_rescore.json").write_text(json.dumps({"window": ["2018-01-02", "2018-12-31"],
                                                               "rows": rows, "books": []}))


def test_the_report_reads_only_committed_series_and_cuts_at_the_window(tmp_path):
    idx = _days(300)
    rng = np.random.default_rng(2)
    df = pd.DataFrame({"net": rng.normal(0.0005, 0.01, 300), "spy": rng.normal(0.0004, 0.01, 300),
                       "exposure": 0.9, "costs": 0.0, "exposure_intraday": np.nan}, index=idx)
    df.index.name = "date"
    entry = rescore_series.write(df, tmp_path / rescore_series.FOLDER)
    _table(tmp_path, [{"rule": "r1", "report": "a.json", "series": entry, "gate_v3": {"verdict": "fail"}},
                      {"rule": "r2", "report": "b.json", "series": None}])
    vix = pd.Series(25.0, index=_days(400))
    rep = rt.report(tmp_path, vix=vix, spy_close=None)
    assert rep["window"] == ["2018-01-02", "2018-12-31"]
    assert [r["rule"] for r in rep["runs"]] == ["r1"]
    assert rep["without_series"] == ["r2 (b.json)"]
    r1 = rep["runs"][0]
    assert r1["verdict"] == "fail"
    assert r1["sessions"] == len(idx[idx <= "2018-12-31"])
    assert {x["regime"] for x in r1["regimes"]} >= {"all", "trend up", "trend down", "VIX high", "VIX low"}
    assert r1["attribution"]["beta"] is not None
    md = rt.render(rep)
    assert "Regime" in md and "Attribution" in md and "Capacity" in md and "r1" in md
    assert "Nothing judged changes" in md


def test_the_report_refuses_a_tampered_series(tmp_path):
    idx = _days(30)
    df = pd.DataFrame({"net": 0.0, "spy": 0.0}, index=idx).rename_axis("date")
    entry = rescore_series.write(df, tmp_path / rescore_series.FOLDER)
    (tmp_path / rescore_series.FOLDER / entry["file"]).write_text("date,net,spy\n2018-01-02,1,0\n")
    _table(tmp_path, [{"rule": "r1", "report": "a.json", "series": entry}])
    rep = rt.report(tmp_path)
    assert rep["runs"] == [] and "does not match" in rep["problems"][0]


def test_no_hold_out_session_reaches_a_table():
    idx = _days(10, "2024-12-24")
    s = pd.Series(1.0, index=idx)
    cut = rt.cut(s, "2024-12-31")
    assert cut.index.max() <= pd.Timestamp("2024-12-31") and len(cut) == 6
