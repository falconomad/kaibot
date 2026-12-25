"""The two candidates of the first screen batch (docs/prereg/addenda/screen_2026_12_residual_quality.md), on
synthetic data only: the formulas by hand, no look-ahead, the coverage rule, the paired test, the whole command."""

from __future__ import annotations

import json
import math
import sys
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from test_screen import first_batch as _first_batch

from kaibot.data.fundamentals import Fundamentals
from kaibot.engine.config import ROOT
from kaibot.evaluation import screen as sc
from kaibot.evaluation import screen_signals as ss
from kaibot.ingest.sec_fundamentals import CIK_SCHEMA, SCHEMA

sys.path.insert(0, str(ROOT / "scripts"))
import screen_batch  # noqa: E402

first_batch = _first_batch  # the fixture: a ledger no batch has used yet

BATCH = ROOT / "docs" / "research" / "tier_one_screen" / "batches" / "2026_12_residual_quality.yaml"


def panel(n=300, m=16, seed=0, sectors=None, **kw) -> ss.Panel:
    """Column 0 is SPY; stocks 1..15 follow it, their sector and their own noise."""
    rng = np.random.default_rng(seed)
    spy = rng.normal(0.0004, 0.01, n)
    r = 0.9 * spy[:, None] + rng.normal(0, 0.012, (n, m))
    r[:, 0] = spy
    c = 100 * np.cumprod(1 + r, axis=0)
    ok = np.ones((n, m), dtype=bool)
    ok[:, 0] = False
    return ss.Panel(c, ok, 0, sectors or [None, *["XLK"] * 8, *["XLE"] * 4, *[None] * 3], **kw)


# ---------------------------------------------------------------- residual momentum


def test_the_residual_score_by_hand():
    """y = 0.001 + 2 x market + e with e = +-0.01 orthogonal to a constant and to the market: the regression must
    return exactly that, so the score is (sum over the first 6 of 0.001 + e) / sqrt(8 x 0.0001 / (8 - 2))."""
    mkt = np.array([0.01, 0.01, -0.01, -0.01, 0.01, 0.01, -0.01, -0.01])
    e = np.array([0.01, -0.01, 0.01, -0.01, 0.01, -0.01, 0.01, -0.01])
    got = ss.residual_score(0.001 + 2 * mkt + e, [mkt], skip=2)
    assert got == pytest.approx(6 * 0.001 / math.sqrt(8 * 1e-4 / 6))
    # e with a sum of 0.02 over the first six and -0.02 over the last two
    e = np.array([0.01, 0.01, 0.01, -0.01, 0.01, -0.01, -0.01, -0.01])
    mkt = np.array([0.01, -0.01, 0.01, 0.01, -0.01, -0.01, 0.01, -0.01])
    assert abs(e @ mkt) < 1e-15 and abs(e.sum()) < 1e-15 and abs(mkt.sum()) < 1e-15
    got = ss.residual_score(0.001 + 2 * mkt + e, [mkt], skip=2)
    assert got == pytest.approx((0.006 + 0.02) / math.sqrt(8 * 1e-4 / 6))


def test_the_score_is_not_last_months_reversal():
    """Subtracting the constant too would leave minus the errors of the last days: a stock with a steady drift of its
    own and one with none would then score the same. The drift must count."""
    rng = np.random.default_rng(3)
    mkt, e = rng.normal(0, 0.01, 252), rng.normal(0, 0.01, 252)
    flat, drift = ss.residual_score(mkt + e, [mkt], 21), ss.residual_score(mkt + e + 0.002, [mkt], 21)
    vol = math.sqrt(((e - np.polyval(np.polyfit(mkt, e, 1), mkt)) ** 2).sum() / 250)
    assert drift - flat == pytest.approx(231 * 0.002 / vol)
    assert math.isnan(ss.residual_score(2 * mkt, [mkt], 21))  # nothing of its own


