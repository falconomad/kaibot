"""Round 18 of the audit loop: corporate actions as Alpaca really lists them (GET /v1/corporate-actions, read on
26 Dec 2026), their dates moved to the harness's days, nothing else changed.

R18-ENGINE-1: a spin-off's shares come on its process date, weeks after the ex-date (LEN to MRP: ex 21 Jan 2025, paid
7 Feb; J to AMTM: 16 and 30 May 2025). The alarm came before they were due, and on the day they came the record was
dropped as too old. A ticker change that Alpaca support applied weeks late was dropped the same way.

R18-ENGINE-2: a stock dividend's row is documented as `DIV` with the sub-type `SDIV`, not `SPLIT`: it was
read as cash."""

from __future__ import annotations

from datetime import date, timedelta

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_corporate_actions_engine import Held
from test_failsafe_drills import DAY1, DAY2, MD, QTY
from test_r17_stock_dividend_paid_later import KEY, agree, between, fill, splits

from kaibot.broker.protocol import BrokerError
from kaibot.engine.corp_guard import RecentActions, parse_links
from kaibot.engine.dividends import ExDateDividends
from kaibot.engine.ledger import actions_from_activities
from kaibot.engine.live_daily import StoreActions
from kaibot.ingest import daily_bars

EX, BOUGHT = "2026-07-20", "2026-07-15"
OTHER = "own_rule"  # a second rule that holds B


def spin(ex=EX, paid=DAY2, **kw):
    return {"ex_date": ex, "id": "58374997", "new_cusip": "601137102", "new_rate": 0.5, "new_symbol": "BN",
            "payable_date": paid, "process_date": paid, "record_date": ex, "source_cusip": "526057104",
            "source_rate": 1, "source_symbol": "B", **kw}


def rename(on, **kw):
    return {"id": "n", "new_cusip": "x", "new_symbol": "B2", "old_cusip": "x", "old_symbol": "B", "process_date": on,
            **kw}


class Alpaca:
    """Alpaca's answer: the rows whose process date is inside the range asked for."""

    def __init__(self, **block):
        self.block, self.starts = block, []

    def __call__(self, path, p):
        self.starts.append(p["start"])
        got = {k: [r for r in v if p["start"] <= r["process_date"] <= p["end"]] for k, v in self.block.items()}
        return {"corporate_actions": {k: v for k, v in got.items() if v}, "next_page_token": None}


def store_actions(root, kind, raw):
    """The daily store's table with this row, through the store's own reader of Alpaca's record."""
    n = daily_bars.normalise_action(kind, raw)[0]
    p = daily_bars.actions_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    full = {f.name: n.get(f.name) for f in daily_bars.ACTIONS_SCHEMA}
    pq.write_table(pa.Table.from_pylist([{**full, "key": "B", "symbol": "B", "dup": False}],
                                        schema=daily_bars.ACTIONS_SCHEMA), p)
    return StoreActions(root)


def held(tmp_path, monkeypatch, feed, *trades, store=None):
    """B (40) and A (10) held since before the ex-date; DAY1's session start read with them; `trades` on DAY1."""
    a = Held(tmp_path, monkeypatch, feed)
    a.eng.store_actions = store
    a.ticks(a.open1, 0, 30)
    fill(a, "buy", QTY, BOUGHT)
    fill(a, "buy", 10, BOUGHT, "A")
    a.eng._corporate_actions(date.fromisoformat(DAY1))
    for side, qty in trades:
        fill(a, side, qty, DAY1)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    return a


def said(a, kind="corporate_action_not_adopted"):
    return [e["payload"] for e in a.store.tables["event"] if e["type"] == kind]


def shares(a):
    return a.eng.ledger.book(a.rid).qty_by_symbol()


# ---------------------------------------------------------------- R18-ENGINE-1: the shares come later

@pytest.mark.parametrize("trades", [(), (("sell", 20),), (("buy", 10),), (("sell", QTY),)])
def test_a_spin_off_paid_weeks_later_raises_nothing_before_and_is_adopted_that_day(tmp_path, monkeypatch, trades):
    """Also when a part of the parent, or all of it, was sold in between, or some was bought: the shares are for the 40
    held over the ex-date."""
    a = held(tmp_path, monkeypatch, Alpaca(spin_offs=[spin()]), *trades,
             store=store_actions(tmp_path / "daily", "spin_off", spin()))
    assert said(a) == [] and a.eng._ca_unapplied == {} and agree(a), "the shares are not due yet"
    a.broker.pos["BN"] = {"qty": QTY * 0.5, "avg_entry_price": 10.0, "cost_basis": 200.0}
    a.ticks(a.open2, 0, 30)
    assert shares(a)["BN"] == QTY * 0.5 and said(a) == [] and a.eng.kill is None and a.eng.account_clean
    (e,) = said(a, "spin_off_adopted")
    assert (e["parent"], e["qty"], e["ex_date"]) == ("B", QTY * 0.5, EX)


