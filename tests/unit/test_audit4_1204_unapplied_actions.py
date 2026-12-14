"""#1204 (audit 4, E-12): symbol changes, mergers and spin-offs were adopted only from what the venue shows
(`_adopt_actions`), and the paper venue applies none. Now any such action on record for a held stock, from Alpaca's
record or the daily store's action table (`live_daily.StoreActions`, the data lane's merger and removal actions),
that the venue has not applied after UNAPPLIED_AFTER_SESSIONS weekdays raises one owner event (journalled once) and
holds buys of that stock (`LiveDaily._ca_cut`) until the venue applies it."""

from __future__ import annotations

import json
from datetime import date

from kaibot.engine import live_daily as ld
from kaibot.engine.corp_guard import Link
from kaibot.engine.corporate import CorporateActions
from kaibot.engine.journal import Journal
from kaibot.engine.ledger import Ledger
from kaibot.engine.live_daily import StoreActions
from kaibot.engine.targets import Target
from kaibot.ingest.daily_bars import actions_path, actions_table

TODAY = date(2026, 12, 16)  # a Wednesday


def _row(**kw):
    base = {"key": kw.get("symbol"), "symbol": None, "type": None, "ex_date": None, "ratio": float("nan"),
            "cash": float("nan"), "special": False, "foreign": False, "process_date": None, "record_date": None,
            "payable_date": None, "cusip": "", "id": "", "dup": False, "raw": "{}"}
    return {**base, **kw}


def test_the_store_source_reads_the_actions_of_held_symbols_up_to_today(tmp_path):
    rows = [
        _row(symbol="OLD", type="name_change", ex_date=date(2026, 12, 10), id="n1",
             raw=json.dumps({"old_symbol": "OLD", "new_symbol": "NEW"})),
        _row(symbol="NEW", type="name_change", ex_date=date(2026, 12, 10), id="n1",
             raw=json.dumps({"old_symbol": "OLD", "new_symbol": "NEW"})),
        _row(symbol="CM", type="cash_merger", ex_date=date(2026, 12, 11), cash=42.5, id="c1"),
        _row(symbol="SM", type="stock_merger", ex_date=date(2026, 12, 11), ratio=0.5, id="s1",
             raw=json.dumps({"acquiree_symbol": "SM", "acquirer_symbol": "ACQ"})),
        _row(symbol="CM", type="cash_merger", ex_date=date(2026, 12, 18), cash=1.0, id="later"),  # after today
        _row(symbol="CM", type="cash_merger", ex_date=date(2026, 12, 11), cash=42.5, id="c2", dup=True),
        _row(symbol="CM", type="cash_dividend", ex_date=date(2026, 12, 11), cash=0.5, id="d1"),
        _row(symbol="XX", type="worthless_removal", ex_date=date(2026, 12, 11), id="w1"),
    ]
    import pyarrow.parquet as pq

    pq.write_table(actions_table(rows), actions_path(tmp_path))
    got = StoreActions(tmp_path)(TODAY, ["OLD", "NEW", "CM", "SM"])
    assert sorted((x.kind, x.symbol, x.new_symbol, x.on, x.ratio, x.ref) for x in got) == [
        ("cash_merger", "CM", "", "2026-12-11", 42.5, "store-ca:c1"),
        ("stock_merger", "SM", "ACQ", "2026-12-11", 0.5, "store-ca:s1"),
        ("symbol_change", "OLD", "NEW", "2026-12-10", None, "store-ca:n1"),
    ]
    assert StoreActions(tmp_path / "none")(TODAY, ["CM"]) == []


class Store:
    def __init__(self):
        self.events = []

    def event(self, kind, body, rid=None):
        self.events.append((kind, body))


class Broker:
    def __init__(self, pos):
        self.pos = pos

    def positions(self):
        return self.pos


class Eng(CorporateActions):
    def __init__(self, links, pos):
        self.journal = Journal(":memory:")
        self.store, self.broker = Store(), Broker(pos)
        self.recent_actions = None
        self.store_actions = (lambda today, syms: links) if not isinstance(links, Exception) else self._raise
        self.err = links

    def _raise(self, today, syms):
        raise self.err

    def _rid(self):
        return 1


