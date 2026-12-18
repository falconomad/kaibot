"""#1593 E46-9 (audit 6). Written before the fix.

Alpaca's record of the recent actions (`RecentActions`) did not ask for `stock_and_cash_merger` or `unit_split`. When
the venue applied one to a held stock, the old symbol was gone, new shares (and cash) appeared, and
`_adopt_actions` found no link: it booked nothing and wrote no event (its "not adopted" event needs a link). The old
sleeve stayed in the ledger, its sale refused every day. Now both kinds are read and said "not adopted" (the
engine does not book them: the owner decides), and a held symbol gone from the venue with no record at all is said
too."""

from __future__ import annotations

from test_corporate_actions_engine import Feed, Held, _kinds
from test_failsafe_drills import DAY2, MD, QTY

from kaibot.engine import corp_guard
from kaibot.engine.corp_guard import Link, parse_links

SCM = {"stock_and_cash_mergers": [{"id": "m1", "acquiree_symbol": "B", "acquiree_rate": 1, "acquirer_symbol": "BQ",
                                   "acquirer_rate": 0.5, "cash_rate": 3.0, "effective_date": DAY2,
                                   "process_date": DAY2}]}
UNIT = {"unit_splits": [{"id": "u1", "old_symbol": "B", "old_rate": 1, "new_symbol": "BU", "new_rate": 1,
                         "alternate_symbol": "BW", "alternate_rate": 0.5, "effective_date": DAY2,
                         "process_date": DAY2}]}


def test_e46_9_the_record_asks_for_both_kinds():
    types = corp_guard.RecentActions.TYPES.split(",")
    assert "stock_and_cash_merger" in types and "unit_split" in types


def test_e46_9_both_kinds_are_parsed():
    assert parse_links({"corporate_actions": SCM}) == [Link("stock_and_cash_merger", "B", "BQ", DAY2, 0.5,
                                                            "alpaca-ca:m1")]
    assert parse_links({"corporate_actions": UNIT}) == [Link("unit_split", "B", "BU", DAY2, 1.0, "alpaca-ca:u1")]


def _venue_replaces_b(a, new: str, qty: float):
    a.broker.pos.pop("B")
    a.broker.pos[new] = {"qty": qty, "avg_entry_price": a.b_px}


def _not_adopted(a):
    return [e["payload"] for e in a.store.tables["event"] if e["type"] == "corporate_action_not_adopted"]


def test_e46_9_a_stock_and_cash_merger_the_venue_applied_is_said(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SCM))
    a.hold()
    _venue_replaces_b(a, "BQ", QTY / 2)
    a.ticks(a.open2, 0, 2)
    assert (MD, "B") in a.eng.ledger.book(a.rid).sleeves  # not booked: the owner decides
    (ev,) = [e for e in _not_adopted(a) if e["kind"] == "stock_and_cash_merger"]
    assert ev["symbol"] == "B" and ev["new_symbol"] == "BQ"


def test_e46_9_a_unit_split_the_venue_applied_is_said(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(UNIT))
    a.hold()
    _venue_replaces_b(a, "BU", QTY)
    a.ticks(a.open2, 0, 2)
    assert [e["kind"] for e in _not_adopted(a)] == ["unit_split"]


def test_e46_9_a_held_symbol_gone_with_no_record_is_said(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed({}))
    a.hold()
    _venue_replaces_b(a, "BZ", QTY)
    a.ticks(a.open2, 0, 2)
    assert "corporate_action_not_adopted" in _kinds(a)
    (ev,) = _not_adopted(a)
    assert ev["symbol"] == "B" and ev["kind"] == "unknown"
