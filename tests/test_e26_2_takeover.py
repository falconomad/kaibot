"""E26-2 (audit 6, #1534): a takeover with a fresh journal (docs/ops/ledger.md "Taking over") imports the multi-day
book from Supabase's ledger rows. Before the fix the new engine held the run's stocks as foreign shares: no rule
exit, a drawdown stop that measured an empty book, a "Flatten and stop" that sold nothing.

Each test: the old engine holds 40 B over DAY1's close (its ledger rows and its heartbeat are in the store, which is
Supabase here); then the Mac dies and a new engine starts on the same store with an EMPTY journal."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from test_failsafe_drills import DAY1, MD, QTY
from test_live_daily_engine import DailyAccount
from test_m9_flatten_stop import _cmd, _row

from kaibot.engine import takeover
from kaibot.engine.journal import Journal, JournalStore
from kaibot.engine.live_daily import exit_kind as live_daily_exit_kind


def _old_engine_holds_b(tmp_path, monkeypatch, **kw) -> DailyAccount:
    a = DailyAccount(tmp_path, monkeypatch, view=False, **kw)
    a.day1()
    a.eng._book_line_marked()
    a.store.upsert("heartbeat", {"process": "engine", "ts": a.clock().isoformat(), "detail": {
        "journal": {"id": a.eng.journal.journal_id, "seq": a.eng.journal.last_seq()},
        "multi_day": {"book_line": dict(a.eng.book_line)}}}, "process")
    return a


def _take_over(a: DailyAccount, tmp_path):
    """The documented takeover: the old file moved aside, a new engine with no journal on the same Supabase."""
    old = a.eng
    old.journal.close()
    a.jpath = tmp_path / "new_host_journal.sqlite"
    a.eng = a.engine()
    a.quiet(a.eng)
    assert a.eng.ledger.book(a.rid) is None and not list(a.eng.journal.entries(kinds=("md_book_peak",)))
    a.eng.startup()
    return old


def test_E26_2_a_fresh_journal_imports_the_book_as_of_the_last_close(tmp_path, monkeypatch):
    a = _old_engine_holds_b(tmp_path, monkeypatch)
    ob = a.eng.ledger.book(a.rid)
    want = (ob.closes[-1].close_equity, ob.closes[-1].close_equity_venue, ob.cash, a.eng._book_peak(a.rid),
            ob.strategy_pnl([MD]))
    real = a.broker.account
    a.broker.account = lambda: {**real(), "cash": "90000.00"}  # Alpaca reports the account's cash
    _take_over(a, tmp_path)
    b = a.eng.ledger.book(a.rid)
    sl = b.sleeves[(MD, "B")]
    assert sl.qty == QTY and sl.mark == pytest.approx(ob.closes[-1].positions[0]["mark"], abs=1e-4)
    assert b.closes[-1].close_equity == pytest.approx(want[0], abs=0.01)
    assert b.closes[-1].close_equity_venue == pytest.approx(want[1], abs=0.01)
    assert b.equity({}) == pytest.approx(want[0], abs=0.01)  # the next close goes on from the imported one
    assert b.cash == pytest.approx(want[2], abs=0.01)
    assert b.strategy_pnl([MD]) == pytest.approx(want[4], abs=0.05)  # the book's P&L: what its stop measures
    assert a.eng._book_peak(a.rid) == pytest.approx(want[3], abs=0.01)  # the old engine's peak, from its heartbeat
    (rec,) = [x for *_, x in a.eng.journal.entries(kinds=("takeover_import",))]
    assert rec["matches_broker"] and rec["differences"] == {} and rec["peak_source"] == "heartbeat"
    # every share matches: the cash check has its baseline again, and it finds no difference
    assert b.broker_cash0 == pytest.approx(90_000.0 - (b.cash - b.amount), abs=0.01)
    # the account guard and the reconciliation know the shares: buys are allowed again
    assert a.eng.account_clean and a.eng.recon.check("test").diffs == []
    assert "B" in a.eng.daily.account.held(MD)  # what the target loop's exits sell from


def test_E26_2_flatten_and_stop_sells_the_imported_book(tmp_path, monkeypatch):
    a = _old_engine_holds_b(tmp_path, monkeypatch)
    _take_over(a, tmp_path)
    a.ticks(a.open2, 0, 10)
    _cmd(a.store, "flatten_and_stop", {}, "k-take")
    a.eng.apply_commands()
    assert len(a.sells("B")) == 1 and float(a.sells("B")[0]["qty"]) == QTY
    a.ticks(a.open2, 10, 12)
    a.eng.apply_commands()
    assert _row(a.store, "k-take")["applied_at"] is not None and a.eng.run is None
    assert "B" not in a.broker.pos and not a.stop_b(), "the shares are sold before the run ends"


def test_E26_2_the_book_drawdown_stop_fires_on_the_imported_book(tmp_path, monkeypatch):
    """B opens DAY2 5% lower (above its resting stop at 90%): the imported book's own end (1% here) sells it."""
    a = _old_engine_holds_b(tmp_path, monkeypatch, gap_b=0.95, book_end=1.0)
    _take_over(a, tmp_path)
    a.ticks(a.open2, 0, 4)
    ends = [b for *_, b in a.eng.journal.entries(kinds=("md_book_end",))]
    assert len(ends) == 1 and ends[0]["drawdown_pct"] >= 1.0
    assert a.sells("B") and "B" not in a.broker.pos and a.eng.daily.account.book_ended()
    assert (MD, "B") not in a.eng.ledger.book(a.rid).sleeves and a.eng.kill is None  # the sale is booked


