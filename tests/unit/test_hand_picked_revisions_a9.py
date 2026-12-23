"""Audit 8, D9-1: the live path never reads the tickers of the owner's own lists, so a changed value of theirs is
recorded and noted, and never counts for the hold of the live store."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from datetime import date, timedelta
from pathlib import Path

from daily_helpers import load_script
from test_revision_settling import NIGHTS, NOW, K, back
from test_revision_settling import store as store

from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms as da
from kaibot.ingest import history_requests as hr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fetch_custom_history as fch  # noqa: E402

OWN = ("ZTA", "ZTB", "ZTC")


class Requests:
    def select(self, table, q):
        ready = "ready" in q.get("status", "")
        return [{"symbol": s, "status": "ready", "attempts": 0} for s in OWN] if ready else []

    def update(self, *a, **k):
        pass


def custom(root, api, n, log):
    return fch.run(Requests(), api, root.parent, {"SPY"}, NOW + (NIGHTS[n] - K) + timedelta(minutes=20),
                   log=log.append, check=lambda *a, **k: 0)


def setup(store, tmp_path, monkeypatch):
    root, api, run = store
    monkeypatch.setattr(db, "START", date(2026, 9, 1))
    log: list[str] = []
    assert custom(root, api, 0, log) == 0
    api.scale(OWN, back(NIGHTS[1], 1, 2, 3, 4), v=1.3, vw=1.003, c=1.02)  # 36 values, none routine
    return root, api, run, log


def test_the_custom_step_leaves_nothing_for_the_live_hold(store, tmp_path, monkeypatch):
    root, api, run, log = setup(store, tmp_path, monkeypatch)
    assert run(1)[0] == 0
    log.clear()
    assert custom(root, api, 1, log) == 0
    assert not db.pending_path(root).exists()
    assert {r["key"] for r in db.read_revisions(root)} == set(OWN)  # recorded all the same
    assert sum("do not count for the hold" in x for x in log) == 3
    assert run(1)[0] == 0 and da.active_hold(root) is None
    assert run(2)[0] == 0 and db.read_complete(root)["through"] == NIGHTS[2].isoformat()


def test_a_count_an_older_release_left_is_noted_not_judged(store, tmp_path, monkeypatch, capsys):
    root, api, run, _ = setup(store, tmp_path, monkeypatch)
    assert set(hr.read_hand_picked(root)) == set(OWN)
    db._write_json(db.pending_path(root), {s: [12, 0] for s in OWN})
    rc, rep = run(1)
    assert rc == 0 and rep["verdict"] == "OK" and rep["values"] == 0
    assert rep["hand_picked"] == dict.fromkeys(OWN, 12)
    assert "Custom lists: Alpaca changed 36 stored value(s)" in capsys.readouterr().out
    assert not db.pending_path(root).exists()


def test_the_live_keys_still_hold_beside_them(store, tmp_path, monkeypatch):
    root, api, run, _ = setup(store, tmp_path, monkeypatch)
    db._write_json(db.pending_path(root), {s: [12, 0] for s in OWN})
    api.scale([f"S{i:02d}" for i in range(21)], back(NIGHTS[1], 1), c=1.05)
    rc, rep = run(1)
    assert rc == da.HOLD_EXIT and rep["counted"] == 21
    assert not set(da.active_hold(root)["keys"]) & set(OWN)


def test_a_universe_ticker_in_the_list_counts(store, tmp_path, monkeypatch):
    """A ticker that is also in the universe file is read by the live path."""
    root, *_ = store
    rows = [{"symbol": s, "key": s} for s in ("ZTA", "AAPL", "SPY", "XLK")]
    hr.write_hand_picked(root, rows, ())
    fd = load_script()
    assert fd.unread_keys(Namespace(), root) == {"ZTA"}
    assert fd.unread_keys(Namespace(universe=str(tmp_path / "none.yaml")), root) == set()
    assert json.loads(db.revisions_report_path(root).read_text())["hand_picked"] == {}
