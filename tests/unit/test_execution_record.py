"""Engine audit A6 (D4) and A2 (E2), record only: the sizing's reasons for a name left out or cut, each order's send
and answer time, the prices and the duration of a decision are journalled, and a run is summed up from them. Nothing
here may change what is sent: the reasons and prices are read off the plan the builder already made."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from test_order_manager import DAY, venue
from test_presend_gate import POL, Quoted, data  # noqa: F401  (the module's fixture)

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine import live_daily as ld
from kaibot.engine.config import ROOT
from kaibot.engine.daily import REASON_NAMES, Plan, momentum_limits, sizing_reasons
from kaibot.engine.journal import Journal
from kaibot.engine.orders import OrderManager, St
from kaibot.evaluation import execution_quality as eq
from kaibot.strategies import momentum as mom

sys.path.insert(0, str(ROOT / "scripts"))


# ---------------------------------------------------------------- D4: why a name was left out or cut

def test_the_reasons_are_grouped_and_bounded():
    p = Plan({}, [], [], left_out={"B": "sector", "A": "sector", "C": "cash"}, cut={"D": "guard:gap"})
    assert sizing_reasons(p) == {"left_out": {"sector": ["B", "A"], "cash": ["C"]}, "cut": {"guard:gap": ["D"]}}
    assert sizing_reasons(Plan({}, [], [])) == {}
    big = sizing_reasons(Plan({}, [], [], left_out={f"S{i:04d}": "max_names" for i in range(1000)}))
    assert len(big["left_out"]["max_names"]) == REASON_NAMES and big["more"] == 1000 - REASON_NAMES
    assert len(json.dumps(big)) < 2000


def test_a_record_that_cannot_be_made_costs_no_plan():
    from types import SimpleNamespace as NS

    from kaibot.engine.daily import _plan_record

    p = NS(skipped=[NS(symbol="A", reason="cash")], binding={("r", "B"): "sector", ("r", "C"): "vol"})
    assert _plan_record(NS(size_by="swings"), p, {"B": NS(px=2)}) == ({"A": "cash"}, {"B": "sector"}, {"B": 2.0})
    assert _plan_record(NS(), p, {}) == ({}, {}, {})  # no `size_by`
    # R1-ENGINE-4: what a part sale left (`kept`) has no ATR on purpose; another name without data, and any other reason
    # for a kept one, are said as before
    p = NS(skipped=[NS(symbol="A", reason="no_data"), NS(symbol="B", reason="no_data"), NS(symbol="C", reason="cash")],
           binding={("r", "A"): "no_data", ("r", "D"): "no_data", ("r", "E"): "no_data"})
    assert _plan_record(NS(size_by="swings"), p, {}, ["A", "C", "D"]) == (
        {"B": "no_data", "C": "cash"}, {"E": "no_data"}, {})
    assert _plan_record(NS(size_by="swings"), NS(skipped=[]), {}) == ({}, {}, {})  # no `binding`


@pytest.fixture(scope="module")
def live(data, tmp_path_factory):  # noqa: F811
    s = mom.VERSIONS["trend_momentum"]
    limits = replace(momentum_limits(s, POL, 100.0), max_names=3)  # so that names are left out
    h = Quoted(data, s, ld.live_builder(s, limits), tmp_path_factory.mktemp("live"))
    h.run()
    return h


def bodies(h, kind):
    return [b for *_, b in h.journal.entries(kinds=(kind,))]


def test_every_listed_name_is_bought_held_or_left_out_with_a_reason(live):
    decided = {b["fill_session"]: b for b in bodies(live, "md_decision") if b.get("target")}
    seen = 0
    for b in bodies(live, "md_send"):
        dec = decided.get(b["session"])
        if dec is None or "equity" not in b:
            continue
        why = b.get("sizing") or {}
        left = {s for names in (why.get("left_out") or {}).values() for s in names}
        listed = {s for s, _ in dec["target"]["weights"]}
        bought = {t[0] for t in b["targets"] if t[2] == "buy"}
        assert left | bought | set(dec["held"]) >= listed, b["session"]
        assert not left & bought
        seen += len(left)
    assert seen  # the fixture does leave names out
    plans = [b for k, b in live.events if k == "multi_day_plan" and b.get("sizing")]
    assert plans and all(isinstance(p["skipped"], int) for p in plans)  # the field the web page reads is as it was


def test_a_plan_keeps_its_time_duration_and_prices(live):
    sends = [b for b in bodies(live, "md_send") if b["targets"]]
    assert sends
    for b in sends:
        assert b["planned_at"] and b["took_s"] >= 0
        assert set(b["px"]) == {t[0] for t in b["targets"]} and all(v > 0 for v in b["px"].values())
    assert all(b["took_s"] >= 0 for b in bodies(live, "md_decision") if b.get("target"))


def test_the_quotes_of_the_sold_names_are_kept(live):
    kept = bodies(live, "md_sale_quotes")
    sold = {(b["session"], b["symbol"]) for b in bodies(live, "om_intent") if b["side"] == "sell"}
    assert kept
    for b in kept:
        for s, (bid, ask, ts) in b["sale_quotes"].items():
            assert (b["session"], s) in sold and bid > 0 and ask > 0 and ts


def test_two_rules_keep_their_own_sold_names_and_write_them_without_a_finished_send(live):
    """Kept per (rule, session): before, the second rule's read threw the first one's away, and a day whose send never
    completed (no `md_sent`) lost them all."""
    from types import SimpleNamespace as NS

    wrote, day = [], ld.date(2026, 9, 15)
    sold = [NS(strategy=r, side="sell", symbol=s) for r, s in (("r1", "A"), ("r1", "B"), ("r2", "A"))]
    f = NS(_pass_quotes={}, orders_of=lambda d: sold, journal=NS(append=lambda k, b: wrote.append((k, b))))

    def q(p):
        return {"bp": p, "ap": p + 1, "t": f"{day}T19:50:03+00:00"}

    ld.LiveDaily._keep_quotes(f, "r1", day, {"A": q(1.0), "X": q(5.0)})
    ld.LiveDaily._keep_quotes(f, "r2", day, {"A": q(2.0)})
    for r in ("r1", "r2", "r1"):  # a pass without a read writes nothing
        ld.LiveDaily._note_sale_quotes(f, r, day, 1)
    ld.LiveDaily._keep_quotes(f, "r1", day, {"A": q(9.0), "B": q(3.0)})  # the next pass: only the name not yet written
    ld.LiveDaily._note_sale_quotes(f, "r1", day, 1)
    got = [(b["strategy"], {s: v[0] for s, v in b["sale_quotes"].items()}) for _, b in wrote]
    assert {k for k, _ in wrote} == {"md_sale_quotes"}
    assert got == [("r1", {"A": 1.0}), ("r2", {"A": 2.0}), ("r1", {"B": 3.0})]


@pytest.mark.parametrize("how", ["off", "raises"])
def test_the_records_change_no_order(live, data, tmp_path, monkeypatch, how):  # noqa: F811
    """The same run without the quote record and the held-again note, or with their every write failing: the same
    orders, fills, plans and held buys, entry for entry."""
    if how == "off":
        for name in ("_keep_quotes", "_note_sale_quotes", "_note_held_again"):
            monkeypatch.setattr(ld.LiveDaily, name, lambda self, *a: None)
    else:
        real = Journal.append

        def append(self, kind, body, *a, **kw):
            if kind == "md_sale_quotes":
                raise OSError("disk")
            return real(self, kind, body, *a, **kw)
        monkeypatch.setattr(Journal, "append", append)
    s = mom.VERSIONS["trend_momentum"]
    limits = replace(momentum_limits(s, POL, 100.0), max_names=3)
    h = Quoted(data, s, ld.live_builder(s, limits), tmp_path)
    h.run()
    assert not bodies(h, "md_sale_quotes") and bodies(live, "md_sale_quotes")

    def bare(x):  # the wall-clock durations aside
        return [{k: v for k, v in b.items() if k != "took_s"} for b in x]
    for kind in ("om_intent", "om_state", "fill", "md_send", "md_sent", "md_decision", "md_withheld"):
        assert bare(bodies(h, kind)) == bare(bodies(live, kind)), kind
    assert h.events == live.events


# ---------------------------------------------------------------- E2: the send and the answer

def manager(tmp_path, wrap=None):
    b, clock = venue()
    if wrap is not None:
        b.submit = wrap(b.submit, clock)
    j = Journal(tmp_path / "j.sqlite", clock)
    return OrderManager(b, j, clock), j


def slow(submit, clock):
    def go(o):
        clock.set(clock() + timedelta(seconds=2.5))
        return submit(o)
    return go


REQ = OrderRequest("A", "buy", 10, "market", "day", "kb1-r-A-20260915-buy-1")


def test_the_first_state_after_a_send_has_the_send_and_answer_times(tmp_path):
    om, j = manager(tmp_path, slow)
    om.submit(REQ, strategy="r", purpose="buy", session=DAY)
    om.sync()
    timed = [b for *_, b in j.entries(kinds=("om_state",)) if "sent" in b]
    assert len(timed) == 1
    (r,) = eq.order_records([b for *_, b in j.entries(kinds=("om_intent",))],
                            [b for *_, b in j.entries(kinds=("om_state",))], [])
    assert r["submit_s"] == 2.5
    again = OrderManager(om.broker, j, om.now)  # the fold does not mind the new fields
    assert again.orders[REQ.client_order_id] == om.orders[REQ.client_order_id]


def test_a_refused_order_is_timed_and_a_clock_that_fails_never_breaks_a_send(tmp_path):
    def refuse(_submit, _clock):
        def go(_o):
            raise BrokerError(422, "no", "no")
        return go
    om, j = manager(tmp_path, refuse)
    r = om.submit(REQ, strategy="r", purpose="buy", session=DAY)
    body = [b for *_, b in j.entries(kinds=("om_state",))][-1]
    assert r.state is St.REJECTED and body["sent"] and body["answered"]

    def broken():
        raise OSError("no clock")
    (tmp_path / "x").mkdir()
    om, j = manager(tmp_path / "x")
    good, om.now = om.now, broken
    assert om._stamp() is None
    om.now = good


# ---------------------------------------------------------------- the summary

def intent(coid, side, qty=10, sym="A", quote=None, **kw):
    meta = {"presend": {"checks": {"quote": quote}}} if quote else {}
    return {"coid": coid, "symbol": sym, "side": side, "qty": qty, "session": DAY, "purpose": side, "meta": meta,
            "created": f"{DAY}T19:50:00+00:00", **kw}


def state(coid, s=0.0, st="accepted", **kw):
    return {"coid": coid, "state": st, "sent": f"{DAY}T19:50:00+00:00",
            "answered": f"{DAY}T19:50:{s:09.6f}+00:00", **kw}


def fill(coid, qty, px, sec):
    return {"coid": coid, "qty": qty, "px": px, "ts": f"{DAY}T19:50:{sec:02d}Z"}


def records():
    q = {"bid": 99.0, "ask": 100.0, "close": 98.0}
    intents = [intent("b1", "buy", quote=q), intent("b2", "buy", quote=q), intent("s1", "sell", sym="B"),
               intent("s2", "sell", sym="C"), intent("x", "sell", purpose="stop")]
    states = [state("b1", 1), {"coid": "b1", "state": "filled"}, state("b2", 3), state("s1", 2),
              state("s2", 9, "rejected", reason="422: no")]
    fills = [fill("b1", 4, 100.0, 5), fill("b1", 6, 101.0, 9), fill("b2", 5, 100.0, 7), fill("s1", 10, 49.5, 2)]
    sends = [{"session": DAY, "took_s": 0.5, "px": {"A": 98.0, "B": 51.0, "C": 7.0}}]
    decisions = [{"session": "2026-09-14", "fill_session": DAY, "decided_at": "2026-09-14T21:00:00+00:00",
                  "target": {}, "took_s": 1.5}]
    after = [{"session": DAY, "sale_quotes": {"B": [50.0, 50.2, f"{DAY}T19:50:03+00:00"]}}]
    return eq.order_records(intents, states, fills, sends, decisions, after), sends, decisions


def test_an_order_record_holds_times_prices_and_the_shortfall():
    rs, _, _ = records()
    by = {r["coid"]: r for r in rs}
    assert set(by) == {"b1", "b2", "s1", "s2"}  # a protective stop is not an execution
    b = by["b1"]
    assert b["decided_at"] == "2026-09-14T21:00:00+00:00" and b["submit_s"] == 1 and b["fill_s"] == 5
    assert b["first_fill"].endswith("05Z") and b["last_fill"].endswith("09Z")
    assert (b["bid"], b["ask"], b["expected_px"], b["expected_from"]) == (99.0, 100.0, 100.0, "quote")
    assert b["avg_px"] == pytest.approx(100.6) and b["shortfall_bps"] == pytest.approx(60)
    s = by["s1"]
    assert s["expected_from"] == "quote_after" and s["shortfall_bps"] == pytest.approx(100)
    assert s["close_bps"] == pytest.approx((1 - 49.5 / 51) * 1e4)
    assert by["s2"]["reject_reason"] == "422: no" and by["s2"]["shortfall_bps"] is None
    assert by["s2"]["expected_from"] == "close" and by["s2"]["expected_px"] == 7.0


def test_the_summary_of_a_run_and_its_line():
    rs, sends, decisions = records()
    s = eq.summarise(rs, sends, decisions)
    assert (s["orders"], s["fill_rate"], s["partial_rate"], s["reject_rate"]) == (4, 0.5, 0.25, 0.25)
    assert s["filled_share"] == pytest.approx(25 / 40)
    assert s["submit_s"] == {"n": 4, "median": 2.5, "p95": 9.0}
    assert s["fill_s"] == {"n": 3, "median": 5.0, "p95": 7.0}
    # weighted by the filled value
    assert s["shortfall_bps"]["buy"] == pytest.approx((60 * 1006 + 0) / 1506)
    assert s["shortfall_bps"]["sell"] == pytest.approx(100) and s["priced"] == {"buy": 2, "sell": 1}
    assert s["decision_s"]["median"] == 1.5 and s["plan_s"]["median"] == 0.5
    line = eq.line(s)
    assert "\n" not in line and "50.0%" in line and "422" not in line
    assert "slowest 9.00 s (n 4)" in line and "95th" not in line  # under 20 values the 95th is only the largest
    many = eq.line(s | {"submit_s": {"n": 20, "median": 1.0, "p95": 2.0}})
    assert "median 1.00 s, 95th percentile 2.00 s (n 20)" in many
    json.dumps(s)
    empty = eq.summarise([])
    assert empty["fill_rate"] is None and "no order" in eq.line(empty)


def test_old_and_damaged_entries_give_no_number_and_never_raise():
    rs = eq.order_records([intent("a", "buy", created="junk"), {"coid": None}, intent("z", "sell", qty=0)],
                          [{"coid": "a", "state": "filled"}], [{"coid": "a", "qty": "x", "px": None}])
    assert [r["coid"] for r in rs] == ["a"]
    assert rs[0]["submit_s"] is None and rs[0]["shortfall_bps"] is None
    assert eq.summarise(rs)["submit_s"]["median"] is None


@pytest.mark.parametrize("meta", ["junk", 7, ["x"], {"presend": "x"}, {"presend": {"checks": [1]}},
                                  {"presend": {"checks": {"quote": "none"}}},
                                  {"presend": {"checks": {"quote": {"bid": [], "ask": {}, "close": "x"}}}}])
def test_a_damaged_meta_gives_no_price_and_never_raises(meta):
    bad = [{"session": DAY, "sale_quotes": x} for x in ("x", [1], {"A": "xyz"}, {"A": [1.0]}, {"A": [1.0, 2.0, None]})]
    rs = eq.order_records([intent("a", "buy", meta=meta), intent("b", "sell", meta=meta)], [state("a"), state("b")],
                          [fill("a", 10, 5.0, 1), fill("b", 10, 5.0, 1)], [{"session": DAY, "px": "x"}], [], bad)
    assert len(rs) == 2 and all(r["shortfall_bps"] is None and r["expected_px"] is None for r in rs)
    assert eq.line(eq.summarise(rs))


def test_an_order_filled_for_more_than_it_asked_has_no_price_figures():
    """A 2-for-1 split between the order and its fills: 20 shares at half the price against a quote of 100."""
    q = {"bid": 99.0, "ask": 100.0, "close": 98.0}
    (r,) = eq.order_records([intent("a", "buy", quote=q)], [state("a")], [fill("a", 20, 50.0, 1)])
    assert (r["shortfall_bps"], r["mid_bps"], r["close_bps"]) == (None, None, None) and r["filled_qty"] == 20
    assert eq.summarise([r])["shortfall_bps"]["buy"] is None and eq.summarise([r])["fill_rate"] == 1


@pytest.mark.parametrize(("ts", "used"), [("19:50:59", True), ("19:51:00", True), ("19:51:01", False), ("x", False),
                                         ("19:45:00", True), ("19:44:59", False)])
def test_a_sales_quote_from_too_long_after_or_before_it_is_not_used(ts, used):
    after = [{"session": DAY, "sale_quotes": {"A": [50.0, 50.2, f"{DAY}T{ts}+00:00"]}},
             {"session": DAY, "sale_quotes": {"A": [70.0, 70.2, f"{DAY}T19:50:02+00:00"]}}]  # the first one counts
    (r,) = eq.order_records([intent("a", "sell")], [state("a")], [fill("a", 10, 49.5, 1)], sale_quotes=after)
    assert r["expected_from"] == ("quote_after" if used else None)
    assert r["shortfall_bps"] == (pytest.approx(100) if used else None)


def test_a_measurement_that_fails_never_costs_the_page(live, tmp_path, monkeypatch, capsys):
    import tracking_report as trp

    def broken(*_a):
        raise KeyError("coid")
    monkeypatch.setattr(trp, "execution_summary", broken)
    rec = trp.journal_record(live.path, live.strategy.name)
    assert rec["source"] and rec.get("execution") is None
    assert not rec["orders"] or "could not be measured" in capsys.readouterr().err


def test_the_live_journal_gives_a_whole_record_and_the_page_prints_the_line(live, tmp_path: Path):
    import tracking_report as trp

    recs = eq.order_records(*(bodies(live, k) for k in
                              ("om_intent", "om_state", "fill", "md_send", "md_decision", "md_sale_quotes")))
    assert recs and all(r["submit_s"] is not None and r["decided_at"] for r in recs)
    done = [r for r in recs if r["avg_px"]]
    assert done and all(r["expected_px"] and r["shortfall_bps"] is not None or r["expected_from"] == "close"
                        for r in done)
    from kaibot.evaluation import tracking

    s = eq.summarise(recs)
    assert eq.line(s) in "\n".join(tracking._fill_lines([], s))
    assert trp.journal_record  # the report reads the same kinds