def test_E26_2_the_old_engines_own_stop_is_adopted_and_its_fill_is_the_sleeves_sale(tmp_path, monkeypatch):
    """B opens DAY2 30% lower: the stop the old engine's order manager left resting fills at the open. The new
    journal never saw that order; it is adopted at the start, so the fill is the sleeve's sale (before: a foreign
    fill, the ledger still holding 40 B, a drift halt, and a flatten that would sell shares no longer there)."""
    from kaibot.broker.protocol import OrderRequest
    from kaibot.engine import protect
    from kaibot.engine.orders import OrderManager

    # as for a rule pre-registered WITH a stop (#1713: a rule without one has no stop to adopt, test below; the live
    # daily path refuses such a rule today, so only the adoption's own check is told so)
    monkeypatch.setattr(protect, "_rule_has_stop", lambda strategy: True)
    a = _old_engine_holds_b(tmp_path, monkeypatch, gap_b=0.7)
    om = OrderManager(a.broker, a.eng.journal, a.clock, run_id=a.rid)  # the old engine's manager, its journal
    coid = om.next_coid(a.rid, MD, "B", DAY1, "stop")
    om.submit(OrderRequest("B", "sell", QTY, "stop", "gtc", coid, stop_price=round(a.b_px * 0.9, 2)), strategy=MD,
              purpose="stop", session=DAY1, override_block=True)
    assert a.stop_b()
    _take_over(a, tmp_path)
    (ad,) = [x for *_, x in a.eng.journal.entries(kinds=("stop_adopted",))]
    assert ad["coid"] == coid and ad["by"] == "takeover"
    a.ticks(a.open2, 0, 4)
    assert "B" not in a.broker.pos and (MD, "B") not in a.eng.ledger.book(a.rid).sleeves
    assert a.eng.kill is None and not [d for d in a.eng.recon.last.diffs if d.kind == "foreign_fill"]
    assert not a.sells("B"), "nothing sold twice"


def test_E26_2_a_rule_without_a_pre_registered_stop_adopts_no_stop(tmp_path, monkeypatch):
    """#1713's design (a rule pre-registered without a stop gets no fail-safe stop): a takeover neither adopts nor
    creates a stop for such a rule. Before: a stop under this run's id the new journal did not know was adopted as
    the takeover's, and the daily path's fail-safe sweep then cancelled it as a stop the rule never had (the same
    adoption also took the engine's own resting stops in a session without any takeover)."""
    from kaibot.broker.protocol import OrderRequest
    from kaibot.engine.orders import OrderManager

    assert live_daily_exit_kind(MD) == "target_list"
    a = _old_engine_holds_b(tmp_path, monkeypatch)
    om = OrderManager(a.broker, a.eng.journal, a.clock, run_id=a.rid)
    coid = om.next_coid(a.rid, MD, "B", DAY1, "stop")
    om.submit(OrderRequest("B", "sell", QTY, "stop", "gtc", coid, stop_price=round(a.b_px * 0.9, 2)), strategy=MD,
              purpose="stop", session=DAY1, override_block=True)
    _take_over(a, tmp_path)
    a.ticks(a.open2, 0, 4)
    assert not [x for *_, x in a.eng.journal.entries(kinds=("stop_adopted",))]
    assert not [x for *_, x in a.eng.journal.entries(kinds=("om_intent",)) if x.get("purpose") == "stop"]
    assert [o["client_order_id"] for o in a.stop_b()] == [coid], "the takeover places and cancels no stop"


