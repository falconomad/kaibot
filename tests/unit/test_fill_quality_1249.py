"""#1249 (audit 4 R-10) and #1270 R-15: the weekly tracking page gets a realised-fill table from the journal (orders,
filled share, full/part/none, expired, send minute against 15:50 ET; no minute bars) and the paper book's active
return against SPY with how little a few weeks can show."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.engine.config import ROOT
from kaibot.evaluation import tracking

sys.path.insert(0, str(ROOT / "scripts"))
import tracking_report as trp  # noqa: E402

# 18 Nov 2026 as the audit found it (30 buys, 4 full, 3 in part, 23 expired), sent at 15:50 ET (20:50 UTC);
# 4 Dec 2026's 24 buys, all filled, sent at 15:53:57 ET
INTENTS = [{"coid": f"a{i}", "symbol": f"S{i}", "side": "buy", "qty": 10, "session": "2026-11-18",
            "created": "2026-11-18T20:50:00+00:00"} for i in range(30)] + \
          [{"coid": f"b{i}", "symbol": f"T{i}", "side": "buy", "qty": 5, "session": "2026-12-04",
            "created": "2026-12-04T20:53:57+00:00"} for i in range(24)]
FILLS = [{"coid": f"a{i}", "qty": 10} for i in range(4)] + [{"coid": f"a{i}", "qty": 5} for i in range(4, 7)] + \
        [{"coid": f"b{i}", "qty": 2} for i in range(24)] + [{"coid": f"b{i}", "qty": 3} for i in range(24)]
GONE = [{"coid": f"a{i}", "status": "expired"} for i in range(7, 30)]


def test_the_fill_table_counts_orders_filled_share_and_send_minute():
    rows = tracking.fill_quality(INTENTS, FILLS, GONE)
    assert [r["session"] for r in rows] == ["2026-11-18", "2026-12-04"]
    nov, dec = rows
    assert (nov["orders"], nov["full"], nov["partial"], nov["none"], nov["expired"]) == (30, 4, 3, 23, 23)
    assert abs(nov["filled_share"] - (40 + 15) / 300) < 1e-12
    assert nov["send_minutes_after_1550"] == {"first": 0.0, "median": 0.0, "last": 0.0}
    assert dec["filled_share"] == 1.0 and dec["full"] == 24 and dec["send_minutes_after_1550"]["median"] == 4.0
    # an over-fill never counts above the order's own quantity
    assert tracking.fill_quality(INTENTS[:1], [{"coid": "a0", "qty": 25}])[0]["filled_share"] == 1.0
    page = "\n".join(tracking._fill_lines(rows))
    assert "| 2026-11-18 | 30 (30 / 0) | 18.3% | 4 / 3 / 23 | 23 | +0.0 / +0.0 / +0.0 |" in page
    assert "| 2026-12-04 | 24 (24 / 0) | 100.0% | 24 / 0 / 0 | 0 | +4.0 / +4.0 / +4.0 |" in page
    assert "need minute bars" in page


def test_active_return_against_spy_says_how_little_five_sessions_show():
    idx = pd.bdate_range("2026-12-07", periods=5)
    spy = pd.Series([0.001, -0.002, 0.003, -0.001, 0.0], index=idx)
    live = spy + pd.Series([0.008, -0.009, 0.007, -0.006, 0.001], index=idx)
    a = tracking.active_vs_spy(live, spy)
    assert a["sessions"] == 5 and abs(a["tracking_error"] - np.std([0.008, -0.009, 0.007, -0.006, 0.001], ddof=1)
                                      * np.sqrt(252)) < 1e-12
    assert a["sessions_needed"] > 1000  # ~13% a year: years, not weeks
    text = "\n".join(tracking._active_lines(a))
    assert "concentrated bet" in text and "no evidence" in text
    assert tracking.active_vs_spy(live[:1], spy)["tracking_error"] is None


def test_the_report_prints_both_sections():
    idx = pd.bdate_range("2026-11-16", periods=25)
    rep = pd.Series(np.random.default_rng(2).normal(0, 0.01, idx.size), index=idx)
    res = trp.report({"id": 1, "level": "aggressive", "amount_usd": 95000, "started_on": "2026-11-16"}, rep, rep,
                     {}, {}, [], {}, "2026-12-18", [], written="2026-12-21",
                     fills=tracking.fill_quality(INTENTS, FILLS, GONE), spy=rep * 0.5)
    assert "## Fill quality of the paper orders (#1249, audit 4 R-10)" in res["page"]
    assert "## The paper book against SPY (audit 4 R-15)" in res["page"]
    assert res["fill_quality"][0]["expired"] == 23 and res["active_vs_spy"]["sessions"] == 25
    json.dumps({k: v for k, v in res.items() if k != "page"}, default=str)


def test_the_journal_read_collects_the_rules_orders_and_fills(tmp_path: Path):
    from kaibot.engine.journal import Journal, live_store

    j = Journal(tmp_path / "journal.sqlite")
    store = live_store(j, None)
    r = store.insert("run", {"amount_usd": 95_000, "status": "running", "kind": "paper", "level": "aggressive",
                             "label": "Paper", "started_on": "2026-11-18", "peak_equity": 95_000})
    rid = (r[0] if isinstance(r, list) else r)["id"]
    store.upsert("ledger_day", {"run_id": rid, "session": "2026-11-18", "start_equity": 95_000.0,
                                "close_equity": 95_010.0, "cash": 0, "invested": 0}, on_conflict="run_id,session")
    j.append("om_intent", {**INTENTS[0], "strategy": trp.RULE})
    j.append("om_intent", {**INTENTS[1], "strategy": "other_rule"})
    j.append("fill", {"coid": "a0", "qty": 10, "px": 1.0, "ts": "2026-11-18T21:00:00+00:00", "strategy": trp.RULE})
    j.append("md_unfilled", {"coid": "a1", "strategy": trp.RULE, "session": "2026-11-18"})
    j.db.close()
    rec = trp.journal_record(tmp_path / "journal.sqlite", trp.RULE)
    assert [o["coid"] for o in rec["orders"]] == ["a0"]
    assert [f["coid"] for f in rec["fills"]] == ["a0"]
    assert rec["unfilled_orders"][0]["coid"] == "a1"