def test_a_spin_off_that_is_due_and_does_not_come_is_said_from_the_day_it_was_due(tmp_path, monkeypatch):
    a = held(tmp_path, monkeypatch, Alpaca(spin_offs=[spin()]),
             store=store_actions(tmp_path / "daily", "spin_off", spin()))
    b, due = a.eng.ledger.book(a.rid), date.fromisoformat(DAY2)
    a.eng._unapplied_actions(b, due + timedelta(days=1))
    assert said(a) == [] and a.eng._ca_unapplied == {}
    a.eng._unapplied_actions(b, due + timedelta(days=2))
    (e,) = said(a)
    assert e["on"] == EX and e["why"] == (f"the venue has not applied the spin off into BN of {EX}, due {DAY2}, "
                                          "after 2 sessions")
    assert set(a.eng._ca_unapplied) == {"B"}


def test_a_wrong_number_of_shares_is_still_never_booked(tmp_path, monkeypatch):
    a = held(tmp_path, monkeypatch, Alpaca(spin_offs=[spin()]), ("sell", 20))
    a.broker.pos["BN"] = {"qty": 14, "avg_entry_price": 10.0, "cost_basis": 140.0}  # neither 20 x 0.5 nor 40 x 0.5
    a.ticks(a.open2, 0, 30)
    assert "BN" not in shares(a) and a.eng.entry_block() == "account not clean"
    assert "the venue credited 14 shares, the record's ratio gives 10" in said(a)[0]["why"]


def late_parent(tmp_path, monkeypatch, feed, taken_over=False):
    """The 40 B came only after the ex-date, or were taken over (no fill says since when they are held)."""
    a = Held(tmp_path, monkeypatch, feed)
    a.ticks(a.open1, 0, 30)
    fill(a, "buy", 10, BOUGHT, "A")
    if taken_over:
        px = float(a.eng.market.last_close("B"))
        a.broker.pos["B"] = {"qty": QTY, "avg_entry_price": px}
        a.eng._book("position", {"run_id": a.rid, "strategy": MD, "symbol": "B", "qty": float(QTY), "px": px,
                                 "session": BOUGHT})
    else:
        fill(a, "buy", QTY, "2026-07-29")
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    return a


@pytest.mark.parametrize("q,taken_over", [(1, False), (0.5, False), (20, False), (1, True), (0.5, True)])
def test_a_share_of_the_new_stock_that_is_not_the_runs_is_never_taken_for_a_rounding(tmp_path, monkeypatch, q,
                                                                                     taken_over):
    """Round 18, second person: "held nothing over the ex-date" was read as a count of 0, and one share more or less
    passes: the stranger's share was adopted, B's cost moved to it, and it was sold at the close."""
    a = late_parent(tmp_path, monkeypatch, Alpaca(spin_offs=[spin()]), taken_over)
    cost = a.eng.ledger.book(a.rid).sleeves[(MD, "B")].cost
    a.broker.pos["BN"] = {"qty": q, "avg_entry_price": 10.0, "cost_basis": 10.0 * q}
    a.ticks(a.open2, 0, 390)
    assert shares(a)["B"] == QTY and "BN" not in shares(a) and said(a, "spin_off_adopted") == []
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].cost == cost
    assert a.eng.entry_block() == "account not clean" and a.eng.kill == "drift"
    assert not [o for o in a.broker.orders.values() if o["symbol"] == "BN"]
    assert ("the record's ratio gives 20" if taken_over else f"held no B over the ex-date {EX}") in said(a)[0]["why"]


def test_a_holding_taken_over_still_gets_the_shares_its_count_gives(tmp_path, monkeypatch):
    a = late_parent(tmp_path, monkeypatch, Alpaca(spin_offs=[spin()]), taken_over=True)
    a.broker.pos["BN"] = {"qty": 20, "avg_entry_price": 10.0, "cost_basis": 200.0}
    a.ticks(a.open2, 0, 5)
    assert shares(a)["BN"] == 20 and a.eng.account_clean and said(a) == []