def test_E26_2_a_book_that_had_ended_stays_ended(tmp_path, monkeypatch):
    a = _old_engine_holds_b(tmp_path, monkeypatch)
    a.store.insert("halt", {"run_id": a.rid, "kind": "book_drawdown", "reason": "ended before the takeover",
                            "session": "2026-08-03"})
    _take_over(a, tmp_path)
    assert a.eng.daily.account.book_ended()
    a.ticks(a.open2, 0, 3)
    assert "B" not in a.broker.pos  # an ended book still holding shares is sold at the next tick


def test_E26_2_shares_the_broker_does_not_hold_block_buys_until_resolved(tmp_path, monkeypatch):
    """The old engine traded after its last close (or a stop filled while nobody watched): the import cannot know.
    The difference is named and buys stay blocked; exits still act on what the book holds."""
    a = _old_engine_holds_b(tmp_path, monkeypatch)
    a.broker.pos["B"]["qty"] = QTY - 10
    _take_over(a, tmp_path)
    (rec,) = [x for *_, x in a.eng.journal.entries(kinds=("takeover_import",))]
    assert not rec["matches_broker"] and rec["differences"] == {"B": {"ledger": QTY, "broker": QTY - 10}}
    assert a.eng.ledger.book(a.rid).broker_cash0 is None
    assert a.eng.recon.last.diffs and not a.eng._may_enter(10)


def test_E26_2_the_bootstrap_copies_the_ledger_rows_and_the_old_book_line(tmp_path):
    """JournalStore.bootstrap (the production store) copies what the import reads, and the old engine's book line
    before the new engine writes a heartbeat of its own."""
    from test_journal import Remote

    remote = Remote()
    run = remote.insert("run", {"amount_usd": 10_000, "status": "running", "level": "balanced",
                                "started_on": "2026-08-03"})
    rid = run["id"]
    remote.insert("ledger_day", {"run_id": rid, "session": "2026-08-03", "start_equity": 10_000,
                                 "close_equity": 10_100, "close_equity_venue": 10_100, "cash": 6_000,
                                 "invested": 4_100, "realized_venue": 0, "pnl_venue": 0, "pnl_shadow": 0,
                                 "dividends": 0})
    remote.insert("ledger_position", {"run_id": rid, "session": "2026-08-03", "strategy": MD, "symbol": "B",
                                      "qty": 40, "avg_cost": 100, "mark": 102.5, "priced": True,
                                      "opened_session": "2026-08-03", "dividends": 0, "stop_state": "resting"})
    remote.upsert("heartbeat", {"process": "engine", "detail": {
        "journal": {"id": "old-journal", "seq": 5},
        "multi_day": {"book_line": {"run_id": rid, "peak": 10_150.0, "peak_ts": "2026-08-03T15:00:00-04:00"}}}},
        "process")
    st = JournalStore(Journal(tmp_path / "j.sqlite"), remote, live=True)
    st.bootstrap()
    assert len(st.select("ledger_day", {"run_id": f"eq.{rid}"})) == 1
    assert len(st.select("ledger_position", {"run_id": f"eq.{rid}"})) == 1
    (b,) = [x for *_, x in st.journal.entries(kinds=("bootstrap",))]
    assert b["book_line"]["peak"] == 10_150.0
    imp = takeover.plan(run, st.select("ledger_day", {}), st.select("ledger_position", {}), (), b["book_line"])
    assert imp.qty_by_symbol() == {"B": 40} and imp.peaks[-1]["peak"] == 10_150.0
    assert imp.run["book_carry"] == pytest.approx(6_000 + 4_000 - 10_000)
    assert imp.run["carry"] == pytest.approx(10_100 - (10_000 + 0 + 40 * 2.5))


