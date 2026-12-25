"""#1235 (audit 4, D4-1): "Fetch complete through k" only when every live key holds session k.

Before: a key whose vendor answer lacked session k was stored `through k, last k-1`, counted as fresh, and the marker
said complete; a re-run that night asked nothing. Now:
- a live key (not ended) is fresh only when its last bar is the last session on or before its `through`;
- a full run with keys lacking k does not write the marker, ends 1 and says which keys; a re-run asks them again;
- after MAX_ASKS asks for the same session a few lagging keys are recorded with a reason (halted or late) in the
  marker, so one halted stock does not block the decision; many lagging keys (a vendor late for the whole market)
  are never recorded;
- the marker carries how many requested live keys hold k.
Offline: a small fake vendor, the real `scripts/fetch_daily.download`."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, timedelta

from daily_helpers import load_script

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions as ns

K = date(2026, 12, 22)  # Tue, the first decision after the 21 Dec rebalance
NOW = datetime(2026, 12, 23, 1, 20, tzinfo=UTC)  # 20:20 ET on k
START = "2026-09-01"
DAYS = ns.sessions(date(2026, 9, 1), K)


class Vendor:
    """Daily bars for every symbol; `late` symbols have no bar of K yet; `ended` stop 30 sessions early."""

    def __init__(self):
        self.late: set[str] = set()
        self.ended: set[str] = set()
        self.asked: list[str] = []

    def get(self, path, params=None):
        if path.startswith("/v1/corporate-actions"):
            return {"corporate_actions": {}}
        sym = path.split("/")[3]
        if params and params.get("adjustment", "raw") == "raw":
            self.asked.append(sym)
        days = DAYS[:-30] if sym in self.ended else DAYS
        out = [{"t": f"{d.isoformat()}T05:00:00Z", "o": 100.0, "h": 101.0, "l": 99.0, "c": 100.0 + i * 0.1,
                "v": 1e6, "n": 10, "vw": 100.0} for i, d in enumerate(days) if not (d == K and sym in self.late)]
        return {"bars": out, "next_page_token": None}


def args(**kw):
    ns_ = dict(start=START, no_reference=True, refresh=False, retry_holes=False, allow_shorter=False,
               no_actions=False, symbols="", no_universe=False, key=None, pit_universe=True, symbols_file=None)
    return argparse.Namespace(**{**ns_, **kw})


SYMS = ["SPY"] + [f"S{i:02d}" for i in range(40)]
REQS = [db.Request(s) for s in SYMS]


def test_last_session_on_or_before():
    assert db.last_session(K) == K
    assert db.last_session(date(2026, 12, 27)) == date(2026, 12, 24)  # Sun after Christmas: the early close
    assert db.last_session(date(2026, 12, 25)) == date(2026, 12, 24)


def test_a_key_without_session_k_is_not_fresh():
    meta = {"schema": db.SCHEMA_VERSION, "start": START, "asof": None, "through": K.isoformat(),
            "last": (K - timedelta(days=1)).isoformat()}
    assert not db.is_fresh(meta, db.Request("S00"), date.fromisoformat(START), K)
    assert db.is_fresh({**meta, "last": K.isoformat()}, db.Request("S00"), date.fromisoformat(START), K)
    # an ended series (last bar more than DEAD_AFTER_DAYS back) is not asked to hold k
    old = {**meta, "last": "2026-11-02", "asof": "2026-10-01"}
    assert db.is_fresh(old, db.Request("S00", date(2026, 10, 1)), date.fromisoformat(START), K)
    plain_old = {**meta, "last": "2026-11-02"}
    assert db.is_fresh(plain_old, db.Request("S00"), date.fromisoformat(START), K)


def test_two_late_keys_block_the_marker_and_a_rerun_asks_them(tmp_path, capsys):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    api.late = {"S00", "S01"}
    assert fd.download(args(), api, REQS, root, NOW) == 1
    out = capsys.readouterr().out
    assert db.read_complete(root) is None
    assert "NOT COMPLETE" in out and "S00" in out and "S01" in out
    # the vendor publishes them ten minutes later; the same command asks exactly those two again
    api.late, api.asked = set(), []
    assert fd.download(args(), api, REQS, root, NOW + timedelta(minutes=10)) == 0
    assert sorted(api.asked) == ["S00", "S01"]
    done = db.read_complete(root)
    assert done["through"] == K.isoformat()
    assert done["live"] == 41 and done["holding"] == 41 and done["missing"] == []
    assert db.read_meta(db.bars_path(root, "S00"))["last"] == K.isoformat()


def test_the_marker_is_written_only_after_this_fetchs_own_split_check(tmp_path, monkeypatch):
    """R1-QUANT-3 (audit loop): the check ran as a second process after the marker, so the engine could decide on
    tonight's prices with last night's verdicts."""
    fd = load_script()
    root = tmp_path / "daily"
    report = root / "check" / "adjustment.csv"
    report.parent.mkdir(parents=True)
    report.write_text("key,verdict,split_basis_days\nOLD,ok,0\n")
    seen, write = [], db.write_complete
    monkeypatch.setattr(db, "write_complete", lambda *a, **k: (seen.append(report.read_text()), write(*a, **k)))
    assert fd.download(args(), Vendor(), REQS, root, NOW) == 0
    [text] = seen
    assert "OLD" not in text and "S39" in text and (root / "check" / "adjustment_steps.csv").exists()
    assert db.read_complete(root)["through"] == K.isoformat()


def test_a_split_check_that_fails_never_holds_the_marker_back(tmp_path, monkeypatch, capsys):
    from kaibot.ingest import daily_check as dc

    fd = load_script()
    root = tmp_path / "daily"
    report = root / "check" / "adjustment.csv"
    report.parent.mkdir(parents=True)
    report.write_text("key,verdict,split_basis_days\nOLD,ok,0\n")
    monkeypatch.setattr(dc, "check_adjustment", lambda store: 1 / 0)
    assert fd.download(args(), Vendor(), REQS, root, NOW) == 0
    assert db.read_complete(root)["through"] == K.isoformat() and "OLD" in report.read_text()
    out = capsys.readouterr().out
    assert "WARNING: the split check of these prices failed (ZeroDivisionError" in out and "last check" in out


def test_a_halted_key_is_recorded_after_max_asks_with_a_reason(tmp_path, capsys):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    api.late = {"S07"}
    rcs = [fd.download(args(), api, REQS, root, NOW + timedelta(minutes=30 * i)) for i in range(db.MAX_ASKS)]
    assert rcs == [1] * (db.MAX_ASKS - 1) + [0]
    done = db.read_complete(root)
    assert done["through"] == K.isoformat() and done["live"] == 41 and done["holding"] == 40
    [miss] = done["missing"]
    assert miss["key"] == "S07" and miss["last"] == DAYS[-2].isoformat() and miss["asks"] == db.MAX_ASKS
    assert "halted or late" in miss["reason"]
    # the next run still asks it (a recorded key is re-asked, never fresh while it lacks k)
    api.asked = []
    fd.download(args(), api, REQS, root, NOW + timedelta(hours=3))
    assert api.asked == ["S07"]


def test_a_vendor_late_for_many_keys_is_never_recorded(tmp_path):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    api.late = set(SYMS[1:11])  # 10 of 41: a vendor late, not ten halts
    for i in range(db.MAX_ASKS + 2):
        assert fd.download(args(), api, REQS, root, NOW + timedelta(minutes=30 * i)) == 1
    assert db.read_complete(root) is None


def test_an_ended_series_does_not_block_and_is_counted(tmp_path):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    api.ended = {"S03"}
    assert fd.download(args(), api, REQS, root, NOW) == 0
    done = db.read_complete(root)
    assert done["through"] == K.isoformat() and done["ended"] == 1 and done["live"] == 40 and done["holding"] == 40


def test_a_subset_run_with_a_late_key_warns_and_writes_no_marker(tmp_path, capsys):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    api.late = {"S00"}
    assert fd.download(args(symbols="S00,SPY", pit_universe=False), api, REQS[:2], root, NOW) == 0
    assert "lack session 2026-12-22" in capsys.readouterr().out
    assert db.read_complete(root) is None
