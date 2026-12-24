"""M9 ticket 1.16 (issue #441): the pre-send gate before near-close market orders.

The audit's finding (engine_audit/report.md, "confirmed absent"): no quote, halt status or intraday move is read
before the near-close DAY market orders go out, and the share count was sized at the previous close. These tests
fail on main @ 453bb87 (no `PreSendGate`, no `presend` in the target loop, no `quotes` on the live daily path).

The gate (engine/execution.PreSendGate, pure): a BUY of a halted stock, with a quote that is not fresh, with a move
since the sizing close outside the collar, or worth more than the cap is WITHHELD; a missing quote falls back to
the prior close (the order goes out, checked at that price; changed on 24 Dec 2026, the owner's choice: a buy
without an ask is WITHHELD like one with a stale quote). A withheld buy is not dropped: the live daily
path sends it again at the next session through the carry-over of Amendments 11 to 13.

QA-Ops on #490: a SALE is never withheld (decision 15, section 12: "Sales go out even when entries are blocked";
the audit: the book cannot be locked in). A sale to zero and a reduction go out in their own session whatever the
quote says.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import numpy as np
import pytest
from test_live_daily import EQ0, I0, POL, Harness
from test_order_manager import DAY, et, manager, venue

from kaibot.broker.sim import NY
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, momentum_limits
from kaibot.engine.execution import ExecutionPolicy, PreSendGate, Quote, quote_from_alpaca
from kaibot.engine.targets import Target, reconcile_targets
from kaibot.strategies import momentum as mom

NOW = datetime(2026, 11, 20, 20, 51, tzinfo=UTC)  # 15:51 ET
GATE = PreSendGate()


def q(bid, ask, age_s=1.0, now=NOW) -> Quote:
    return Quote(bid, ask, now - timedelta(seconds=age_s))


@pytest.fixture(scope="module")
def data() -> DailyData:
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


# ---------------------------------------------------------------- the pure gate


def test_a_fresh_quote_inside_the_collar_passes():
    assert GATE.check("buy", 10, close=100.0, quote=q(100.9, 101.1), now=NOW, max_value=5_000.0) is None
    assert GATE.check("sell", 10, close=100.0, quote=q(95.0, 95.2), now=NOW, max_value=None) is None


def test_a_buy_of_a_halted_stock_is_withheld_whatever_its_quote():
    why = GATE.check("buy", 10, close=100.0, quote=q(100.0, 100.1), now=NOW, halted=True)
    assert why and "halted" in why


@pytest.mark.parametrize("quote", [q(100.0, 100.1), q(100.0, 100.1, age_s=3600.0), q(79.95, 80.05), q(119.95, 120.05),
                                   q(1.0, 500.0), None])
@pytest.mark.parametrize("halted", [False, True])
def test_a_sale_is_never_withheld(quote, halted):
    """Decision 15: sales go out even when entries are blocked; nothing a quote says may lock a position in."""
    for close in (100.0, None):
        assert GATE.check("sell", 10, close=close, quote=quote, now=NOW, max_value=1.0, halted=halted) is None


def test_a_stale_quote_is_withheld_as_not_trading():
    why = GATE.check("buy", 10, close=100.0, quote=q(100.0, 100.1, age_s=GATE.max_age_s + 1), now=NOW)
    assert why and "fresh" in why
    assert GATE.check("buy", 10, close=100.0, quote=q(100.0, 100.1, age_s=GATE.max_age_s - 1), now=NOW) is None


def test_a_quote_from_the_future_is_not_fresh():
    """Engine audit A3, D5: before, only `age > 300` was refused, so a quote stamped a day ahead passed as fresh."""
    assert GATE.max_ahead_s == 60.0
    for ahead in (61.0, 3600.0, 86_400.0):
        why = GATE.check("buy", 10, close=100.0, quote=q(100.0, 100.1, age_s=-ahead), now=NOW)
        assert why and "in the future" in why
        assert GATE.check("sell", 10, close=100.0, quote=q(100.0, 100.1, age_s=-ahead), now=NOW) is None
    for ahead in (0.0, 5.0, 59.0):  # two honest clocks
        assert GATE.check("buy", 10, close=100.0, quote=q(100.0, 100.1, age_s=-ahead), now=NOW) is None


@pytest.mark.parametrize("gap", [0.20, -0.20])
def test_a_buy_twenty_percent_from_the_sizing_close_is_withheld(gap):
    px = 100.0 * (1 + gap)
    why = GATE.check("buy", 10, close=100.0, quote=q(px - 0.05, px + 0.05), now=NOW)
    assert why and "sizing close" in why and "20" in why


def test_the_collar_reads_the_side_of_the_quote_nearest_the_close():
    """IEX is one exchange's book: one side can sit far from the market. Only a quote whose bid AND ask are both
    outside the collar is a gap."""
    assert GATE.check("buy", 10, close=100.0, quote=q(99.9, 130.0), now=NOW) is None
    assert GATE.check("buy", 10, close=100.0, quote=q(119.0, 130.0), now=NOW) is not None


def test_a_buy_above_the_value_cap_is_withheld_and_a_sale_never_is():
    why = GATE.check("buy", 100, close=100.0, quote=q(100.0, 100.1), now=NOW, max_value=9_000.0)
    assert why and "cap" in why
    assert GATE.check("buy", 100, close=100.0, quote=q(100.0, 100.1), now=NOW, max_value=10_500.0) is None
    # a sale only reduces exposure and can never be larger than the shares held: the cap is not its check
    assert GATE.check("sell", 100, close=100.0, quote=q(100.0, 100.1), now=NOW, max_value=9_000.0) is None


@pytest.mark.parametrize("quote", [None, q(0.0, 0.0), q(100.0, 0.0), q(100.0, float("nan")),
                                   q(100.0, float("inf")), q(100.0, -1.0)])
def test_a_buy_without_an_ask_is_held_and_a_sale_is_not(quote):
    """The owner's choice of 24 Dec 2026 (before: the buy went out, checked at the prior close)."""
    why = GATE.check("buy", 10, close=100.0, quote=quote, now=NOW, max_value=5_000.0)
    assert why and why.startswith("withheld: no price quote")
    for close in (100.0, None):
        assert GATE.check("sell", 10, close=close, quote=quote, now=NOW) is None
    assert GATE.check("buy", 10, close=None, quote=q(100.0, 100.1), now=NOW, max_value=5_000.0) is None