def test_E26_2_plan_without_a_close_imports_nothing():
    assert takeover.plan({"id": 1, "amount_usd": 5000}, [], []) is None


# ---------------------------------------------------------------- R2-ENGINE-1: the answer limit


def _capped(limit=1000, swallow=False):
    from test_journal import Remote

    class Capped(Remote):
        """Supabase: at most `limit` rows an answer, silently. `swallow`: it does not know `offset`."""

        def select(self, table, params):
            if swallow:
                params = {k: v for k, v in params.items() if k != "offset"}
            return super().select(table, params)[:limit]

    return Capped()


def _long_run(remote, n_days=60, names=20):
    import datetime as dt

    run = remote.insert("run", {"amount_usd": 10_000, "status": "running", "level": "balanced",
                                "started_on": "2026-08-03"})
    rid, d, days = run["id"], dt.date(2026, 8, 3), []
    while len(days) < n_days:
        if d.weekday() < 5:
            days.append(str(d))
        d += dt.timedelta(days=1)
    for s in days:
        remote.insert("ledger_day", {"run_id": rid, "session": s, "start_equity": 10_000, "close_equity": 10_000,
                                     "close_equity_venue": 10_000, "cash": 1_000, "invested": 9_000,
                                     "realized_venue": 0, "pnl_venue": 0, "pnl_shadow": 0, "dividends": 0})
        for i in range(names):
            remote.insert("ledger_position", {"run_id": rid, "session": s, "strategy": MD, "symbol": f"S{i}",
                                              "qty": 4, "avg_cost": 112.5, "mark": 112.5, "priced": True,
                                              "opened_session": days[0], "dividends": 0, "stop_state": "none"})
    return run, days


class _Broker:
    def positions(self):
        return {f"S{i}": {"qty": "4"} for i in range(20)}


@pytest.mark.parametrize("limit", [1000, 7])
def test_R2_ENGINE_1_a_long_runs_takeover_keeps_every_holding(tmp_path, limit):
    """60 sessions of 20 holdings are 1,200 rows: one request got none of the last session's. Also when the limit is
    lower than the page asked for (every read of the bootstrap then takes several pages)."""
    remote = _capped(limit)
    run, days = _long_run(remote)
    for i in range(9):
        remote.insert("halt", {"run_id": run["id"], "kind": "x", "reason": str(i)})
    st = JournalStore(Journal(tmp_path / "j.sqlite"), remote, live=True)
    st.bootstrap()
    imp = takeover.plan(run, st.select("ledger_day", {}), st.select("ledger_position", {}), ())
    assert imp.session == days[-1] and len(imp.run["closes"]) == 60
    assert len(imp.positions) == 20 and imp.summary()["cash"] == pytest.approx(1_000)
    assert len(st.select("halt", {})) == 9
    out = takeover.preview(remote, _Broker())
    assert out["matches_broker"] and len(out["sleeves"]) == 20


def test_R2_ENGINE_1_a_read_not_shown_complete_refuses_the_takeover(tmp_path):
    from kaibot.engine.journal import BootstrapError
    from kaibot.engine.store import StoreError

    remote = _capped(1000, swallow=True)
    _long_run(remote, 3)
    st = JournalStore(Journal(tmp_path / "j.sqlite"), remote, live=True)
    with pytest.raises(BootstrapError, match="not read completely"):
        st.bootstrap()
    assert not list(st.journal.entries(kinds=("import", "bootstrap")))
    with pytest.raises(StoreError, match="not read completely"):
        takeover.preview(remote, _Broker())