def book():
    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": 1000.0})
    led.apply("fill", {"run_id": 1, "strategy": "s", "symbol": "CM", "side": "buy", "qty": 10, "px": 40.0,
                       "fees": 0.0})
    return led.book(1)


CM = Link("cash_merger", "CM", "", "2026-12-11", 42.5, "store-ca:c1")


def _said(e):
    return [b for k, b in e.store.events if k == "corporate_action_not_adopted"]


def test_an_unapplied_cash_merger_raises_one_event_and_holds_buys():
    e = Eng([CM], {"CM": {"qty": "10"}})
    e._unapplied_actions(book(), TODAY)
    (ev,) = _said(e)
    assert ev["symbol"] == "CM" and ev["source"] == "store" and "Alpaca support" in ev["action"]
    assert set(e._ca_unapplied) == {"CM"}
    assert len([x for *_, x in e.journal.entries(kinds=("ca_unapplied",))]) == 1
    e._unapplied_actions(book(), TODAY)  # the next read: still held, said once
    assert len(_said(e)) == 1 and set(e._ca_unapplied) == {"CM"}


def test_an_action_the_venue_applied_or_too_recent_raises_nothing():
    e = Eng([CM], {"CM": {"qty": "10"}})
    e._unapplied_actions(book(), date(2026, 12, 14))  # Friday 11 Dec to Monday 14 Dec: one weekday
    assert _said(e) == [] and e._ca_unapplied == {}
    e = Eng([CM], {})  # the old symbol is gone at the venue: applied (adopted by _adopt_actions)
    e._unapplied_actions(book(), TODAY)
    assert _said(e) == [] and e._ca_unapplied == {}
    spin = Link("spin_off", "CM", "SP", "2026-12-11", 0.2, "store-ca:sp")
    e = Eng([spin], {"CM": {"qty": "10"}, "SP": {"qty": "2"}})  # the spin-off's shares are at the venue
    e._unapplied_actions(book(), TODAY)
    assert _said(e) == []


def test_the_hold_ends_when_the_venue_applies_it_and_survives_a_failed_read():
    e = Eng([CM], {"CM": {"qty": "10"}})
    e._unapplied_actions(book(), TODAY)
    assert set(e._ca_unapplied) == {"CM"}
    e.store_actions = e._raise
    e.err = RuntimeError("store unreadable")
    e._unapplied_actions(book(), TODAY)
    assert set(e._ca_unapplied) == {"CM"}  # a failed read keeps the hold
    e.store_actions = lambda today, syms: [CM]
    e.broker.pos = {}
    e._unapplied_actions(book(), TODAY)
    assert e._ca_unapplied == {}


def test_the_daily_path_buys_nothing_of_an_unapplied_stock_and_sells_as_before():
    events = []
    d = ld.LiveDaily.__new__(ld.LiveDaily)
    unapplied = {"CM": "cash merger of 2026-12-11 not applied by the venue"}
    d.account = type("A", (), {"ca_unapplied": lambda self: unapplied})()
    d.ca, d.event = None, lambda kind, body: events.append((kind, body))
    targets = [Target("s", "CM", 20, "buy"), Target("s", "B", 5, "buy"), Target("s", "C", 0, "sell")]
    held = {"CM": (10.0, None), "C": (3.0, None)}
    left, note = d._ca_cut("s", TODAY, date(2026, 12, 15), targets, held)
    assert [t.symbol for t in left] == ["B", "C"]
    assert note["ca_skipped"][0][:2] == ["CM", "unapplied"]
    assert [k for k, _ in events] == ["multi_day_ca_skip"]
    keep = [Target("s", "CM", 10, "buy"), Target("s", "CM", 4, "resize")]  # no add: a kept or cut holding passes
    left, note = d._ca_cut("s", TODAY, date(2026, 12, 15), keep, held)
    assert left == keep and note == {}
