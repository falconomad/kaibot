"""#1269 D4-10 (audit 4): the night's fetch asks only for the last sessions of a key and downloads it in full weekly.

- `--incremental`: a key fully downloaded less than FULL_EVERY ago is asked from its RECENT_SESSIONS-th last stored
  session on (one request, no adjusted reference); the overlap is compared with the stored bars (#1236: a changed
  value is a revision row) and the new sessions are appended; the file equals what a full download gives.
- A key older than FULL_EVERY, a joined file or a file of another start is downloaded in full (with the reference).
- An answer lacking a stored session of the overlap is refused (`shorter`), the file kept.
Offline: a small fake vendor."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pyarrow.parquet as pq

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions as ns

START = date(2026, 9, 1)
DAYS = ns.sessions(START, date(2026, 12, 18))


class Vendor:
    def __init__(self):
        self.upto, self.revise, self.drop, self.asked = date(2026, 12, 10), {}, set(), []

    def get(self, path, params=None):
        sym = path.split("/")[3]
        lo = date.fromisoformat(params["start"][:10])
        self.asked.append((sym, params["adjustment"], lo))
        out = []
        for i, d in enumerate(DAYS):
            if d < lo or d > self.upto or d in self.drop:
                continue
            c = self.revise.get(d, 100.0 + i)
            out.append({"t": f"{d.isoformat()}T05:00:00Z", "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 1e6, "n": 1,
                        "vw": c})
        return {"bars": out, "next_page_token": None}


def at(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 21, tzinfo=UTC) + timedelta(hours=5)  # 21:00 ET that day (EST)


def table(root):
    return pq.read_table(db.bars_path(root, "AAA")).to_pylist()


def test_the_next_night_asks_ten_sessions_and_appends(tmp_path):
    api, root = Vendor(), tmp_path / "daily"
    first = db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 10)), incremental=True)
    assert first.status == "fetched" and [a[1] for a in api.asked] == ["raw", "all"]  # no file yet: in full
    api.asked, api.upto = [], date(2026, 12, 11)
    api.revise = {date(2026, 12, 7): 1.0}  # inside the overlap
    out = db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 11)), incremental=True)
    stored = [d for d in DAYS if d <= date(2026, 12, 10)]
    assert out.status == "fetched" and out.requests == 1 and out.revised == 5
    assert api.asked == [("AAA", "raw", stored[-db.RECENT_SESSIONS])]
    full = Vendor()
    full.upto, full.revise = date(2026, 12, 11), {date(2026, 12, 7): 1.0}
    db.fetch_key(full, db.Request("AAA"), tmp_path / "full", START, at(date(2026, 12, 11)))
    assert table(root) == table(tmp_path / "full")  # the same file a full download gives
    meta = db.read_meta(db.bars_path(root, "AAA"))
    assert meta["last"] == "2026-12-11" and meta["incremental_from"] == stored[-db.RECENT_SESSIONS].isoformat()


def test_a_week_later_the_key_is_downloaded_in_full(tmp_path):
    api, root = Vendor(), tmp_path / "daily"
    db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 10)), incremental=True)
    api.asked, api.upto = [], date(2026, 12, 17)
    db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 17)), incremental=True)
    assert [(a[1], a[2]) for a in api.asked] == [("raw", START), ("all", START)]


def test_an_overlap_with_a_missing_session_is_refused(tmp_path):
    api, root = Vendor(), tmp_path / "daily"
    db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 10)), incremental=True)
    before = table(root)
    api.upto, api.drop = date(2026, 12, 11), {date(2026, 12, 8)}
    out = db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 11)), incremental=True)
    assert out.status == "shorter" and "2026-12-08" in out.reason and table(root) == before


def test_without_the_flag_every_fetch_is_full(tmp_path):
    api, root = Vendor(), tmp_path / "daily"
    db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 10)))
    api.asked, api.upto = [], date(2026, 12, 11)
    db.fetch_key(api, db.Request("AAA"), root, START, at(date(2026, 12, 11)))
    assert [(a[1], a[2]) for a in api.asked] == [("raw", START), ("all", START)]


def test_the_night_job_passes_the_flag():
    from pathlib import Path

    sh = (Path(__file__).resolve().parents[2] / "scripts" / "fetch_daily.sh").read_text()
    assert "--lock-held --incremental" in sh