@pytest.mark.parametrize("sold", [QTY, 30])
def test_the_new_shares_go_to_the_rule_that_held_over_the_ex_date_not_to_one_that_bought_later(tmp_path, monkeypatch,
                                                                                                sold):
    a = held(tmp_path, monkeypatch, Alpaca(spin_offs=[spin()]), ("sell", sold))
    px = float(a.eng.market.last_close("B"))
    a.eng._book("fill", {"run_id": a.rid, "strategy": OTHER, "symbol": "B", "side": "buy", "qty": 10.0, "px": px,
                         "fees": 0.0, "coid": "x", "session": DAY1})
    a.broker.pos["B"] = {"qty": QTY - sold + 10, "avg_entry_price": px}
    b = a.eng.ledger.book(a.rid)
    total, other = sum(s.cost for s in b.holders("B")), b.sleeves[(OTHER, "B")].cost
    a.broker.pos["BN"] = {"qty": 20, "avg_entry_price": 10.0, "cost_basis": 200.0}
    a.ticks(a.open2, 0, 5)
    assert {s.strategy: s.qty for s in b.holders("BN")} == {MD: 20.0} and a.eng.account_clean and a.eng.kill is None
    assert b.sleeves[(OTHER, "B")].cost == other and b.sleeves[(MD, "BN")].origin == "spin_off:B"
    moved = b.sleeves[(MD, "BN")].cost
    assert moved == (0 if sold == QTY else 200) and sum(s.cost for s in b.holders("B")) == pytest.approx(total - moved)
    a.restart()
    again = a.eng.ledger.book(a.rid)
    assert {(k, s.qty, s.cost) for k, s in again.sleeves.items()} == {(k, s.qty, s.cost) for k, s in b.sleeves.items()}


def test_every_share_action_keeps_its_process_date_when_it_comes_after_the_ex_date():
    day = {"process_date": DAY2}
    block = {
        "spin_offs": [spin()],
        "stock_mergers": [{"acquiree_symbol": "C", "acquirer_symbol": "D", "acquiree_rate": 1, "acquirer_rate": 1,
                           "effective_date": EX, "id": "m", **day}],
        "cash_mergers": [{"acquiree_symbol": "E", "rate": 5, "effective_date": EX, "id": "c", **day}],
        "forward_splits": [{"symbol": "F", "new_rate": 2, "old_rate": 1, "ex_date": EX, "id": "f", **day}],
        "stock_and_cash_mergers": [{"acquiree_symbol": "G", "acquirer_symbol": "H", "effective_date": EX, "id": "g",
                                    **day}],
        "unit_splits": [{"old_symbol": "I", "new_symbol": "J", "effective_date": EX, "id": "i", **day}]}
    links = parse_links({"corporate_actions": block})
    assert len(links) == 6 and {(x.on, x.paid) for x in links} == {(EX, DAY2)}
    same = {k: [{**r, "process_date": EX} for r in v] for k, v in block.items()}
    assert {x.paid for x in parse_links({"corporate_actions": same})} == {""}


def test_the_stores_table_gives_the_process_date_and_keeps_a_row_by_it(tmp_path):
    read = store_actions(tmp_path, "spin_off", spin())
    late = date.fromisoformat(EX) + timedelta(days=read.LOOKBACK_DAYS + 5)
    for today in (date.fromisoformat(EX), late):
        (x,) = read(today, ["B"])
        assert (x.on, x.paid) == (EX, DAY2)
    assert read(date.fromisoformat(DAY2) + timedelta(days=read.LOOKBACK_DAYS + 1), ["B"]) == []


# ---------------------------------------------------------------- R18-ENGINE-1: Alpaca support applies it weeks late

def test_a_ticker_change_the_engine_reported_is_adopted_when_support_applies_it_weeks_later(tmp_path, monkeypatch):
    feed = Alpaca(name_changes=[rename(EX)])
    a = held(tmp_path, monkeypatch, feed, store=store_actions(tmp_path / "daily", "name_change", rename(EX)))
    assert [e["kind"] for e in said(a)] == ["symbol_change"], "the engine asked the owner to ask support"
    a.broker.pos["B2"] = a.broker.pos.pop("B")
    a.ticks(a.open2, 0, 30)
    assert shares(a) == {"A": 10.0, "B2": QTY} and len(said(a)) == 1 and a.eng.kill is None and a.eng.account_clean


def test_a_spin_off_the_engine_reported_is_adopted_weeks_later_also_when_the_parent_was_sold(tmp_path, monkeypatch):
    for sold in (False, True):
        root = tmp_path / str(sold)
        root.mkdir()
        rec = spin(paid=EX)
        a = held(root, monkeypatch, Alpaca(spin_offs=[rec]), *([("sell", QTY)] if sold else []),
                 store=store_actions(root / "daily", "spin_off", rec))
        assert [e["kind"] for e in said(a)] == ["spin_off"]
        a.broker.pos["BN"] = {"qty": QTY * 0.5, "avg_entry_price": 10.0, "cost_basis": 200.0}
        a.ticks(a.open2, 0, 30)
        assert shares(a)["BN"] == QTY * 0.5 and len(said(a)) == 1 and a.eng.kill is None