def test_residual_momentum_leaves_the_stock_out_of_its_sector_and_falls_back_to_spy():
    p = panel()
    k = 280
    got = ss.residual_momentum(p, np.array([k]))
    r = p.c[1:] / p.c[:-1] - 1
    w = slice(k - 252, k)  # returns of rows k-251 .. k
    peers = r[w][:, 2:9].mean(axis=1)  # stock 1: the other seven XLK names
    x = np.column_stack([np.ones(252), r[w, 0], peers])
    b = np.linalg.solve(x.T @ x, x.T @ r[w, 1])
    e = r[w, 1] - x @ b
    assert got.score[0, 1] == pytest.approx((b[0] + e)[:231].sum() / math.sqrt(e @ e / 249))
    x = x[:, :2]  # stock 13 has no label and stock 9's sector has 3 others, fewer than 5: SPY only
    for j in (9, 13):
        b = np.linalg.solve(x.T @ x, x.T @ r[w, j])
        e = r[w, j] - x @ b
        assert got.score[0, j] == pytest.approx((b[0] + e)[:231].sum() / math.sqrt(e @ e / 250))
    assert got.counts["spy_only"] == 7 and got.counts["ranked"] == 15 and np.isnan(got.score[0, 0])


def test_a_peer_counts_only_from_the_day_after_it_passed_the_filter():
    p, q = panel(), panel()
    q.ok[:100, 2] = False  # not a member through row 99: its return at row 100 must not count, at 101 it does
    base = ss.residual_momentum(q, np.array([280])).score[0, 1]
    q.c[:100, 2] *= 5.0  # changes only the return of row 100
    assert ss.residual_momentum(q, np.array([280])).score[0, 1] == base
    assert ss.residual_momentum(p, np.array([280])).score[0, 1] != base


def test_no_look_ahead_and_no_score_without_a_full_window():
    p = panel()
    rows = np.array([251, 260, 280])
    p.gross_profitability = np.tile(np.linspace(0.1, 0.5, 16), (3, 1))
    res, qual = ss.residual_momentum(p, rows), ss.quality_momentum(p, rows)
    assert np.isnan(res.score[0]).all() and np.isfinite(res.score[1, 1:]).all()  # row 252 is the first
    p.c[281:] *= np.random.default_rng(9).uniform(0.2, 3, (19, 16))
    p.ok[281:] = False
    assert np.array_equal(ss.residual_momentum(p, rows).score, res.score, equal_nan=True)
    assert np.array_equal(ss.quality_momentum(p, rows).score, qual.score, equal_nan=True)
    p.c[260, 3] = np.nan  # one missing close in the window: not ranked at 280
    assert np.isnan(ss.residual_momentum(p, rows).score[2, 3])


# ---------------------------------------------------------------- quality with momentum


def test_quality_with_momentum_by_hand_financials_out_and_coverage():
    c = np.ones((260, 6))
    c[238] = [1, 1.1, 1.4, 1.2, 1.3, 1.5]  # row k - 21 with k = 259; row k - 252 = 7 is 1
    p = ss.Panel(c, np.ones((260, 6), dtype=bool), 0, [None, "XLK", "XLK", "XLE", "XLF", None],
                 np.array([[np.nan, 0.9, 0.1, 0.5, 0.8, np.nan]]))
    p.ok[:, 0] = False
    got = ss.quality_momentum(p, np.array([259]))
    # ranked: 1, 2, 3. momentum ranks 1/3, 3/3, 2/3; gross profit ranks 3/3, 1/3, 2/3: all scores 2/3
    assert got.score[0, 1:4] == pytest.approx([2 / 3, 2 / 3, 2 / 3])
    assert np.isnan(got.score[0, [0, 4, 5]]).all()
    assert got.against[0, 1:4] == pytest.approx([0.1, 0.4, 0.2]) and np.isnan(got.against[0, [0, 4, 5]]).all()
    assert got.coverage == pytest.approx(3 / 4)  # 5 has momentum and no gross profit; 4 is a financial
    assert got.counts["no_gross_profit"] == 1 and got.counts["financials_left_out"] == 1
    third = ss.quality_momentum(p, np.array([259]), weight=1 / 3)
    assert third.score[0, 1:4] == pytest.approx([2 / 9 + 1 / 3, 2 / 3 + 1 / 9, 2 / 3])


def fact(cik, metric, value, end, filed, start=None, n=1):
    days = (end - start).days + 1 if start else None
    return {"cik": cik, "metric": metric, "priority": 0, "taxonomy": "us-gaap", "concept": metric, "unit": "USD",
            "period_start": start, "period_end": end, "duration_days": days, "value": float(value),
            "accn": f"0000000000-20-{n:06d}", "form": "10-K", "fy": end.year, "fp": "FY", "filed": filed,
            "available_date": filed + pd.Timedelta(days=1).to_pytimedelta(),
            "first_seen_ts": datetime(2026, 11, 24, tzinfo=UTC)}


