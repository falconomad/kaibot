"""#1375: the held stocks' closes (split-adjusted) and 100-day average, from the daily store, for kaibot.daily_close
(migration 0076) and the stock sheet's chart. Checked on the fixture store against `DailyPanel.adjusted` and
`momentum.below_average`, the rule's own arithmetic."""

from __future__ import annotations

import importlib.util
import json
import shutil
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from kaibot.ingest import daily_close as dc
from kaibot.ingest.daily_store import DailyStore
from kaibot.strategies import momentum

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "daily_momentum"
THROUGH = date(2024, 2, 23)


def test_rows_match_the_rules_adjusted_close_and_average():
    res = dc.build(FIX, ["p26", "P22", "NOPE"], through=THROUGH)  # P26: 4-for-1 on 2023-07-17; P22: 3-for-2
    assert res.written == ["P22", "P26", "SPY"] and res.missing == ["NOPE"]
    by = {}
    for r in res.rows:
        by.setdefault(r["symbol"], []).append(r)
    assert {k: len(v) for k, v in by.items()} == {"P22": dc.ROWS, "P26": dc.ROWS, "SPY": dc.ROWS}
    assert {r["adjusted_as_of"] for r in res.rows} == {"2024-02-23"}
    # the session calendar is the market's (SPY and the other keys): a session P26 lacks is a gap in its window
    raw = DailyStore(FIX).panel(["P22", "P26", "SPY"], minute_share=None)
    adj = raw.adjusted("split", as_of=THROUGH, source="auto")
    j = raw.col("P26")
    gaps = 0
    for r in by["P26"]:
        i = raw.index_upto(r["session"])
        assert str(raw.dates[i]) == r["session"]
        assert r["close"] == pytest.approx(adj.c[i, j], abs=1e-4)
        assert r["raw_close"] == pytest.approx(raw.c[i, j], abs=1e-4)
        w = adj.c[i - momentum.SMA_STOCK + 1:i + 1, j:j + 1]
        if np.isfinite(w).all():
            assert r["sma100"] == pytest.approx(float(w.mean()), abs=1e-4)
            # the rule's test reads the same average: below it exactly when the close is under sma100
            assert bool(momentum.below_average(w)[0]) == (adj.c[i, j] < w.mean())
        else:  # a missing close inside the window: no average, as the rule has none
            assert r["sma100"] is None
            gaps += 1
    assert 0 < gaps < dc.ROWS  # the fixture's P26 lacks one session
    # before the split the adjusted close is a quarter of the raw one; after it they are equal
    pre = [r for r in by["P26"] if r["session"] < "2023-07-17"]
    post = [r for r in by["P26"] if r["session"] >= "2023-07-17"]
    assert pre and all(r["close"] == pytest.approx(r["raw_close"] / 4, abs=1e-3) for r in pre)
    assert all(r["close"] == r["raw_close"] for r in post)
    # no cash dividend in the close: SPY's adjusted close equals its raw close
    assert all(r["close"] == r["raw_close"] for r in by["SPY"])


def _as(store: Path, old: str, new: str) -> None:
    """The fixture stock `old` under the store key `new`: its bars, its reference and its corporate actions."""
    for d in ("bars", "reference"):
        p = store / d / f"symbol={old}.parquet"
        if p.is_file():
            shutil.copy(p, store / d / f"symbol={new}.parquet")
    p = store / "corporate_actions.parquet"
    a = pd.read_parquet(p)
    pd.concat([a, a[a["key"] == old].assign(key=new)]).to_parquet(p)


def test_a_member_stored_as_ticker_at_date_gets_its_chart_under_its_ticker(tmp_path):
    """R2-QUANT-5: AJG (an index member) is in the store as AJG@2024-01-05; the ledger and the chart say AJG."""
    store = tmp_path / "daily"
    shutil.copytree(FIX, store)
    want = [{**r, "symbol": "AJG"} for r in dc.build(FIX, ["P26"], through=THROUGH).rows if r["symbol"] == "P26"]
    _as(store, "P26", "AJG@2024-01-05")
    res = dc.build(store, ["AJG"], through=THROUGH)
    assert res.written == ["AJG", "SPY"] and res.missing == []
    assert [r for r in res.rows if r["symbol"] == "AJG"] == want
    assert {r["symbol"] for r in res.rows} == {"AJG", "SPY"}  # never a store key in the database