def test_an_old_record_the_engine_did_not_report_is_not_looked_for(tmp_path, monkeypatch):
    """No store: nothing was reported. As before, the last ten days only, and it is said."""
    feed = Alpaca(name_changes=[rename(EX)])
    a = held(tmp_path, monkeypatch, feed)
    assert said(a) == []
    a.broker.pos["B2"] = a.broker.pos.pop("B")
    a.ticks(a.open2, 0, 5)
    assert shares(a)["B"] == QTY and a.eng.entry_block() == "account not clean"
    assert "record of the last 10 days names no action" in said(a)[0]["why"]
    assert min(feed.starts) >= str(date.fromisoformat(DAY1) - timedelta(days=RecentActions.LOOKBACK_DAYS))


# ---------------------------------------------------------------- R18-ENGINE-2: a stock dividend's row is DIV / SDIV

def pay_as_documented(a, extra, net="0"):
    """docs.alpaca.markets: account activities, `DIV` with sub-type `SDIV` "Stock Dividend"; the activity stream: "For
    SDIV, add qty shares to the position", net_amount 0. (No real row was seen on the paper account.)"""
    a.broker.pos["B"]["qty"] = float(a.broker.pos["B"]["qty"]) + extra
    a.broker.non_trade.append({"activity_type": "DIV", "activity_sub_type": "SDIV", "id": "row1", "date": DAY2,
                               "created_at": f"{DAY2}T09:00:00Z", "net_amount": net, "qty": str(extra),
                               "per_share_amount": "1.05", "status": "executed", "currency": "USD", "symbol": "B"})


@pytest.mark.parametrize("sold", [0, 20])
def test_a_stock_dividend_paid_as_alpaca_documents_it_is_booked_as_shares(tmp_path, monkeypatch, sold):
    a = between(tmp_path, monkeypatch, *([("sell", sold)] if sold else []))
    pay_as_documented(a, 2)
    a.ticks(a.open2, 0, 30)
    (s,) = splits(a)
    assert (s["ref"], s["ratio"]) == (KEY, 1.05) and shares(a)["B"] == QTY + 2 - sold and agree(a)
    assert a.eng.ledger.book(a.rid).dividends_total == 0
    a.ticks(a.open2, 30, 390)
    assert len(splits(a)) == 1 and agree(a)


def test_it_does_not_close_the_stocks_open_cash_dividend(tmp_path, monkeypatch):
    """CBSH: cash 0.275 and 5% in shares went ex together on 2 Dec 2025."""
    a = between(tmp_path, monkeypatch)
    a.eng._book_dividend_by(a.eng.ledger.book(a.rid), "B", EX, 0.275 * QTY, {MD: 1.0}, "exdiv:B:x:0.275:0")
    a.eng.journal.append("div_accrual", {"ref": "exdiv:B:x:0.275:0", "symbol": "B", "ex_date": EX, "pay_date": DAY2,
                                         "per_share": 0.275, "amount": 0.275 * QTY, "run_id": a.rid, "by": {MD: 1.0}})
    pay_as_documented(a, 2)
    a.ticks(a.open2, 0, 5)
    assert not splits(a, "div_paid") and said(a, "dividend_difference") == [] and len(splits(a)) == 1
    assert a.eng.ledger.book(a.rid).dividends_total == pytest.approx(11.0) and agree(a)


def test_a_share_row_without_a_record_is_said_and_is_never_cash():
    row = {"activity_type": "DIV", "activity_sub_type": "SDIV", "id": "r", "symbol": "B", "date": DAY2, "qty": "2",
           "net_amount": "63.5"}
    unbooked = []
    assert actions_from_activities([row], {"B": 40.0}, {"B": 42.0}, announced={}, unbooked=unbooked) == []
    assert [x[0] for x in unbooked] == ["B"]
    cash = {**row, "activity_sub_type": "CDIV"}
    assert [(x.kind, x.amount) for x in actions_from_activities([cash], {}, {}, announced={})] == [("dividend", 63.5)]


# ---------------------------------------------------------------- R18-ENGINE-3: two equal dividends of one ex-date

def test_two_equal_dividends_of_one_day_are_both_booked_and_the_second_says_so(tmp_path, monkeypatch):
    """F paid 0.15 regular and 0.15 special on 18 Feb 2025: never dropped by guess."""
    a = between(tmp_path, monkeypatch)
    row = {"ex_date": DAY2, "payable_date": "2026-08-14", "process_date": "2026-08-14", "symbol": "B"}
    rows = [{**row, "rate": 0.15, "id": "1", "special": False}, {**row, "rate": 0.15, "id": "2", "special": True},
            {**row, "rate": 0.2, "id": "3", "special": True}]

    class Data:
        def get(self, path, params):
            return {"corporate_actions": {"cash_dividends": rows}, "next_page_token": None}
    a.eng.ex_dividends = ExDateDividends(Data())
    a.ticks(a.open2, 0, 3)
    notes = [e["note"] for e in said(a, "dividend_booked")]
    assert a.eng.ledger.book(a.rid).dividends_total == pytest.approx(0.5 * QTY)
    assert [bool(n) for n in notes] == [False, True, False] and "two dividends of $0.15 a share" in notes[1]