@pytest.mark.parametrize("count", [20, None])  # `None`: only the close's own record names the holdings
def test_a_close_that_is_only_half_in_supabase_refuses_the_takeover(tmp_path, count):
    """Audit loop 3: `ledger_day` reaches Supabase before its `ledger_position` rows. A takeover in between imported
    the cash without the holdings. A row with 0 shares (sold or merged after the close) counts as sent."""
    from kaibot.engine.journal import BootstrapError
    from kaibot.engine.store import StoreError

    remote = _capped()
    run, days = _long_run(remote, 3)
    pos, day = remote.tables["ledger_position"], remote.tables["ledger_day"][-1]
    if count is None:
        remote.insert("event", {"run_id": run["id"], "type": takeover.STATE_EVENT,
                                "ts": f"{days[-1]}T20:01:00+00:00", "hash": "h", "prev_hash": None,
                                "payload": {"session": days[-1], "sales": [], "holdings": [
                                    {"strategy": MD, "symbol": f"S{i}", "realized": 0.0} for i in range(20)]}})
    else:
        day["positions"] = count
    whole = list(pos)
    pos[-1] = {**pos[-1], "qty": 0.0}
    assert len(takeover.preview(remote, _Broker())["sleeves"]) == 19  # all rows are there: never refused
    for left in (whole[:-1], whole[:-20]):
        pos[:] = left
        st = JournalStore(Journal(tmp_path / f"{len(left)}.sqlite"), remote, live=True)
        with pytest.raises(BootstrapError, match="has not sent them all yet"):
            st.bootstrap()
        assert not list(st.journal.entries(kinds=("import", "bootstrap")))
        with pytest.raises(StoreError, match="Nothing is taken over"):
            takeover.preview(remote, _Broker())
    pos[:] = whole
    st = JournalStore(Journal(tmp_path / "ok.sqlite"), remote, live=True)
    st.bootstrap()
    assert len(st.select("ledger_position", {"session": f"eq.{days[-1]}"})) == 20


def test_R2_ENGINE_1_the_plain_stores_run_result_reads_every_day(monkeypatch):
    from kaibot.engine.store import Store

    remote = _capped()
    for i in range(1200):
        remote.tables.setdefault("daily_result", []).append({"run_id": 1, "session": f"d{i:04}", "pnl_reported": 1.0})
    s = Store("http://x", "k")
    monkeypatch.setattr(s, "select", remote.select)
    assert s.run_realized(1) == 1200.0


# ---------------------------------------------------------------- R2-ENGINE-2: what the ledger rows do not hold


def _close_again(a, change):
    """The old engine's book changed by `change`, and DAY1's close state written again as its close writes it."""
    b = a.eng.ledger.book(a.rid)
    change(b)
    a.store.event(takeover.STATE_EVENT, takeover.close_state(b, b.closes[-1].session), a.rid)
    return b


def test_R2_ENGINE_2_every_close_records_the_state_before_the_days_row(tmp_path, monkeypatch):
    a = _old_engine_holds_b(tmp_path, monkeypatch)
    (e,) = [e for e in a.store.tables["event"] if e["type"] == takeover.STATE_EVENT]
    assert e["payload"]["session"] == a.eng.ledger.book(a.rid).closes[-1].session
    assert [(h["strategy"], h["symbol"]) for h in e["payload"]["holdings"]] == [(MD, "B")]


def test_R2_ENGINE_2_part_sales_past_sales_and_a_spin_off_come_over(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "unit"))
    from test_sell_parts_limits import path, split_of

    from kaibot.engine.ledger import Ledger

    a = _old_engine_holds_b(tmp_path, monkeypatch)
    d = path([100, 100, 89, 88, 88])  # half sold in session 3 at 88, no further fall since
    sold_on = str(d.dates[3])[:10]

    def change(b):
        s = b.sleeves[(MD, "B")]
        s.parts, s.realized, s.origin = {"stop": sold_on}, -12.5, "spin_off:A"
        s.moved = {"on": "2026-07-01", "peak": 120.0, "base": None}
        b.sold = [(MD, "C", "2026-07-30", -3.0), (MD, "D", "2026-07-31", 4.0)]

    old = _close_again(a, change)
    _take_over(a, tmp_path)
    b = a.eng.ledger.book(a.rid)
    s = b.sleeves[(MD, "B")]
    assert (s.parts, s.realized, s.moved) == ({"stop": sold_on}, -12.5, old.sleeves[(MD, "B")].moved)
    assert b.sold == old.sold and a.eng.daily.account.past(MD).sales == (("2026-07-30", "C", -3.0),
                                                                         ("2026-07-31", "D", 4.0))
    assert a.eng.daily.account.adopted(MD) == {"B": "spin_off_adopted"}
    assert split_of(d, b.lots(MD)["B"][2], stop_loss=0.10) is None  # the half stop does not sell a second half
    (rec,) = [x for *_, x in a.eng.journal.entries(kinds=("takeover_import",))]
    assert rec["state_source"] == "close" and rec["notes"] == [] and rec["past_sales"] == 2
    again = Ledger.fold(a.eng.journal.entries()).book(a.rid)  # a restart of the new engine finds the same
    assert again.sleeves[(MD, "B")] == s and again.sold == b.sold


