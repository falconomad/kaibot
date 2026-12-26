"""R17-QA-1 (audit loop, round 17): a stock dividend's shares arrive on its process date, up to four weeks after the
ex-date (CBSH: ex 1 Dec 2026, paid 22 Dec). Alpaca's record is asked by process date, and the engine dropped the row
again because its ex-date was more than 10 days old: the split row had no record, nothing was booked and every buy
was held. The books and the venue agree from the ex-date to the payment and after it, with a sale in between too."""

from __future__ import annotations

from datetime import date

import pytest
from test_corporate_actions_engine import Held
from test_failsafe_drills import DAY1, DAY2, MD, QTY
from test_live_daily_engine import SEND

from kaibot.engine import daily_report
from kaibot.engine.corp_guard import RecentActions
from kaibot.engine.daily import DailyData, run_daily
from kaibot.engine.ledger import actions_from_activities, split_key
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import momentum

EX, BOUGHT = "2026-07-20", "2026-07-15"  # two weeks before DAY1; bought before it
ROW = {"id": "sd1", "symbol": "B", "additional_rate": 0.05, "rate": 1.05, "ex_date": EX, "record_date": EX,
       "payable_date": DAY2, "process_date": DAY2}
KEY = split_key("B", EX, 1.05)


class ByProcessDate:
    """Alpaca's corporate-actions answer: the rows whose process date is inside the range asked for."""

    def __init__(self, *rows):
        self.rows = rows

    def __call__(self, path, params):
        got = [r for r in self.rows if params["start"] <= r["process_date"] <= params["end"]]
        return {"corporate_actions": {"stock_dividends": got} if got else {}, "next_page_token": None}


def fill(a, side, qty, session, sym="B"):
    px = float(a.eng.market.last_close(sym))
    have = float((a.broker.pos.get(sym) or {}).get("qty") or 0)
    left = have + qty if side == "buy" else have - qty
    if left:
        a.broker.pos[sym] = {"qty": left, "avg_entry_price": px}
    else:
        a.broker.pos.pop(sym)
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": sym, "side": side, "qty": float(qty), "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-{sym}-{session.replace('-', '')}-{side}-1",
                         "session": session})


def between(tmp_path, monkeypatch, *trades):
    """B held since before the ex-date, `trades` on DAY1, the shares not there yet."""
    a = Held(tmp_path, monkeypatch, ByProcessDate(ROW))
    a.ticks(a.open1, 0, 30)
    fill(a, "buy", QTY, BOUGHT)
    fill(a, "buy", 10, BOUGHT, "A")
    for side, qty in trades:
        fill(a, side, qty, DAY1)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    assert agree(a) and not splits(a)
    return a


def pay(a, extra):
    """The evening before DAY2's open: Alpaca credits `extra` shares and posts its split row of the process date."""
    pos = a.broker.pos.setdefault("B", {"qty": 0.0, "avg_entry_price": 1.0})
    pos["qty"] = float(pos["qty"]) + extra
    a.broker.non_trade.append({"activity_type": "SPLIT", "id": "row1", "date": DAY2, "symbol": "B", "qty": str(extra)})


def agree(a) -> bool:
    return a.eng.recon.check("test").diffs == [] and a.eng.kill is None and a.eng.account_clean \
        and a.eng.entry_block() is None


def splits(a, kind="split"):
    return [x for *_, x in a.eng.journal.entries(kinds=(kind,))]


@pytest.mark.parametrize("sold", [0, 20])
def test_the_shares_are_booked_when_they_arrive_also_after_a_part_was_sold_in_between(tmp_path, monkeypatch, sold):
    a = between(tmp_path, monkeypatch, *([("sell", sold)] if sold else []))
    pay(a, 2)  # 5% of the 40 held over the ex-date
    a.ticks(a.open2, 0, 30)
    (s,) = splits(a)
    assert (s["ref"], s["ratio"]) == (KEY, 1.05)
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == QTY + 2 - sold and agree(a)
    a.ticks(a.open2, 30, 390)
    assert len(splits(a)) == 1 and agree(a)