# ---------------------------------------------------------------- R18-ENGINE-4: two records of one day

def hon(spin_rate=0.5):
    return Alpaca(
        reverse_splits=[{"ex_date": DAY2, "id": "r", "new_cusip": "438516205", "new_rate": 1, "old_cusip": "438516106",
                         "old_rate": 2, "payable_date": DAY2, "process_date": DAY2, "record_date": DAY2,
                         "symbol": "B"}],
        spin_offs=[spin(ex=DAY2, new_rate=spin_rate)])


@pytest.mark.parametrize("bn,taken_over", [(20, False), (20, True), (10, False), (15, False), (40, False)])
def test_a_spin_off_on_the_day_of_a_reverse_split_goes_by_the_shares_of_before_or_after_it(tmp_path, monkeypatch, bn,
                                                                                           taken_over):
    """HON, 29 Jun 2026: 1 for 2, and 0.5 HONA for each OLD share: 40 become 20, and 20 HONA come. 10 is the ratio on
    the new count; anything else is not booked."""
    a = held(tmp_path, monkeypatch, hon())
    if taken_over:  # a holding whose fills do not tell since when it was held
        monkeypatch.setattr(a.eng, "_all_bought", lambda *args: False)
    a.broker.pos["B"]["qty"] = QTY / 2
    a.broker.pos["BN"] = {"qty": bn, "avg_entry_price": 10.0, "cost_basis": 10.0 * bn}
    a.broker.non_trade.append({"activity_type": "SPLIT", "id": "row1", "date": DAY2, "symbol": "B",
                               "qty": str(-QTY / 2)})
    a.ticks(a.open2, 0, 30)
    if bn in (10, 20):
        assert shares(a) == {"B": QTY / 2, "A": 10.0, "BN": bn} and said(a) == []
        assert a.eng.kill is None and a.eng.account_clean
    else:
        assert "BN" not in shares(a) and a.eng.entry_block() and "the venue credited" in said(a)[0]["why"]


CASH = {"acquiree_cusip": "92556H206", "acquiree_symbol": "B", "acquirer_cusip": "69932A204", "acquirer_symbol": "BN",
        "effective_date": DAY2, "id": "c", "process_date": DAY2, "rate": 15}
STOCK = {"acquiree_cusip": "92556H206", "acquiree_rate": 1, "acquiree_symbol": "B", "acquirer_rate": 1,
         "acquirer_symbol": "BN", "effective_date": DAY2, "id": "m", "process_date": DAY2}


def para(tmp_path, monkeypatch, new=0, paid=None, **block):
    """PARA to PSKY, 7 Aug 2025: $15 in cash for who chose it, else one PSKY a share, both on record."""
    a = held(tmp_path, monkeypatch, Alpaca(**(block or {"cash_mergers": [CASH], "stock_mergers": [STOCK]})))
    a.cash0 = a.eng.ledger.book(a.rid).cash
    a.broker.pos.pop("B")
    show(a, new, paid)
    a.ticks(a.open2, 0, 5)
    return a


def show(a, new=0, paid=None):
    if new:
        a.broker.pos["BN"] = {"qty": new, "avg_entry_price": 10.0}
    if paid:
        a.broker.non_trade += [
            {"activity_type": "MA", "id": "ma1", "date": DAY2, "symbol": "B", "qty": str(-QTY), "net_amount": "0"},
            {"activity_type": "MA", "id": "ma2", "date": DAY2, "symbol": "B", "qty": "0", "net_amount": str(paid)}]


def merged(a):
    return len(said(a, "cash_merger_booked")), len(said(a, "symbol_change_adopted"))


def test_of_two_mergers_on_record_the_one_in_shares_is_booked_when_the_shares_are_there(tmp_path, monkeypatch):
    a = para(tmp_path, monkeypatch, new=QTY)
    b = a.eng.ledger.book(a.rid)
    assert merged(a) == (0, 1) and shares(a) == {"A": 10.0, "BN": QTY} and b.cash == a.cash0 and said(a) == []