def _plan(events, positions=None, last="2026-08-04"):
    days = [{"run_id": 1, "session": last, "start_equity": 10_000, "close_equity": 10_000, "close_equity_venue": 10_000,
             "cash": 9_000, "invested": 1_000, "realized_venue": 0, "pnl_venue": 0, "pnl_shadow": 0, "dividends": 0}]
    pos = [{"run_id": 1, "session": last, "strategy": MD, "symbol": s, "qty": q, "avg_cost": 100, "mark": 100,
            "opened_session": "2026-08-03", "dividends": 0} for s, q in (positions or {"B": 20}).items()]
    return takeover.plan({"id": 1, "amount_usd": 10_000}, days, pos, events=events)


def _fill(day, side, sym, qty, px=100.0, purpose="target", strategy=MD):
    return {"type": "multi_day_fill", "run_id": 1, "payload": {
        "strategy": strategy, "symbol": sym, "side": side, "qty": qty, "px": px, "purpose": purpose,
        "ts": f"{day}T20:00:00+00:00"}}


BOUGHT = [_fill("2026-08-03", "buy", "B", 40), _fill("2026-08-03", "buy", "C", 5),
          _fill("2026-08-04", "sell", "C", 5, 90.0)]


def test_R2_ENGINE_2_without_the_closes_record_the_fills_show_part_and_past_sales():
    imp = _plan([*BOUGHT, _fill("2026-08-04", "sell", "B", 20, 88.0, "half_stop")])
    (p,) = imp.positions
    assert p["parts"] == {"stop": "2026-08-04"} and p["realized"] == pytest.approx(-240)
    assert imp.run["sold"] == [[MD, "C", "2026-08-04", -50.0]]
    assert imp.state_source == "fills" and imp.not_known == [] and "spin-off" in imp.notes()[0]


def test_R2_ENGINE_2_a_holding_the_fills_do_not_explain_is_never_sold_a_second_half():
    """No record, and the shares do not add up (a split, a rename): a rule that has sold in part counts both parts as
    done, and says so; a rule that never did has nothing to forget."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "unit"))
    from test_sell_parts_limits import path, split_of

    part = _fill("2026-08-04", "sell", "B", 20, 88.0, "half_stop")
    imp = _plan([*BOUGHT, part], {"B": 40, "NEW": 3})
    assert [p["parts"] for p in imp.positions] == [{"stop": "2026-08-04", "profit": "2026-08-04"}] * 2
    assert imp.not_known == [f"{MD}|B", f"{MD}|NEW"] and "not known" in " ".join(imp.notes())
    d = path([100, 100, 89, 88, 88])
    last = str(d.dates[4])[:10]
    assert split_of(d, {"stop": last, "profit": last}, stop_loss=0.10) is None
    imp = _plan(BOUGHT, {"B": 40, "NEW": 3})
    assert not any(p.get("parts") for p in imp.positions) and imp.not_known == []


def test_R2_ENGINE_2_a_part_sold_after_the_last_close_is_known_from_its_fill():
    state = {"type": takeover.STATE_EVENT, "payload": {"session": "2026-08-04", "sales": [], "holdings": [
        {"strategy": MD, "symbol": "B", "realized": 0.0}]}}
    imp = _plan([*BOUGHT, state, _fill("2026-08-05", "sell", "B", 20, 88.0, "half_stop")], {"B": 40})
    assert imp.positions[0]["parts"] == {"stop": "2026-08-05"} and imp.state_source == "close"