def store(root, facts, companies):
    (root / "facts").mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(facts, schema=SCHEMA), root / "facts" / "cik=all.parquet")
    pq.write_table(pa.Table.from_pylist(
        [{"company": c, "cik": k, "ticker": c, "valid_from": a, "valid_to": b, "how": "test", "verified": True}
         for c, k, a, b in companies], schema=CIK_SCHEMA), root / "ciks.parquet")
    return Fundamentals(root)


def test_gross_profitability_is_what_was_filed_by_that_day(tmp_path):
    y19, y20 = (date(2019, 1, 1), date(2019, 12, 31)), (date(2020, 1, 1), date(2020, 12, 31))
    f = store(tmp_path, [
        fact("1", "gross_profit", 30, y19[1], date(2020, 2, 20), y19[0]),
        fact("1", "total_assets", 100, y19[1], date(2020, 2, 20)),
        fact("1", "gross_profit", 40, y19[1], date(2020, 6, 1), y19[0], 2),  # restated in June
        fact("1", "gross_profit", 60, y20[1], date(2021, 2, 20), y20[0], 3),
        fact("1", "total_assets", 120, y20[1], date(2021, 2, 20), n=3),
        fact("1", "gross_profit", 99, date(2021, 3, 31), date(2021, 4, 20), date(2021, 1, 1), 4),  # a quarter
        fact("2", "gross_profit", 10, y19[1], date(2020, 2, 20), y19[0], 5),  # no assets
        fact("3", "gross_profit", 10, y19[1], date(2020, 2, 20), y19[0], 6),
        fact("3", "total_assets", 40, y19[1], date(2020, 2, 20), n=6)],
        [("A", "1", date(2016, 1, 1), None), ("B", "2", date(2016, 1, 1), None),
         ("C", "3", date(2016, 1, 1), date(2020, 4, 1))])
    days = [date(2020, 2, 20), date(2020, 2, 21), date(2020, 6, 2), date(2021, 2, 20), date(2021, 5, 3),
            date(2022, 7, 4), date(2022, 7, 5)]
    got = ss.gross_profitability(f, ["A", "B", "C", None], days)
    # the filing day itself is too early; the year ended 550 days before 4 Jul 2022 and 551 before the 5th
    assert got[:, 0] == pytest.approx([np.nan, 0.3, 0.4, 0.4, 0.5, 0.5, np.nan], nan_ok=True)
    assert np.isnan(got[:, 1]).all() and np.isnan(got[:, 3]).all()
    assert got[:, 2] == pytest.approx([np.nan, 0.25] + [np.nan] * 5, nan_ok=True)  # C left on 1 Apr 2020


def test_the_label_is_the_universe_files_then_the_table_by_company():
    got = ss.sector_labels(["AAA", "BB@2020-01-01", "CC", "DD", "XLK"], [0, 1, 2, 3], {"AAA": "XLK", "BB": "XLE"},
                           {"BB@2020-01-01": "BB", "CC": "CC", "DD": "DD"}, {"CC": "XLF", "XLK": "XLV"})
    assert got == ["XLK", "XLE", "XLF", None, None]


# ---------------------------------------------------------------- how the batch judges them

ST = {**sc.load_config()["statistic"], "charge_bp_a_side": 0}


def _judge(gain, own, coverage=0.9, **cand):
    """A market where the return follows the comparison by `own` and the candidate's extra part by `gain`."""
    rng = np.random.default_rng(5)
    base, extra, noise = (rng.normal(size=(60, 100)) for _ in range(3))
    scored = ss.Scored(base + extra, base, {}, coverage)
    fwd = own * base + gain * extra + noise
    months = [str(m) for m in pd.period_range("2018-01", periods=60, freq="M")]
    return screen_batch.judge({"name": "x", **cand}, scored, fwd, ST, months)


def test_a_paired_candidate_must_beat_its_comparison_and_be_above_zero_itself():
    good = _judge(0.6, 0.1, paired=True)
    assert good["p"] < 0.001 and good["gain"]["mean_ic"] > 0 and list(good["by_year"]) == [str(y) for y in
                                                                                             range(2018, 2023)]
    copy = _judge(0.0, 0.6, paired=True)  # momentum works, the extra part does not
    assert copy["own_p"] < 0.001 and copy["p"] == copy["gain"]["p"] > 0.9
    both_bad = _judge(0.05, -0.5, paired=True)  # better than a losing signal is not enough
    assert both_bad["gain"]["p"] < 0.05 and both_bad["p"] == both_bad["own_p"] > 0.9