def test_of_two_mergers_on_record_the_cash_one_is_booked_when_the_cash_is_there(tmp_path, monkeypatch):
    a = para(tmp_path, monkeypatch, paid=15 * QTY)
    assert merged(a) == (1, 0) and "B" not in shares(a) and "BN" not in shares(a) and said(a) == []
    assert said(a, "cash_merger_booked")[0]["cash"] == 15 * QTY


@pytest.mark.parametrize("new,paid,word", [(0, None, "neither"), (0, 100.0, "neither"), (QTY, 15 * QTY, "both")])
def test_of_two_mergers_on_record_none_is_booked_while_the_broker_does_not_show_which(tmp_path, monkeypatch, new, paid,
                                                                                      word):
    a = para(tmp_path, monkeypatch, new, paid)
    (e,) = said(a)
    assert merged(a) == (0, 0) and shares(a)["B"] == QTY and f"the broker shows {word}" in e["why"]
    assert a.eng.entry_block()
    if word == "neither" and not paid:  # it comes later: read again, and booked then
        show(a, new=QTY)
        a.ticks(a.open2, 5, 15)
        assert merged(a) == (0, 1) and shares(a) == {"A": 10.0, "BN": QTY}


def test_a_part_in_shares_is_booked_by_no_record(tmp_path, monkeypatch):
    a = para(tmp_path, monkeypatch, new=QTY / 2, paid=15 * QTY / 2)
    assert merged(a) == (0, 0) and shares(a)["B"] == QTY and "ratio gives 40" in said(a)[0]["why"]


def test_one_cash_merger_under_two_ids_is_booked_once(tmp_path, monkeypatch):
    """TGNA, 20 Mar 2026. Alone on record, a cash merger is booked before its cash shows, as ever."""
    a = para(tmp_path, monkeypatch, cash_mergers=[{**CASH, "id": "c1"}, {**CASH, "id": "c2"}])
    assert merged(a) == (1, 0) and said(a, "cash_merger_booked")[0]["cash"] == 15 * QTY


# ---------------------------------------------------------------- a cash merger on record, and the stock sold at market

def undone(tmp_path, monkeypatch, on, reported=True):
    """A cash merger of B at $150 since `on`; Alpaca has not applied it, the venue still holds B."""
    rec = {**CASH, "rate": 150, "effective_date": on, "process_date": on}
    a = held(tmp_path, monkeypatch, Alpaca(cash_mergers=[rec]),
             store=store_actions(tmp_path / "daily", "cash_merger", rec) if reported else None)
    assert [e["kind"] for e in said(a)] == (["cash_merger"] if reported else []) and shares(a)["B"] == QTY
    return a


def sell_at_market(a, coid, activity=True):
    """The 40 B sold at the venue by somebody else than the engine, before DAY2's open."""
    a.broker.orders["w1"] = {"id": "w1", "client_order_id": coid, "symbol": "B", "side": "sell", "qty": str(QTY),
                             "filled_qty": str(QTY), "filled_avg_price": "101.0", "status": "filled", "type": "market",
                             "time_in_force": "day", "created_at": f"{DAY2}T13:00:00Z", "legs": []}
    a.broker.pos.pop("B")
    if activity:
        sale_shows(a)


def sale_shows(a):
    a.broker.fills.append({"id": f"{DAY2}::w1", "activity_type": "FILL", "order_id": "w1", "symbol": "B",
                           "side": "sell", "qty": str(QTY), "price": "101.0", "transaction_time": f"{DAY2}T13:00:00Z"})


def b_sales(a):
    return [(x["qty"], x["px"], x.get("reason")) for *_, x in a.eng.journal.entries(kinds=("fill",))
            if x["side"] == "sell" and x["symbol"] == "B"]


FAILSAFE_ID = "kbdm-intraday-B-20260804-x.g1"
OLD, RECENT = EX, "2026-07-31"


@pytest.mark.parametrize("on,reported", [(OLD, True), (RECENT, False)])
def test_a_fail_safes_sale_is_booked_at_its_own_price_not_as_the_cash_merger_on_record(tmp_path, monkeypatch, on,
                                                                                       reported):
    a = undone(tmp_path, monkeypatch, on, reported)
    n = len(said(a))
    sell_at_market(a, FAILSAFE_ID)
    a.ticks(a.open2, 0, 30)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and said(a, "cash_merger_booked") == []
    assert "B" not in shares(a) and len(said(a)) == n and a.eng.kill is None and a.eng.account_clean


@pytest.mark.parametrize("on,reported", [(OLD, True), (RECENT, False)])
def test_a_sale_by_hand_is_never_booked_as_the_cash_merger_on_record(tmp_path, monkeypatch, on, reported):
    a = undone(tmp_path, monkeypatch, on, reported)
    sell_at_market(a, "by-hand")
    a.ticks(a.open2, 0, 390)
    assert b_sales(a) == [] and shares(a)["B"] == QTY and said(a, "cash_merger_booked") == []
    assert "a sale of 40 B at $101.0 (order w1), which explains the missing shares" in said(a)[-1]["why"]
    assert a.eng.kill == "drift" and [(d.kind, d.symbol) for d in a.eng.recon.last.diffs if d.kind == "foreign_fill"]


