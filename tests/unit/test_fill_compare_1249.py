"""#1249 (audit 4 R-10): the paper fills against SimBroker's simulated fills, per order and per session.

Slippage is in basis points against the order (positive: the paper fill cost more): against the 15:50 open (what
the judged backtest fills at), against the open of the minute the order was really sent in, and against the price
SimBroker's cost model v2 gives the same order at the 15:50 open. The filled share is set beside SimBroker's
(1.0 without a fill model, the model's draw with one).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from kaibot.broker.costs_v2 import CostV2, FillCtx
from kaibot.broker.sim import FillModel, fill_key
from kaibot.evaluation import fill_compare as fc

DAY = "2026-12-04"


def utc(hhmm_ss: str) -> datetime:
    return pd.Timestamp(f"{DAY} {hhmm_ss}", tz="America/New_York").tz_convert(UTC).to_pydatetime()


OPENS = {("AAA", "15:50"): (100.00, 5_000.0), ("AAA", "15:53"): (99.90, 4_000.0),
         ("BBB", "15:50"): (50.00, 8_000.0), ("BBB", "15:53"): (50.05, 8_000.0)}


def open_at(symbol: str, t: datetime):
    return OPENS.get((symbol, t.astimezone(fc.NY).strftime("%H:%M")))


ORDERS = [
    {"coid": "kb-a", "session": DAY, "symbol": "AAA", "side": "buy", "qty": 100,
     "created": utc("15:53:57").isoformat(), "filled_qty": 100, "avg_price": 99.95},
    {"coid": "kb-b", "session": DAY, "symbol": "BBB", "side": "sell", "qty": 200,
     "created": utc("15:53:10").isoformat(), "filled_qty": 50, "avg_price": 50.00},
    {"coid": "kb-c", "session": DAY, "symbol": "CCC", "side": "buy", "qty": 10,
     "created": utc("15:53:00").isoformat(), "filled_qty": 0, "avg_price": None},
]


def test_per_order_slippage_against_the_1550_open_the_send_minute_and_the_v2_price():
    rows = {r["coid"]: r for r in fc.order_rows(ORDERS, open_at)}
    a = rows["kb-a"]
    assert a["send_minute"] == "15:53"
    assert a["slip_1550_bp"] == pytest.approx((99.95 / 100.00 - 1) * 1e4)  # -5 bp: cheaper than the backtest's open
    assert a["slip_send_bp"] == pytest.approx((99.95 / 99.90 - 1) * 1e4)
    v2 = CostV2().fill("buy", FillCtx(100.0, 100, 0.0, 5_000.0, float("nan"), "continuous", raw_mid=100.0,
                                       symbol="AAA")).price
    assert a["sim_price"] == pytest.approx(v2)
    assert a["model_bp"] == pytest.approx((v2 / 100.0 - 1) * 1e4)
    assert a["vs_sim_bp"] == pytest.approx((99.95 / v2 - 1) * 1e4)
    assert a["paper_share"] == 1.0 and a["sim_share"] == 1.0
    b = rows["kb-b"]  # a sale: a lower price is the cost
    assert b["slip_1550_bp"] == pytest.approx(0.0) and b["slip_send_bp"] == pytest.approx((1 - 50.00 / 50.05) * 1e4)
    assert b["paper_share"] == pytest.approx(0.25)
    c = rows["kb-c"]  # no fill and no minute bars: shares only, no prices
    assert c["paper_share"] == 0.0 and c["slip_1550_bp"] is None and c["sim_price"] is None


def test_the_sim_share_is_the_fill_models_draw_for_the_same_order():
    m = FillModel(p_full=0.5, p_part=0.3, seed=2)
    rows = {r["coid"]: r for r in fc.order_rows(ORDERS, open_at, fill_model=m)}
    for o in ORDERS:
        want = m.share(fill_key(o["symbol"], DAY, o["coid"], o["side"]))
        assert rows[o["coid"]]["sim_share"] == pytest.approx(int(o["qty"] * want + 1e-9) / o["qty"])


def test_the_weekly_table_weights_by_value_and_counts_full_part_none():
    rows = fc.order_rows(ORDERS, open_at)
    (s,) = fc.session_table(rows)
    assert s["session"] == DAY and s["orders"] == 3
    assert (s["paper_full"], s["paper_part"], s["paper_none"]) == (1, 1, 1)
    assert s["paper_share"] == pytest.approx((100 + 50 + 0) / (100 + 200 + 10))
    assert s["sim_share"] == pytest.approx(1.0)
    w = {"kb-a": 100 * 99.95, "kb-b": 50 * 50.0}
    by = {r["coid"]: r for r in rows}
    want = sum(w[k] * by[k]["slip_1550_bp"] for k in w) / sum(w.values())
    assert s["slip_1550_bp"] == pytest.approx(want)
    assert s["priced"] == 2 and s["worst_1550_bp"] == pytest.approx(max(by[k]["slip_1550_bp"] for k in w))


def test_observed_rates_give_the_fill_model_its_calibration_input():
    rows = fc.order_rows(ORDERS, open_at)
    assert fc.observed_rates(rows) == {"orders": 3, "p_full": pytest.approx(1 / 3), "p_part": pytest.approx(1 / 3),
                                       "p_none": pytest.approx(1 / 3)}
    assert fc.observed_rates([]) == {"orders": 0, "p_full": None, "p_part": None, "p_none": None}


def test_the_markdown_report_names_its_columns_and_handles_no_rows():
    md = fc.markdown(fc.session_table(fc.order_rows(ORDERS, open_at)))
    assert "vs 15:50 open" in md and "vs send-minute open" in md and "vs SimBroker (v2)" in md
    assert DAY in md and "1 / 1 / 1" in md
    assert "| - |" in fc.markdown([])


def test_the_cli_reads_an_orders_file_and_a_minute_bar_file(tmp_path, capsys):
    (tmp_path / "orders.json").write_text(json.dumps(ORDERS))
    bars = pd.DataFrame([{"symbol": s, "ts": utc(f"{m}:00").isoformat(), "o": o, "v": v}
                         for (s, m), (o, v) in OPENS.items()])
    bars.to_csv(tmp_path / "bars.csv", index=False)
    assert fc.main([str(tmp_path / "orders.json"), str(tmp_path / "bars.csv")]) == 0
    out = capsys.readouterr().out
    assert DAY in out and "Paper fills against SimBroker" in out