def test_low_coverage_rejects_and_no_rank_ic_is_computed(monkeypatch):
    monkeypatch.setattr(sc, "rank_ics", lambda *a, **k: pytest.fail("a rank IC was computed"))
    got = _judge(0.6, 0.6, coverage=0.699, paired=True, min_coverage=0.70)
    assert got["p"] == 1.0 and got["mean_ic"] is None and "70%" in got["why"] and got["coverage"] == 0.699
    monkeypatch.undo()
    assert _judge(0.6, 0.6, coverage=0.70, paired=True, min_coverage=0.70)["p"] < 0.001


def test_the_committed_batch_is_the_pre_registered_one():
    b = yaml.safe_load(BATCH.read_text())
    text = (ROOT / "docs" / "prereg" / "addenda" / f"{b['prereg']}.md").read_text()
    assert b["id"] == "2026_12_residual_quality" and f"`{b['id']}`" in text
    assert [c["name"] for c in b["candidates"]] == ["screen_residual_mom_12_1", "screen_quality_mom_12_1"]
    res, qual = b["candidates"]
    assert res["params"] == {"window": 252, "skip": 21} and set(res) == {"name", "signal", "params"}
    assert qual["params"] == {"back": 252, "skip": 21, "weight": 0.5}
    assert qual["paired"] is True and qual["min_coverage"] == 0.70
    assert all(f"`{c['name']}`" in text for c in b["candidates"])
    assert (ss.MIN_PEERS, ss.STALE_DAYS, ss.FINANCIALS) == (5, 550, "XLF")


def _run(tmp_path):
    return screen_batch.main(["--batch", str(BATCH), "--fixture", "--data", str(tmp_path), "--out",
                              str(tmp_path / "o"), "--trials", str(tmp_path / "t.jsonl"), "--committed", "no"])


@pytest.mark.parametrize("known, covered", [(29, True), (12, False)])
def test_the_whole_batch_on_the_fixture_with_made_up_accounts(tmp_path, monkeypatch, first_batch, known, covered):
    real = sc.load_config
    monkeypatch.setattr(sc, "load_config", lambda: {**real(), "statistic": {**real()["statistic"], "min_stocks": 10}})
    facts, companies = [], []
    for i in range(known):
        k = str(i + 1)
        companies.append((f"P{i:02d}", k, date(2016, 1, 1), None))
        for y in range(2018, 2024):
            facts += [fact(k, "gross_profit", 10 + i, date(y, 12, 31), date(y + 1, 2, 20), date(y, 1, 1), y),
                      fact(k, "total_assets", 100, date(y, 12, 31), date(y + 1, 2, 20), n=y)]
    store(tmp_path / "fundamentals", facts, companies)
    rep = _run(tmp_path)
    res, qual = (rep["candidates"][k] for k in ("screen_residual_mom_12_1", "screen_quality_mom_12_1"))
    assert res["months"] >= 11 and res["counts"]["ranked"] > 200 and rep["level"] == pytest.approx(0.045)
    assert (qual["coverage"] >= 0.70) is covered and (qual["mean_ic"] is not None) is covered
    if not covered:
        assert qual["p"] == 1.0 and not qual["survives"] and "gain" not in qual
    rows = [json.loads(x) for x in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert [r["n_trials"] for r in rows] == [1, 1] and {r["variant"] for r in rows} == {"screen"}
    assert len(rows[0]["batch_prereg_sha256"]) == 64 and len(rep["fundamentals_sha256"]) == 64
    md = next((tmp_path / "o").glob("*.md")).read_text()
    assert "screen_quality_mom_12_1" in md and rep["ledger_line"] in md
    with pytest.raises(SystemExit, match="a batch runs once"):
        _run(tmp_path)


def test_the_batch_refuses_an_unregistered_or_uncommitted_plan(tmp_path):
    b = yaml.safe_load(BATCH.read_text())
    with pytest.raises(SystemExit, match="is missing"):
        screen_batch.prereg_sha({**b, "prereg": "not_there"}, True)
    assert screen_batch.prereg_sha({}, True) is None
    f = tmp_path / "bad.yaml"
    b["candidates"][0]["paired"] = True
    f.write_text(yaml.safe_dump(b))
    with pytest.raises(SystemExit, match="no comparison"):
        screen_batch.main(["--batch", str(f), "--fixture", "--data", str(tmp_path), "--trials", "", "--committed",
                           "no"])
