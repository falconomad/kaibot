"""#1236 (audit 4, D4-2): a vendor revision of a past bar is recorded, not silently overwritten; the action table
keeps a dated copy when it changes; the store has a content fingerprint a decision can carry.

- `fetch_key` compares the overlapping sessions of the stored file and the new answer before replacing it; each
  changed value goes to `daily/revisions.csv` (key, date, field, old, new, seen_at). The bar keeps its original
  `available_ts` (when it was first known); the revision row says when it changed.
- `scripts/fetch_daily.download` writes `daily/check/revisions.json` for the run (count, keys, verdict) and prints a
  WARNING line above REVISION_ALARM changed values.
- `sync_actions` keeps the previous table under `daily/actions_history/` when the new one differs in content.
- `store_fingerprint` is one sha256 over the bars' content, the action table's content, keys.csv and the membership
  files: the same data gives the same value whatever the fetch times, a changed bar gives another.
Offline: a small fake vendor."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta

from daily_helpers import load_script

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions as ns

START = "2026-09-01"
K = date(2026, 12, 10)
NOW = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)  # 21:00 ET on Thu 10 Dec
DAYS = ns.sessions(date(2026, 9, 1), date(2026, 12, 11))


class Vendor:
    def __init__(self):
        self.revise: dict[tuple[str, date], float] = {}
        self.actions: list[dict] = []
        self.upto = K

    def get(self, path, params=None):
        if path.startswith("/v1/corporate-actions"):
            return {"corporate_actions": {"cash_dividends": self.actions}, "next_page_token": None}
        sym = path.split("/")[3]
        out = []
        for i, d in enumerate(x for x in DAYS if x <= self.upto):
            c = self.revise.get((sym, d), 100.0 + i * 0.1)
            out.append({"t": f"{d.isoformat()}T05:00:00Z", "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 1e6,
                        "n": 10, "vw": c})
        return {"bars": out, "next_page_token": None}


def args(**kw):
    base = dict(start=START, no_reference=True, refresh=False, retry_holes=False, allow_shorter=False,
                no_actions=False, symbols="", no_universe=False, key=None, pit_universe=True, symbols_file=None)
    return argparse.Namespace(**{**base, **kw})


REQS = [db.Request(s) for s in ("SPY", "AAA", "BBB")]


def test_a_revised_past_close_is_recorded_with_its_old_and_new_value(tmp_path, capsys):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    assert fd.download(args(), api, REQS, root, NOW) == 0
    assert db.read_revisions(root) == []
    back = [d for d in DAYS if d <= K][-30]
    old_close = 100.0 + ([d for d in DAYS if d <= K].index(back)) * 0.1
    api.revise = {("AAA", back): 55.0}
    api.upto = date(2026, 12, 11)
    nxt = NOW + timedelta(days=1)
    assert fd.download(args(), api, REQS, root, nxt) == 0
    rows = db.read_revisions(root)
    fields = {r["field"] for r in rows}
    assert {r["key"] for r in rows} == {"AAA"} and {r["date"] for r in rows} == {back.isoformat()}
    assert fields == {"o", "h", "l", "c", "vw"}
    c = next(r for r in rows if r["field"] == "c")
    assert float(c["old"]) == old_close and float(c["new"]) == 55.0 and c["seen_at"] == "2026-12-12T02:00:00+00:00"
    rep = json.loads(db.revisions_report_path(root).read_text())
    assert rep["values"] == 5 and rep["keys"] == ["AAA"] and rep["verdict"] == "OK"
    assert "revised" in capsys.readouterr().out
    # a run with nothing new records nothing more
    assert fd.download(args(), api, REQS, root, nxt + timedelta(minutes=30)) == 0
    assert len(db.read_revisions(root)) == 5


def test_many_revisions_raise_the_alarm(tmp_path, capsys):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    assert fd.download(args(), api, REQS, root, NOW) == 0
    past = [d for d in DAYS if d <= K][-40:-10]
    api.revise = {(s, d): 1.0 for s in ("AAA", "BBB") for d in past}
    api.upto = date(2026, 12, 11)
    assert fd.download(args(), api, REQS, root, NOW + timedelta(days=1)) == 4  # #1526: the store is held
    rep = json.loads(db.revisions_report_path(root).read_text())
    assert rep["values"] > db.REVISION_ALARM and rep["verdict"] == "ALARM"
    assert "WARNING" in capsys.readouterr().out


def test_a_changed_action_table_keeps_the_previous_one(tmp_path):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    div = {"symbol": "AAA", "rate": 0.5, "ex_date": "2026-11-02", "record_date": "2026-11-03",
           "payable_date": "2026-11-20", "process_date": "2026-11-20", "special": False, "foreign": False,
           "cusip": "X", "id": "d1"}
    api.actions = [div]
    assert fd.download(args(), api, REQS, root, NOW) == 0
    # the same table again: no copy
    assert fd.download(args(refresh=True), api, REQS, root, NOW + timedelta(minutes=5)) == 0
    assert not (root / "actions_history").exists() or not list((root / "actions_history").glob("*.parquet"))
    api.actions = [{**div, "rate": 0.55}]  # the vendor re-states the amount
    api.upto = date(2026, 12, 11)  # the next evening's session is out (#1235: else the run is not complete)
    assert fd.download(args(refresh=True), api, REQS, root, NOW + timedelta(days=1)) == 0
    [kept] = list((root / "actions_history").glob("*.parquet"))
    assert "2026-12-11" in kept.name
    import pyarrow.parquet as pq

    assert set(pq.read_table(kept).column("cash").to_pylist()) == {0.5}
    assert set(pq.read_table(db.actions_path(root)).column("cash").to_pylist()) == {0.55}


def test_the_fingerprint_follows_content_not_fetch_times(tmp_path):
    fd = load_script()
    a, b = tmp_path / "a" / "daily", tmp_path / "b" / "daily"
    api = Vendor()
    assert fd.download(args(), api, REQS, a, NOW) == 0
    assert fd.download(args(), api, REQS, b, NOW + timedelta(hours=2)) == 0
    fa, fb = db.store_fingerprint(a), db.store_fingerprint(b)
    assert fa["sha256"] == fb["sha256"] and len(fa["sha256"]) == 64
    assert set(fa["parts"]) == {"bars", "actions", "membership"}
    api.revise = {("AAA", DAYS[5]): 1.0}
    assert fd.download(args(refresh=True), api, REQS, b, NOW + timedelta(hours=3)) == 0
    assert db.store_fingerprint(b)["sha256"] != fa["sha256"]
    # the marker carries it, so the engine can copy it into each decision
    assert db.read_complete(b)["fingerprint"] == db.store_fingerprint(b)["sha256"]