def test_a_sale_whose_fill_comes_late_is_not_booked_as_the_merger_the_engine_reported(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, OLD)
    sell_at_market(a, FAILSAFE_ID, activity=False)
    a.ticks(a.open2, 0, 10)
    assert b_sales(a) == [] and "the broker shows no payment for it yet" in said(a)[-1]["why"]
    sale_shows(a)
    a.ticks(a.open2, 10, 30)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and said(a, "cash_merger_booked") == []


def test_a_merger_support_applies_late_waits_for_its_payment_row_and_is_booked_once(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, OLD)
    a.broker.pos.pop("B")
    a.ticks(a.open2, 0, 10)
    assert b_sales(a) == [] and a.eng.entry_block()
    assert [e["why"].split(": ", 1)[1] for e in said(a)[1:]] == [
        "the broker shows no payment for it yet (no MA row): booked when it does"], "said once"
    b = a.eng.ledger.book(a.rid)
    assert a.eng._adopt_actions(b, date.fromisoformat(DAY2))[0] == "cash_due", "a run's end waits for it"
    show(a, paid=150 * QTY)
    a.ticks(a.open2, 10, 60)
    assert b_sales(a) == [(QTY, 150.0, "cash_merger")] and len(said(a, "cash_merger_booked")) == 1
    assert len(said(a)) == 2 and a.eng.account_clean and a.eng.entry_block() is None


def test_a_payment_row_books_the_merger_also_beside_an_older_sale_nobody_booked(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, RECENT, reported=False)
    sell_at_market(a, "by-hand")
    show(a, paid=150 * QTY)  # Alpaca removed all 40: the sale was of other shares
    a.ticks(a.open2, 0, 5)
    assert b_sales(a) == [(QTY, 150.0, "cash_merger")]


def test_with_the_brokers_fills_unreadable_no_cash_merger_is_booked(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, RECENT, reported=False)
    sell_at_market(a, FAILSAFE_ID)
    real = a.broker.activities

    def down(after=None, types=("FILL",)):
        if "FILL" in types:
            raise BrokerError(503, "down")
        return real(after, types)
    with monkeypatch.context() as m:
        m.setattr(a.broker, "activities", down)
        a.ticks(a.open2, 0, 5, catch=True)
    assert b_sales(a) == [] and "could not be read" in said(a)[-1]["why"]
    a.ticks(a.open2, 5, 30)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")]


BOTH = {"acquiree_symbol": "B", "acquirer_symbol": "BN", "acquiree_rate": 1, "acquirer_rate": 0.5, "cash_rate": 5,
        "effective_date": DAY2, "id": "sc", "process_date": DAY2}


@pytest.mark.parametrize("other", [{"stock_mergers": [STOCK]}, {"stock_and_cash_mergers": [BOTH]}])
def test_flatten_and_stop_waits_while_the_broker_shows_neither_of_two_mergers(tmp_path, monkeypatch, other):
    a = para(tmp_path, monkeypatch, cash_mergers=[CASH], **other)
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9", "applied_at": None})

    def stop(k0, k1):
        for k in range(k0, k1):
            a.eng.apply_commands()
            a.ticks(a.open2, k, k + 1)
    stop(5, 15)
    assert [e.get("state") for e in said(a, "command_waiting") if e.get("state")] == ["shares_due"]
    assert a.eng.run is not None and shares(a)["B"] == QTY
    show(a, paid=15 * QTY)
    stop(15, 30)
    assert merged(a) == (1, 0) and a.eng.run is None and said(a, "run_ended_unchecked") == []


# ------------------------------------------------ the fail-safe's sale while the engine runs, or not booked

def flatten_and_stop(a, k0, k1):
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9", "applied_at": None})
    for k in range(k0, k1):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)


def test_a_fail_safes_sale_seen_beside_a_merger_is_booked_at_once_and_flatten_and_stop_leaves_nothing(tmp_path,
                                                                                                      monkeypatch):
    a = undone(tmp_path, monkeypatch, OLD)
    a.ticks(a.open2, 0, 20)
    fill(a, "sell", 10, DAY2, "A")  # B is all the run has
    cash, rid = a.eng.ledger.book(a.rid).cash, a.rid
    sell_at_market(a, FAILSAFE_ID)
    flatten_and_stop(a, 20, 26)
    b = a.eng.ledger.book(rid)
    assert a.eng.run is None and b_sales(a) == [(QTY, 101.0, "fail-safe sale")]
    assert b.qty_by_symbol().get("B", 0) == 0 and said(a, "run_ended_unchecked") == []
    assert sum(x["qty"] * x["px"] for *_, x in a.eng.journal.entries(kinds=("fill",)) if x["symbol"] == "B"
               and x["side"] == "sell") == 101 * QTY and b.cash >= cash + 101 * QTY