@pytest.mark.parametrize("bid", [0.0, -1.0, float("nan")])
def test_an_ask_without_a_bid_is_enough_and_is_judged_like_any_quote(bid):
    """IEX often shows no bid near the close. The owner's words: hold a buy whose price quote is MISSING; a buy pays
    the ask, so it is not missing. Before the correction such a buy was held."""
    def check(ask, age_s=1.0, close=100.0, cap=5_000.0):
        return GATE.check("buy", 10, close=close, quote=q(bid, ask, age_s), now=NOW, max_value=cap)

    assert check(100.5) is None and check(100.5, close=None) is None
    assert "sizing close" in check(120.0) and "cap" in check(100.5, cap=900.0)
    assert "fresh" in check(100.5, age_s=GATE.max_age_s + 1) and "in the future" in check(100.5, age_s=-61.0)


def test_alpacas_quote_is_read_with_its_nanosecond_timestamp():
    got = quote_from_alpaca({"bp": 99.5, "ap": 100.5, "bs": 1, "as": 2, "t": "2026-11-20T20:50:59.123456789Z"})
    assert got == Quote(99.5, 100.5, datetime(2026, 11, 20, 20, 50, 59, 123456, tzinfo=UTC))
    assert quote_from_alpaca(None) is None and quote_from_alpaca({"bp": "x"}) is None
    assert quote_from_alpaca({"bp": 1.0, "ap": 1.1}) is None  # no time: its age is unknown, so it is no quote


# ---------------------------------------------------------------- the target loop


def test_the_target_loop_withholds_what_the_gate_refuses_and_sends_the_rest():
    b, clock = venue()
    clock.set(et(DAY, "15:51"))
    om, _, _ = manager(b, clock)
    seen = []

    def presend(t, side, qty):
        seen.append((t.symbol, side, qty))
        return "withheld: halted" if t.symbol == "A" else None

    want = [Target("rule", "A", 30, "buy"), Target("rule", "B", 20, "buy")]
    res = reconcile_targets(om, ExecutionPolicy("near_close"), want, {}, now=clock(), session=DAY, presend=presend)
    assert [(r.symbol, r.qty) for r in res.sent] == [("B", 20)]
    assert res.withheld == [(("rule", "A"), "buy", "withheld: halted")] and not res.skipped
    assert seen == [("A", "buy", 30), ("B", "buy", 20)]
    assert [o["symbol"] for o in b.orders.values()] == ["B"]
    # no order, so no attempt number is used up: the order that goes out later is the decision's first
    assert om.next_coid("0", "rule", "A", DAY, "buy").endswith("-1")


