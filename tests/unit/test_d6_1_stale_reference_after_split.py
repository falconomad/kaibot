"""#1522 (audit 6, D6-1): after a split, the nightly incremental fetch must not leave a stale adjusted reference
that makes the live signals read the split as a one-day crash.

Story: AAA is downloaded in full on Thursday 10 Dec (raw bars and Alpaca's adjusted reference), extended
incrementally on Friday 11 Dec, splits 4-for-1 on Monday 14 Dec and is extended incrementally that night. The
corporate-actions table has the split. Before the fix the check called the key `mismatch` (split basis off on every
day before the split), so `adjusted(source="auto")` used the stale reference and showed 400, 400, 100.
Offline: a small fake vendor whose adjusted series is adjusted as of the request."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from kaibot.ingest import daily_bars as db
from kaibot.ingest import daily_check as dc
from kaibot.ingest import daily_store as ds
from kaibot.ingest import nyse_sessions as ns

START = date(2026, 9, 1)
DAYS = ns.sessions(START, date(2026, 12, 18))
SPLIT = date(2026, 12, 14)
R = 4.0


class Vendor:
    """Raw bars as traded (400 before the split, 100 from it); `all` adjusted as of the request (the split once
    the vendor's day has reached it)."""

    def __init__(self):
        self.upto, self.asked = date(2026, 12, 10), []

    def get(self, path, params=None):
        sym = path.split("/")[3]
        lo = date.fromisoformat(params["start"][:10])
        adj = params["adjustment"]
        self.asked.append((sym, adj, lo))
        out = []
        for i, d in enumerate(DAYS):
            if d < lo or d > self.upto:
                continue
            c = 400.0 + (i % 3) if d < SPLIT else (400.0 + (i % 3)) / R
            v = 1e6 if d < SPLIT else 1e6 * R
            if adj == "all" and self.upto >= SPLIT and d < SPLIT:
                c, v = c / R, v * R
            out.append({"t": f"{d.isoformat()}T05:00:00Z", "o": c, "h": c + 0.5, "l": c - 0.5, "c": c, "v": v,
                        "n": 1, "vw": c})
        return {"bars": out, "next_page_token": None}


def at(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 21, tzinfo=UTC) + timedelta(hours=5)  # 21:00 ET (EST)


def write_actions(root: Path) -> None:
    row = {n: None for n in db.ACTIONS_SCHEMA.names}
    row.update(key="AAA", symbol="AAA", type="forward_split", ex_date=SPLIT, ratio=R, special=False, foreign=False,
               dup=False)
    pq.write_table(pa.Table.from_pylist([row], schema=db.ACTIONS_SCHEMA), db.actions_path(root))


def stale_store(root: Path) -> Vendor:
    api = Vendor()
    for d in (date(2026, 12, 10), date(2026, 12, 11), SPLIT):
        api.upto = d
        db.fetch_key(api, db.Request("AAA"), root, START, at(d), incremental=True)
    write_actions(root)
    return api


def run_check(root: Path):
    store = ds.DailyStore(root)
    verdicts, steps = dc.check_adjustment(store)
    dc._save(verdicts, root / "check" / "adjustment.csv")
    dc._save(steps, root / "check" / "adjustment_steps.csv")
    return verdicts.set_index("key").loc["AAA"]


def signal_close(root: Path, source: str = "auto") -> np.ndarray:
    p = ds.DailyStore(root).panel(["AAA"], minute_share=None).adjusted("split", source=source)
    return p.c[-3:, 0]


def test_d6_1_the_incremental_split_night_leaves_a_reference_that_ends_before_the_split(tmp_path):
    root = tmp_path / "daily"
    stale_store(root)
    ref_last = max(pq.read_table(db.ref_path(root, "AAA")).column("date").to_pylist())
    assert ref_last < SPLIT  # the precondition of the finding
    assert db.stale_references(root) == {"AAA": SPLIT.isoformat()}


def test_d6_1_the_check_does_not_call_a_split_after_the_reference_end_a_mismatch(tmp_path):
    root = tmp_path / "daily"
    stale_store(root)
    v = run_check(root)
    assert v["verdict"] == "ok" and v["split_basis_days"] == 0
    assert "AAA" not in ds.DailyStore(root).flagged()
    closes = signal_close(root)
    assert np.all(np.abs(closes / closes[-1] - 1.0) < 0.02)  # no 75% "crash" on the split day


def test_d6_1_a_flagged_key_with_a_stale_reference_still_sees_the_split(tmp_path):
    """Defence in depth: a key flagged for another reason reads the reference; after its end the table's split
    is applied, not the reference's last factor carried forward."""
    root = tmp_path / "daily"
    stale_store(root)
    for source in ("reference", "auto"):
        if source == "auto":
            (root / "check").mkdir(parents=True, exist_ok=True)
            (root / "check" / "adjustment.csv").write_text("key,verdict,split_basis_days\nAAA,mismatch,0\n")
            assert "AAA" in ds.DailyStore(root).flagged()
        closes = signal_close(root, source)
        assert np.all(np.abs(closes / closes[-1] - 1.0) < 0.02), (source, closes)


def _fetch_daily_module():
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    sys.path.insert(0, str(scripts))
    spec = importlib.util.spec_from_file_location("fetch_daily_d61", scripts / "fetch_daily.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_d6_1_the_night_job_downloads_a_key_with_a_stale_reference_again_in_full(tmp_path):
    root = tmp_path / "daily"
    api = stale_store(root)
    fd = _fetch_daily_module()
    api.asked = []
    assert fd.refresh_stale_references(api, [db.Request("AAA")], root, START, at(SPLIT)) == 0
    assert [(a[1], a[2]) for a in api.asked] == [("raw", START), ("all", START)]
    assert db.stale_references(root) == {}
    ref = pq.read_table(db.ref_path(root, "AAA")).to_pydict()
    assert max(ref["date"]) == SPLIT and ref["c"][0] < 101  # on the new basis
    v = run_check(root)
    assert v["verdict"] == "ok" and v["split_basis_days"] == 0
    closes = signal_close(root)
    assert np.all(np.abs(closes / closes[-1] - 1.0) < 0.02)


def test_d6_1_nothing_is_asked_when_no_reference_is_stale(tmp_path):
    root = tmp_path / "daily"
    api = Vendor()
    db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 10)))
    write_actions(root)  # the split is after the raw bars' end: not shown yet
    fd = _fetch_daily_module()
    api.asked = []
    assert fd.refresh_stale_references(api, [db.Request("AAA")], root, START, at(date(2026, 12, 10))) == 0
    assert api.asked == []


def test_d6_1_the_night_job_runs_the_refresh_after_the_actions():
    src = (Path(__file__).resolve().parents[2] / "scripts" / "fetch_daily.py").read_text()
    assert src.index("db.sync_actions(") < src.index("and refresh_stale_references(api, reqs")