def test_another_companys_file_of_the_same_ticker_is_never_the_chart(tmp_path):
    """A file named AJG that is not the member's key (an earlier user of the ticker) is never read."""
    store = tmp_path / "daily"
    shutil.copytree(FIX, store)
    _as(store, "P22", "AJG")
    res = dc.build(store, ["AJG"], through=THROUGH)
    assert res.written == ["SPY"] and res.missing == ["AJG"]
    _as(store, "P26", "AJG@2024-01-05")
    raw = {r["session"]: r["raw_close"] for r in dc.build(FIX, ["P26"], through=THROUGH).rows if r["symbol"] == "P26"}
    got = {r["session"]: r["raw_close"] for r in dc.build(store, ["AJG"], through=THROUGH).rows if r["symbol"] == "AJG"}
    assert got == raw


def test_a_renamed_company_is_found_by_the_ticker_it_has_now(tmp_path):
    """META was FB: the key asked under the old ticker holds the company's bars, the ledger holds META."""
    store = tmp_path / "daily"
    shutil.copytree(FIX, store)
    _as(store, "P26", "FB@2022-01-05")
    res = dc.build(store, ["META", "FB"], through=THROUGH)
    assert res.written == ["META", "SPY"] and res.missing == ["FB"]


def test_nothing_after_the_marker_point_in_time(tmp_path):
    early = date(2023, 12, 29)
    res = dc.build(FIX, ["P26"], through=early)
    assert max(r["session"] for r in res.rows) == "2023-12-29"
    assert {r["adjusted_as_of"] for r in res.rows} == {"2023-12-29"}
    # the marker decides when no date is given; no marker: nothing at all
    store = tmp_path / "daily"
    shutil.copytree(FIX, store)
    assert dc.build(store, ["P26"]).rows == [] and "fetch-complete" in dc.build(store, ["P26"]).reason
    (store / "fetch_complete.json").write_text(json.dumps({"through": "2024-01-31"}))
    assert max(r["session"] for r in dc.build(store, ["P26"]).rows) == "2024-01-31"


def test_sma_needs_a_full_window():
    c = np.arange(1.0, 151.0)
    s = dc.sma(c)
    assert np.isnan(s[98]) and s[99] == pytest.approx(50.5) and s[149] == pytest.approx(100.5)
    c[120] = np.nan
    s = dc.sma(c)
    assert np.isnan(s[120]) and np.isnan(s[149]) and np.isfinite(s[119])


def _script():
    spec = importlib.util.spec_from_file_location("fetch_daily_close", ROOT / "scripts" / "fetch_daily_close.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeStore:
    def __init__(self, targets=("P26",), fail=None):
        self.targets, self.fail, self.upserts = list(targets), fail, []

    def rpc(self, fn, args):
        if self.fail:
            raise RuntimeError(self.fail)
        assert fn == "daily_close_targets"
        return self.targets

    def upsert(self, table, rows, on_conflict):
        self.upserts.append((table, len(rows), on_conflict))


def test_the_night_step_writes_and_tolerates_a_missing_migration(tmp_path):
    mod = _script()
    data = tmp_path / "data"
    shutil.copytree(FIX, data / "daily")
    (data / "daily" / "fetch_complete.json").write_text(json.dumps({"through": "2024-02-23"}))
    s, said = FakeStore(), []
    assert mod.run(s, data, log=said.append) == 0
    assert s.upserts == [("daily_close", 2 * dc.ROWS, "symbol,session")]
    assert "400 rows for 2 symbols through 2024-02-23" in said[-1]
    dry = FakeStore()
    assert mod.run(dry, data, dry_run=True, log=said.append) == 0 and dry.upserts == []
    gone = FakeStore(fail='POST rpc/daily_close_targets -> 404: {"code":"PGRST202"}')
    assert mod.run(gone, data, log=said.append) == 3 and "0076 not applied" in said[-1]
    down = FakeStore(fail="timed out")
    assert mod.run(down, data, log=said.append) == 1


def test_fetch_daily_runs_the_step_without_changing_its_exit_code():
    sh = (ROOT / "scripts" / "fetch_daily.sh").read_text()
    i = sh.index("scripts/fetch_daily_close.py --data data")
    assert sh[i:].splitlines()[0].endswith("|| true") and i < sh.rindex('exit "$rc"')