# ---------------------------------------------------------------- the live daily path: withheld, then carried


class Quoted(Harness):
    """The harness with a quote source: every stock quotes at the PRIOR session's close (the sizing close) a second
    ago, moved by what a test sets (`gap`: (day, symbol) -> move since that close; `stale`: (day, symbol) of an hour-old
    quote). A subclass that needs the day's own prices overrides `quoted`."""

    stale: dict = {}
    gap: dict = {}
    down = False
    asked: list

    def build(self) -> None:
        super().build()
        self.asked = getattr(self, "asked", [])
        self.live.quotes = self.quotes

    def quoted(self, i, s) -> float:
        return float(self.d.raw_c[i - 1, self.d.col(s)])

    def quotes(self, symbols):
        self.asked.append(list(symbols))
        if self.down:
            raise RuntimeError("market data down")
        now, d = self.clock(), self.d
        day = now.astimezone(NY).date()
        i = d.index_of(day)
        out = {}
        for s in symbols:
            if s not in d.symbols:  # the feed has no row for it (it does not fail the others)
                continue
            px = self.quoted(i, s) * (1 + self.gap.get((str(day), s), 0.0))
            if not np.isfinite(px):
                continue
            age = timedelta(hours=1) if (str(day), s) in self.stale else timedelta(seconds=1)
            out[s] = {"bp": round(px - 0.01, 2), "ap": round(px + 0.01, 2),
                      "t": (now - age).isoformat().replace("+00:00", "Z")}
        return out


def _orders_on(h, day):
    return [o for o in h.broker.orders.values()
            if datetime.fromisoformat(o["submitted_at"]).astimezone(NY).date() == day]


def _first_plan(data, tmp_path):
    """A dry run without the gate: the first session with buys, and its plan."""
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path / "dry")
    h.run()
    first = min(h.broker.orders.values(), key=lambda o: int(o["id"][1:]))
    day = datetime.fromisoformat(first["submitted_at"]).astimezone(NY).date()
    buys = sorted(o["symbol"] for o in _orders_on(h, day) if o["side"] == "buy")
    assert len(buys) >= 3
    return s, day, buys, h


def test_a_halted_stock_and_a_twenty_percent_gap_are_withheld_and_carried_to_the_next_session(data, tmp_path):
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    halted, gapped = buys[0], buys[1]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.stale = {(str(day), halted)}
    h.gap = {(str(day), gapped): 0.20}
    h.run()
    # the fill session: neither order reached the venue, every other order did, exactly as without the gate
    got = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(h, day))
    want = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(dry, day)
                  if o["symbol"] not in (halted, gapped))
    assert got == want and got
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    assert {b["symbol"] for b in held} == {halted, gapped} and all(b["side"] == "buy" for b in held)
    why = {b["symbol"]: b["why"] for b in held}
    assert "fresh" in why[halted] and "sizing close" in why[gapped]
    assert len(held) == 2  # journalled once per order, not once per tick of the window
    ev = [b for k, b in h.events if k == "multi_day_orders" and b["session"] == str(day)]
    assert ev and {w[0] for w in ev[-1]["withheld"]} == {halted, gapped} and ev[-1]["retry"] is True
    # the next session: both are carried at the plan's own target shares, through the carry-over
    nxt = data.day(data.index_of(day) + 1)
    sends = {b["session"]: b for *_, b in h.journal.entries(kinds=("md_send",)) if b["strategy"] == s.name}
    plan = {t[0]: t[1] for t in sends[str(day)]["targets"] if t[2] in ("buy", "resize")}
    carried = {c[0]: c[1] for c in sends[str(nxt)]["carry"]["carried"]}
    assert carried == {halted: plan[halted], gapped: plan[gapped]}
    sent = {o["symbol"]: o for o in _orders_on(h, nxt) if o["symbol"] in (halted, gapped)}
    assert {k: (float(o["qty"]), o["status"]) for k, o in sent.items()} == {
        halted: (float(plan[halted]), "filled"), gapped: (float(plan[gapped]), "filled")}
    assert all("-carry-" in o["client_order_id"] for o in sent.values())
    assert not [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(nxt)]


