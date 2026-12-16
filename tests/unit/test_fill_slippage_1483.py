"""#1483 (from #1249 option A, audit 4 R-10): realised slippage on the weekly tracking page.

The paper orders and their fills come from the journal (`om_intent`, `fill`); the minute opens from the minute
history the runner's data folder holds (`bars_1m`, else `bars_1550`), read only up to the record's last session and
only after the job's `gate_c_tracking` hold-out read (Product, 15 Dec 2026, #1249 option A). Per session: orders,
how many were priced, the value-weighted slippage in bp against the 15:50 open, against the send minute's open and
against cost model v2's price, and v2's own modelled cost. A minute open more than 5% from the fill price (a split
between the session and the download) is not used, and counted.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC
from pathlib import Path

import pandas as pd
import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import tracking
from kaibot.replay import fill_compare as fc

sys.path.insert(0, str(ROOT / "scripts"))
import tracking_report as trp  # noqa: E402

DAY = "2026-12-04"


def utc(day: str, hhmm: str) -> pd.Timestamp:
    return pd.Timestamp(f"{day} {hhmm}", tz="America/New_York").tz_convert(UTC)


def write_minutes(root: Path, store: str, symbol: str, day: str, opens: dict[str, float], vol: float = 1_000.0):
    d = root / store / f"symbol={symbol}"
    d.mkdir(parents=True, exist_ok=True)
    ts = [utc(day, m) for m in opens]
    pd.DataFrame({"ts": ts, "o": list(opens.values()), "h": list(opens.values()), "l": list(opens.values()),
                  "c": list(opens.values()), "v": vol, "vw": list(opens.values())}).to_parquet(
        d / f"{day[:7]}.parquet")


INTENTS = [
    {"coid": "a", "symbol": "AAA", "side": "buy", "qty": 100, "session": DAY,
     "created": utc(DAY, "15:53:57").isoformat()},
    {"coid": "b", "symbol": "BBB", "side": "sell", "qty": 40, "session": DAY,
     "created": utc(DAY, "15:50:20").isoformat()},
    {"coid": "c", "symbol": "CCC", "side": "buy", "qty": 10, "session": DAY,
     "created": utc(DAY, "15:51:00").isoformat()},
    {"coid": "z", "symbol": "ZZZ", "side": "buy", "qty": 0, "session": DAY, "created": None},  # never sent: no row
]
FILLS = [{"coid": "a", "qty": 60, "px": 99.90}, {"coid": "a", "qty": 40, "px": 100.15},
         {"coid": "b", "qty": 40, "px": 49.95}, {"coid": "c", "qty": 10, "px": 20.0}]


def test_paper_orders_join_the_intents_with_their_fills():
    rows = {o["coid"]: o for o in fc.paper_orders(INTENTS, FILLS)}
    assert set(rows) == {"a", "b", "c"}
    assert rows["a"]["filled_qty"] == 100 and rows["a"]["avg_price"] == pytest.approx((60 * 99.90 + 40 * 100.15) / 100)
    assert rows["b"]["side"] == "sell" and rows["b"]["avg_price"] == pytest.approx(49.95)
    # an unfilled order stays, with no price; an over-fill never counts above the order's quantity
    out = fc.paper_orders(INTENTS[:1], [{"coid": "a", "qty": 150, "px": 100.0}])
    assert out[0]["filled_qty"] == 100
    assert fc.paper_orders(INTENTS[:1], [])[0]["avg_price"] is None


def test_minute_opens_read_the_full_history_first_and_never_a_month_after_the_end(tmp_path: Path):
    write_minutes(tmp_path, "bars_1550", "AAA", DAY, {"15:50": 1.0, "15:53": 1.0})  # the full month wins
    write_minutes(tmp_path, "bars_1m", "AAA", DAY, {"15:50": 100.0, "15:53": 99.95})
    write_minutes(tmp_path, "bars_1550", "BBB", DAY, {"15:50": 50.0})
    write_minutes(tmp_path, "bars_1m", "AAA", "2027-01-05", {"15:50": 7.0})  # after the end: never opened
    look, notes = fc.minute_opens(tmp_path, [("AAA", DAY), ("BBB", DAY), ("CCC", DAY), ("AAA", "2027-01-05")],
                                  end=DAY)
    assert look("AAA", utc(DAY, "15:50").to_pydatetime()) == (100.0, 1_000.0)
    assert look("AAA", utc(DAY, "15:53").to_pydatetime())[0] == 99.95
    assert look("BBB", utc(DAY, "15:50").to_pydatetime())[0] == 50.0
    assert look("AAA", utc("2027-01-05", "15:50").to_pydatetime()) is None
    assert notes["symbols_without_minutes"] == ["CCC"]
    with pytest.raises(ValueError):
        fc.minute_opens(tmp_path, [("AAA", DAY)], end=None)


def test_a_reference_far_from_the_fill_is_a_basis_mismatch_and_is_not_used():
    orders = fc.paper_orders(INTENTS, FILLS)
    opens = {("AAA", "15:50"): (100.0, 5e3), ("AAA", "15:53"): (100.0, 5e3),
             ("BBB", "15:50"): (50.0, 5e3), ("CCC", "15:50"): (40.0, 5e3), ("CCC", "15:51"): (40.0, 5e3)}

    def open_at(s, t):
        return opens.get((s, t.astimezone(fc.NY).strftime("%H:%M")))

    rows = {r["coid"]: r for r in fc.order_rows(orders, open_at, max_ref_gap=0.05)}
    assert rows["c"]["slip_1550_bp"] is None and rows["c"]["slip_send_bp"] is None and rows["c"]["ref_dropped"] == 2
    assert rows["a"]["ref_dropped"] == 0
    assert rows["a"]["slip_1550_bp"] == pytest.approx(((60 * 99.90 + 40 * 100.15) / 100 / 100.0 - 1) * 1e4)
    # without the guard (the default) every earlier caller is unchanged
    assert {r["coid"]: r["slip_1550_bp"] for r in fc.order_rows(orders, open_at)}["c"] == pytest.approx(-5000.0)
    cov = fc.coverage(list(rows.values()))
    assert cov == {"orders": 3, "filled": 3, "priced_1550": 2, "priced_send": 2, "ref_dropped": 2}


def test_the_page_shows_the_slippage_table_and_what_it_could_not_price(tmp_path: Path):
    write_minutes(tmp_path, "bars_1m", "AAA", DAY, {"15:50": 100.0, "15:53": 99.95})
    write_minutes(tmp_path, "bars_1m", "BBB", DAY, {"15:50": 50.0})
    sl = trp.fill_slippage(fc.paper_orders(INTENTS, FILLS), tmp_path, DAY)
    assert sl["coverage"]["orders"] == 3 and sl["coverage"]["priced_1550"] == 2
    s = sl["sessions"][0]
    assert s["session"] == DAY and s["orders"] == 3 and s["priced"] == 2
    a_bp = ((60 * 99.90 + 40 * 100.15) / 100 / 100.0 - 1) * 1e4
    b_bp = (1 - 49.95 / 50.0) * 1e4
    va, vb = 100 * (60 * 99.90 + 40 * 100.15) / 100, 40 * 49.95
    assert s["slip_1550_bp"] == pytest.approx((va * a_bp + vb * b_bp) / (va + vb))
    assert sl["missing"] == ["CCC"]
    text = "\n".join(tracking._slip_lines(sl))
    assert "## Realised slippage of the paper fills (#1483, audit 4 R-10)" in text
    assert f"| {DAY} | 3 | 2 |" in text
    assert "CCC" in text  # the names without minute bars are named
    assert "\n".join(tracking._slip_lines(None)).count("No minute bars") == 1


def test_the_report_carries_the_slippage_in_page_and_json():
    idx = pd.bdate_range("2026-11-30", periods=5)
    rep = pd.Series([0.001, 0.0, -0.002, 0.001, 0.0], index=idx)
    sl = {"sessions": [], "coverage": fc.coverage([]), "missing": [], "end": DAY}
    res = trp.report({"id": 1, "level": "aggressive", "amount_usd": 95000, "started_on": "2026-11-30"}, rep, rep,
                     {}, {}, [], {}, DAY, [], written="2026-12-07", fills=[], slippage=sl)
    assert "## Realised slippage of the paper fills (#1483, audit 4 R-10)" in res["page"]
    assert res["fill_slippage"]["coverage"]["orders"] == 0
    json.dumps({k: v for k, v in res.items() if k != "page"}, default=str)