def test_shares_added_in_between_leave_it_unbooked_and_hold_every_buy_until_the_extra_shares_are_gone(
        tmp_path, monkeypatch):
    """The runbook's case (docs/ops/ledger.md, "A stock dividend that is not booked"): it is said, every buy is held,
    accepting the difference ends the day's drift halt (R17-QA-4), and with the extra shares sold the shares agree."""
    a = between(tmp_path, monkeypatch, ("buy", 10))
    pay(a, 2)  # 5% of the 40 held over the ex-date, not of the 50
    a.ticks(a.open2, 0, 30)
    said = [e["payload"] for e in a.store.tables["event"] if e["type"] == "corporate_action_not_adopted"]
    assert [(x["symbol"], x["day"]) for x in said] == [("B", EX)] and "bought on or after the ex-date" in said[0]["why"]
    (d,) = a.eng.recon.check("test").diffs
    assert (d.kind, d.symbol, d.offset) == ("quantity", "B", 2.0) and not splits(a)
    assert a.eng.kill == "drift" and a.eng.entry_block()
    a.eng.recon.resolve("the stock dividend's 2 shares")
    assert a.eng.recon.last.ok and a.eng.entry_block() == "halted: drift"
    a.ticks(a.open2, 30, 33)
    assert a.eng.kill is None and a.eng.entry_block() is None and a.eng.ca_buy_block("B"), "only B's own buys wait"
    a.broker.pos["B"]["qty"] -= 2  # sold by hand at Alpaca
    assert a.eng.recon.check("session_start").diffs == [] and a.eng.recon.accepted == {}


def test_the_shares_of_a_stock_sold_in_between_are_adopted_and_sold(tmp_path, monkeypatch):
    a = between(tmp_path, monkeypatch, ("sell", QTY))
    pay(a, 2)
    a.ticks(a.open2, 0, 30)
    s = a.eng.ledger.book(a.rid).sleeves[(MD, "B")]
    assert (s.qty, s.cost, s.origin) == (2.0, 0.0, "split_credit:B") and agree(a)
    assert KEY in a.eng.ledger.book(a.rid).booked and not splits(a)
    a.ticks(a.open2, 30, SEND + 2)
    assert [float(o["qty"]) for o in a.md_orders() if o["symbol"] == "B" and o["side"] == "sell"] == [2.0]
    a.ticks(a.open2, SEND + 2, 390)
    assert len(splits(a, "split_credit")) == 1 and agree(a)


def test_the_record_is_kept_by_its_process_date_and_a_split_long_past_is_not():
    get = ByProcessDate(ROW, {**ROW, "id": "sd0", "symbol": "C", "process_date": EX})
    (x,) = RecentActions(get=get)(date.fromisoformat(DAY2), ["B", "C"])
    assert (x.symbol, x.on, x.paid) == ("B", EX, DAY2)
    assert RecentActions(get=get)(date.fromisoformat(DAY1), ["B", "C"]) == []  # paid tomorrow: not yet


def test_the_split_row_finds_the_record_by_either_date_and_is_keyed_by_the_ex_date():
    row = {"activity_type": "SPLIT", "id": "r", "symbol": "B", "date": DAY2}
    for day, want in ((DAY2, [KEY]), (EX, [KEY]), ("2026-07-28", [])):
        acts = actions_from_activities([{**row, "date": day}], {"B": 40.0}, {}, announced={"B": [(EX, 1.05, DAY2)]})
        assert [a.ref for a in acts] == want


def test_in_a_simbroker_run_the_books_and_the_venue_agree_over_a_stock_dividend():
    """Research books the shares on the ex-date in both (the store's row has one date), so they never differ."""
    market, info = daily_report.load_fixture(daily_report.FIXTURE)
    data = DailyData.from_market(market)
    j = data.col("P26")
    (k,) = [i for i in range(len(data.dates)) if data.split_at(i, j) == 4.0]
    data.split = data.split.copy()
    data.split[k, j] = 1.05
    i0 = int(data.dates.searchsorted(date.fromisoformat(info["window"][0])))
    run = run_daily(momentum.VERSIONS["trend_momentum"], data, load_profiles()["balanced"], i0, len(data.dates) - 1)
    over = [f for f in run.fills if f["symbol"] == "P26" and f["i"] < k]
    assert sum(f["qty"] if f["side"] == "buy" else -f["qty"] for f in over) > 0, "held over the ex-date"
    assert any(f["symbol"] == "P26" and f["side"] == "sell" and f["i"] > k for f in run.fills)
    assert run.refused == []