def test_a_withheld_order_goes_out_later_in_the_same_window_once_its_quote_is_fresh(data, tmp_path):
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    sym = buys[0]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.stale = {(str(day), sym)}
    real = h.live.send

    def send(session):  # the halt ends at 15:53
        et_now = h.clock().astimezone(NY)
        if et_now.date() == day and et_now.time() >= time(15, 53):
            h.stale = {}
        return real(session)

    h.live.send = send
    h.run()
    mine = [o for o in _orders_on(h, day) if o["symbol"] == sym]
    assert len(mine) == 1 and mine[0]["status"] == "filled" and mine[0]["client_order_id"].endswith("-buy-1")
    assert datetime.fromisoformat(mine[0]["submitted_at"]).astimezone(NY).time() == time(15, 53)
    assert sorted((o["symbol"], float(o["qty"])) for o in _orders_on(h, day)) == sorted(
        (o["symbol"], float(o["qty"])) for o in _orders_on(dry, day))
    assert [b for *_, b in h.journal.entries(kinds=("md_sent",)) if b["session"] == str(day)]  # the step completed


def test_a_sale_goes_out_in_its_own_session_whatever_its_quote(data, tmp_path):
    """QA-Ops on #490: every sale of the run (sales to zero and reductions) has a stale quote, or one 20% under
    the sizing close: each goes out in its own session, at its own shares, exactly as without the gate."""
    (tmp_path / "dry").mkdir()
    s, _, _, dry = _first_plan(data, tmp_path)
    sales = sorted((o for o in dry.broker.orders.values() if o["side"] == "sell"), key=lambda o: int(o["id"][1:]))
    assert sales and any("-resize-" in o["client_order_id"] for o in sales), "the fixture has no reduction"
    assert any("-resize-" not in o["client_order_id"] for o in sales)
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.stale, h.gap = set(), {}
    for n, o in enumerate(sales):
        day = datetime.fromisoformat(o["submitted_at"]).astimezone(NY).date()
        if n % 2:
            h.stale.add((str(day), o["symbol"]))
        else:
            h.gap[(str(day), o["symbol"])] = -0.20
    h.run()
    key = lambda o: (o["client_order_id"], o["submitted_at"], o["symbol"], o["side"], float(o["qty"]),  # noqa: E731
                     o["status"])
    assert sorted(map(key, h.broker.orders.values())) == sorted(map(key, dry.broker.orders.values()))
    assert not list(h.journal.entries(kinds=("md_withheld",)))


def test_a_sale_never_waits_for_the_quote_read(data, tmp_path):
    """QA-Ops on #490: the plan's sales go out before its buys; the quote read (up to 8 s, and it can fail) is made
    only when a buy is about to go out, so a slow or broken feed costs a sale nothing."""
    s = mom.VERSIONS["trend_momentum"]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    (rule,) = h.live.active()
    day = data.day(I0)
    b = sorted(s_ for s_ in data.symbols if s_ > "AAA")[0]  # a stock of the view: it has a prior close
    check = h.live._gate_check(rule, day, [Target(rule.name, "AAA", 0, "sell"), Target(rule.name, b, 10, "buy")])
    assert check(Target(rule.name, "AAA", 0, "sell"), "sell", 5) is None and h.asked == []
    h.down = True
    assert check(Target(rule.name, b, 10, "buy"), "buy", 10).startswith("withheld: no price quote")
    assert h.asked == [sorted(["AAA", b])]
    # audit 4, S-1: a buy with neither a quote nor a prior close cannot be valued against the cash: withheld
    check = h.live._gate_check(rule, day, [Target(rule.name, "BBB", 10, "buy")])
    # audit 6, R6-4: the per-order gate itself now withholds it first (no price to check it against)
    why = str(check(Target(rule.name, "BBB", 10, "buy"), "buy", 10))
    assert why.startswith("withheld") and ("no price" in why or "cash" in why)