def test_a_fail_safes_sale_in_the_session_is_booked_with_no_order_of_the_run_live_and_once(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, OLD)
    a.ticks(a.open2, 0, 20)
    n = len(said(a))
    sell_at_market(a, FAILSAFE_ID)
    a.ticks(a.open2, 20, 23)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and len(said(a)) == n
    a.restart()
    a.ticks(a.open2, 23, 60)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and a.eng.account_clean and a.eng.kill is None


def test_a_fail_safes_sale_that_cannot_be_booked_is_said_and_the_runs_end_waits(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, OLD)
    a.ticks(a.open2, 0, 20)
    sell_at_market(a, FAILSAFE_ID)
    n, om = len(said(a)), a.eng.daily._manager()
    with monkeypatch.context() as m:
        m.setattr(om, "book_failsafe_sale", lambda *args, **kw: [])
        flatten_and_stop(a, 20, 32)
        assert a.eng.run is not None and b_sales(a) == []
        assert [e["why"].split(": ", 1)[1] for e in said(a)[n:]] == [
            "the books do not have a sale of 40 B at $101.0 (order w1), which explains the missing shares. The engine "
            "books it by itself and could not yet: tried again"], "once a session"
    for k in range(32, 40):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)
    assert a.eng.run is None and b_sales(a) == [(QTY, 101.0, "fail-safe sale")]


def test_a_smaller_sale_by_hand_does_not_explain_all_the_missing_shares(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, RECENT, reported=False)
    sell_at_market(a, "by-hand", activity=False)
    a.broker.fills.append({"id": f"{DAY2}::w1", "activity_type": "FILL", "order_id": "w1", "symbol": "B",
                           "side": "sell", "qty": "5", "price": "101.0", "transaction_time": f"{DAY2}T13:00:00Z"})
    a.ticks(a.open2, 0, 10)
    assert b_sales(a) == [] and said(a)[-1]["why"].endswith(
        "a sale of 5 B at $101.0 (order w1), which explains at most 5 of the 40 missing shares")


# ------------------------------------------------ Alpaca's payment rows, older than ten days or unreadable

def test_a_payment_row_older_than_ten_days_books_the_merger_once(tmp_path, monkeypatch):
    """The engine was down, or read no answer, for the ten days after Alpaca applied it."""
    a = undone(tmp_path, monkeypatch, OLD)
    a.broker.pos.pop("B")
    show(a, paid=150 * QTY)
    monkeypatch.setattr(a.eng, "_run_started", lambda: a.open1 - timedelta(days=30))
    for r in a.broker.non_trade:
        if r["activity_type"] == "MA":
            r["date"] = OLD
    a.ticks(a.open2, 0, 30)
    assert b_sales(a) == [(QTY, 150.0, "cash_merger")] and len(said(a, "cash_merger_booked")) == 1


def test_an_old_payment_row_is_not_for_shares_bought_after_it(tmp_path, monkeypatch):
    """Booked then; the ticker is bought again, and sold by hand: the old row is not booked a second time."""
    a = undone(tmp_path, monkeypatch, OLD)
    monkeypatch.setattr(a.eng, "_run_started", lambda: a.open1 - timedelta(days=30))
    b = a.eng.ledger.book(a.rid)
    for s in b.holders("B"):
        s.opened = "2026-07-23"
    show(a, paid=150 * QTY)
    for r in a.broker.non_trade:
        if r["activity_type"] == "MA":
            r["date"] = OLD
    sell_at_market(a, "by-hand")
    a.ticks(a.open2, 0, 30)
    assert b_sales(a) == [] and said(a, "cash_merger_booked") == []


def test_unreadable_payment_rows_are_not_called_no_payment(tmp_path, monkeypatch):
    a = undone(tmp_path, monkeypatch, OLD)
    a.broker.pos.pop("B")
    real = a.broker.activities

    def down(after=None, types=("FILL",)):
        if types == ("MA",):
            raise BrokerError(503, "down")
        return real(after, types)
    with monkeypatch.context() as m:
        m.setattr(a.broker, "activities", down)
        a.ticks(a.open2, 0, 10)
    assert b_sales(a) == [] and said(a)[-1]["why"].endswith(
        ": the broker's payment rows (MA) could not be read: read again")