@pytest.mark.parametrize("how", ["error", "empty"])
def test_with_the_feed_down_all_day_no_buy_goes_out_one_event_says_so_and_the_carry_over_buys(data, tmp_path, how):
    """The feed gives nothing for any stock on the first fill day (an error, or a good answer without a row): no buy
    that day, one event for the day (not one per stock or per tick), each buy named once with its reason, and the
    next session buys them by the carry-over, as after a stale quote."""
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)

    class Down(Quoted):
        def quotes(self, symbols):
            if self.clock().astimezone(NY).date() == day:
                self.asked.append(list(symbols))
                if how == "error":
                    raise RuntimeError("market data down")
                return {}
            return super().quotes(symbols)

    h = Down(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    assert not [o for o in _orders_on(h, day) if o["side"] == "buy"]
    assert len(h.asked) > 2  # asked again at every tick of the window
    ev = [b for k, b in h.events if k == "multi_day_error" and b["session"] == str(day)]
    assert len(ev) == 1 and ev[0]["step"] == "presend_quotes" and set(buys) <= set(ev[0]["no_quote"])
    assert ev[0]["action"].startswith("no buy is sent") and ev[0]["error"]
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    assert sorted(b["symbol"] for b in held) == buys and all("no price quote" in b["why"] for b in held)
    told = [b for k, b in h.events if k == "multi_day_orders" and b["session"] == str(day)][-1]
    assert {w[0] for w in told["withheld"]} == set(buys) and told["retry"] is True
    nxt = data.day(data.index_of(day) + 1)
    sends = {b["session"]: b for *_, b in h.journal.entries(kinds=("md_send",)) if b["strategy"] == s.name}
    assert set(buys) == {c[0] for c in sends[str(nxt)]["carry"]["carried"]}
    assert set(buys) <= {o["symbol"] for o in _orders_on(h, nxt) if o["side"] == "buy"}


def test_with_the_feed_down_for_the_whole_run_nothing_is_bought_and_a_held_book_still_sells(data, tmp_path):
    s = mom.VERSIONS["trend_momentum"]
    (tmp_path / "dry").mkdir()
    _, day, _, _ = _first_plan(data, tmp_path)

    class DownAfter(Quoted):  # the book is bought, then the feed goes for good
        def quotes(self, symbols):
            if self.clock().astimezone(NY).date() > day:
                raise RuntimeError("market data down")
            return super().quotes(symbols)

    h = DownAfter(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    late = [o for o in h.broker.orders.values()
            if datetime.fromisoformat(o["submitted_at"]).astimezone(NY).date() > day]
    assert late and {o["side"] for o in late} == {"sell"}


def test_one_stock_without_a_quote_is_held_until_the_feed_has_one_in_the_same_window(data, tmp_path):
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    sym = buys[0]

    class Late(Quoted):
        def quotes(self, symbols):
            out, t = super().quotes(symbols), self.clock().astimezone(NY)
            if t.date() == day and t.time() < time(15, 53):
                out.pop(sym, None)
            return out

    h = Late(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    mine = [o for o in _orders_on(h, day) if o["symbol"] == sym]
    assert len(mine) == 1 and datetime.fromisoformat(mine[0]["submitted_at"]).astimezone(NY).time() == time(15, 53)
    assert sorted((o["symbol"], float(o["qty"])) for o in _orders_on(h, day)) == sorted(
        (o["symbol"], float(o["qty"])) for o in _orders_on(dry, day))
    # no alarm for one stock (`multi_day_error` is critical): its reason stands in the journal and the orders event
    assert not [b for k, b in h.events if k == "multi_day_error"]
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    assert [b["symbol"] for b in held] == [sym] and "no price quote" in held[0]["why"]
    told = [b for k, b in h.events if k == "multi_day_orders" and b["session"] == str(day)][0]
    assert [w[0] for w in told["withheld"]] == [sym] and told["retry"] is True


# ---------------------------------------------------------------- E3 (engine audit A2): quotes that age in a pass


def _pass(data, tmp_path, n=30, sale_last=False):
    """One pass's check for `n` buys of one share, with the clock moved by hand."""
    s = mom.VERSIONS["trend_momentum"]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    (rule,) = h.live.active()
    day = data.day(I0)
    h.clock.set(datetime.combine(day, time(15, 51), NY))
    i = data.index_of(day)
    names = [x for x in sorted(data.symbols) if x > "AAA" and np.isfinite(data.raw_c[i - 1, data.col(x)])][:n]
    ts = [Target(rule.name, x, 1, "buy") for x in names]
    if sale_last:
        sold = ts.pop().symbol
        ts.append(Target(rule.name, sold, 0, "sell"))
        h.live.account.held = lambda name: {sold: (5.0, 10.0)}
    check = h.live._gate_check(rule, day, ts)
    return h, ts, lambda t: check(t, "buy", 1), lambda sec: h.clock.set(h.clock() + timedelta(seconds=sec))


def test_a_quote_older_than_thirty_seconds_is_read_again_in_small_batches(data, tmp_path):
    h, ts, buy, wait = _pass(data, tmp_path)
    assert len(ts) >= 5
    assert buy(ts[0]) is None and len(h.asked) == 1
    wait(29)
    assert buy(ts[1]) is None and len(h.asked) == 1  # young enough
    wait(2)
    h.gap = {(str(data.day(I0)), ts[2].symbol): 0.20}  # it moved after the first read
    assert "sizing close" in buy(ts[2])  # judged on the fresh quote
    assert len(h.asked) == 2 and h.asked[1] == [t.symbol for t in ts[2:2 + ld.PRESEND_REFRESH_BATCH]]
    assert buy(ts[3]) is None and len(h.asked) == 2  # it was in the batch
    assert ts[3].meta["presend"]["checks"]["quote"]["age_s"] <= 1.0


def test_a_refresh_that_fails_keeps_the_quote_it_had_and_is_not_tried_at_every_order(data, tmp_path):
    h, ts, buy, wait = _pass(data, tmp_path)
    assert buy(ts[0]) is None
    wait(31)
    h.down = True
    assert buy(ts[1]) is None and buy(ts[2]) is None and len(h.asked) == 2
    assert not [k for k, _ in h.events if k == "multi_day_error"]
    wait(280)  # past the 300 s of the stale rule: held, as ever
    assert "no fresh quote" in buy(ts[3])


def test_the_refreshes_of_a_pass_are_bounded_in_time(data, tmp_path):
    h, ts, buy, wait = _pass(data, tmp_path)
    real = h.live.quotes

    def slow(symbols):
        wait(5)
        return real(symbols)

    assert buy(ts[0]) is None
    h.live.quotes = slow
    t0 = len(h.asked)
    for t in ts[1:4] * 4:
        wait(31)
        buy(t)
    assert 1 <= len(h.asked) - t0 <= 2  # 5 s each: a third could end past PRESEND_REFRESH_TOTAL_S
    assert ld.PRESEND_REFRESH_TOTAL_S <= 15.0


def test_a_sale_later_in_the_plan_never_waits_for_a_refresh(data, tmp_path):
    h, ts, buy, wait = _pass(data, tmp_path, sale_last=True)
    assert buy(ts[0]) is None
    wait(31)
    assert buy(ts[1]) is None and len(h.asked) == 1


@pytest.mark.parametrize("answer", [lambda s, t: {}, lambda s, t: {x: None for x in s},
                                    lambda s, t: {x: {"bp": 9.0, "ap": 0.0, "t": t} for x in s}])
def test_a_refresh_without_a_usable_quote_keeps_the_old_one_until_it_is_too_old(data, tmp_path, answer):
    h, ts, buy, wait = _pass(data, tmp_path)
    assert buy(ts[0]) is None
    wait(31)
    h.live.quotes = lambda symbols: answer(symbols, h.clock().isoformat())
    assert buy(ts[1]) is None
    assert ts[1].meta["presend"]["checks"]["quote"]["age_s"] == pytest.approx(32, abs=1)  # the old one, at its own age
    wait(280)
    why = buy(ts[2])
    assert "no price quote" in why or "no fresh quote" in why


def _alarms(h):
    return [b for k, b in h.events if k == "multi_day_error"]


@pytest.mark.parametrize(("n", "alarms"), [(1, 0), (2, 0), (3, 1)])
def test_no_quotes_for_any_stock_is_an_alarm_from_three_buys(data, tmp_path, n, alarms):
    h, ts, buy, _ = _pass(data, tmp_path, n=n)
    h.live.quotes = lambda symbols: {}
    assert "no price quote" in buy(ts[0])
    assert len(_alarms(h)) == alarms


def test_a_failed_read_is_an_alarm_also_for_one_buy(data, tmp_path):
    h, ts, buy, _ = _pass(data, tmp_path, n=1)
    h.down = True
    assert "no price quote" in buy(ts[0]) and len(_alarms(h)) == 1


def test_only_the_buys_still_to_make_are_counted(data, tmp_path):
    """Three stocks without a quote of which one is a sale: two buys, no alarm; and three buys without one while
    another stock of the plan has its quote: the feed is not down."""
    h, ts, buy, _ = _pass(data, tmp_path, n=3, sale_last=True)
    h.live.quotes = lambda symbols: {}
    assert "no price quote" in buy(ts[0]) and not _alarms(h)
    (tmp_path / "b").mkdir()
    h, ts, buy, _ = _pass(data, tmp_path / "b", n=4)
    real = h.quotes
    h.live.account.held = lambda name: {ts[3].symbol: (1.0, 10.0)}  # bought already
    h.live.quotes = lambda symbols: real([ts[3].symbol])
    assert "no price quote" in buy(ts[0]) and not _alarms(h)


def test_a_buy_held_for_the_same_reason_three_sessions_in_a_row_is_one_warning(data, tmp_path, caplog):
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)
    sym, i0 = buys[0], data.index_of(day)

    class Never(Quoted):
        def quotes(self, symbols):
            return {k: v for k, v in super().quotes(symbols).items() if k != sym}

    h = Never(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    held = [data.index_of(datetime.fromisoformat(b["session"]).date())
            for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["symbol"] == sym]
    streaks = sum(i - 3 not in held and {i - 1, i - 2} <= set(held) for i in held)
    said = [r for r in caplog.records if "sessions in a row" in r.getMessage()]
    assert i0 in held and streaks and len(said) == streaks and all(r.levelname == "WARNING" for r in said)
    assert not _alarms(h)


def test_with_fresh_quotes_at_the_close_the_gate_changes_no_order(data, tmp_path):
    (tmp_path / "dry").mkdir()
    s, _, _, dry = _first_plan(data, tmp_path)
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    key = lambda o: (o["submitted_at"][:10], o["symbol"], o["side"], float(o["qty"]))  # noqa: E731
    assert sorted(map(key, h.broker.orders.values())) == sorted(map(key, dry.broker.orders.values()))
    assert not list(h.journal.entries(kinds=("md_withheld",)))
    # one quote read per tick that has something to send, never one per order
    assert len(h.asked) < len(dry.broker.orders)


def test_the_gate_is_off_without_a_quote_source(data, tmp_path):
    """Research and replays build the path without `quotes`: nothing is read and nothing changes (the bit-identity
    of the ten-year runs)."""
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    assert h.live.quotes is None and EQ0 and I0


def test_the_engines_quote_read_has_a_deadline_and_other_data_clients_get_no_gate():
    from types import SimpleNamespace

    from kaibot.engine.alpaca import AlpacaData

    calls = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"quotes": {"A": {"bp": 1.0, "ap": 1.1, "t": "2026-11-20T20:50:59Z"}}}'

    def opener(req, timeout):
        calls.append((req.full_url, timeout))
        return Resp()

    d = AlpacaData("k", "s")
    d.http._open = opener
    got = d.quotes_within(["A", "B"], 8.0)
    assert set(got) == {"A"} and "symbols=A%2CB" in calls[0][0] and "feed=iex" in calls[0][0]
    assert calls[0][1] <= 8.0 and d.http.deadline_s is None and d.http.timeout_s == 30.0  # the plain client: as it was
    fn = ld.presend_quotes(SimpleNamespace(market=SimpleNamespace(data=d)))
    assert set(fn(("A", "B"))) == {"A"} and calls[1][1] <= ld.PRESEND_QUOTE_DEADLINE_S
    replay = SimpleNamespace(market=SimpleNamespace(data=SimpleNamespace(latest_quotes=lambda s: {})))
    assert ld.presend_quotes(replay) is None and ld.presend_quotes(SimpleNamespace()) is None
