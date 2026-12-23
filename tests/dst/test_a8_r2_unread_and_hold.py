"""Audit 8, round 2, on the whole engine (#2087's PR):

- E9-1: an order of an earlier day is unread, the venue holds its shares, and the owner accepts the difference, as the
  alarm offered. The buy went out again (46 held, target 23). It waits until the order is read, and the alarm says so.
- E9-2: the alarm about buys that waited to the end of the window comes also when the engine dies while writing it.
- E9-4: while the store is held for a person's check, a decided buy that cannot be carried says the hold's reason and
  its cure, not "run the fetch again", and the heartbeat says it on days without a decision too.
- E10-1 (round 3): yesterday's sale is unread, the venue no longer has the shares, and the owner accepted the
  difference: the sale is not sent again. The broker refused it every day, with a critical event each time."""

from __future__ import annotations

import random
from datetime import timedelta

import pytest
from scenarios import quiet, quiet_in
from test_a8_t8_2_unread_day_order import _down, _events, _orders, _plant, _unread
from world import CHRISTMAS, D1, D2, D3, Outage, World, et

from kaibot.broker.faulty import Forced
from kaibot.engine import live_daily as ld
from kaibot.ingest import data_alarms as da


class Owner(World):
    """The owner accepts at `look` exactly what the Engine page shows (the heartbeat's differences)."""

    look = None

    def owner(self) -> None:
        super().owner()
        if self.look is None or self.eng is None or self.clock() < self.look:
            return
        self.look, shown = None, self.eng._recon_status().get("diffs") or []
        assert shown, "nothing to accept"
        self.replica.insert("command", {
            "kind": "accept_reconcile", "idempotency_key": "a8-accept", "applied_at": None,
            "payload": {"reason": "looks right to me",
                        "shown": [{k: d.get(k) for k in ("kind", "symbol", "offset")} for d in shown]}})


@pytest.mark.parametrize("accept", [True, False])
def test_e9_1_an_accepted_difference_does_not_release_the_buy_of_a_stock_with_an_unread_order(accept):
    w = Owner(quiet({D1: ("B",)}, book_loop=True))
    _unread(w, D1, D2)
    w.look = et(D2, "11:00") if accept else None
    res = w.run()
    accepted = [e for e in w.replica.tables["command"] if e["kind"] == "accept_reconcile"]
    assert len(accepted) == accept and all(c["applied_at"] and "error" not in c["payload"] for c in accepted)
    assert _orders(w, D1) == [("B", "buy", 23.0)] and _orders(w, D2) == [], res.report()
    assert not [v for v in res.violations if "beyond the target" in v], res.report()
    (said,) = _events(w, "buys_not_checked")
    assert said["symbols"] == ["B"]
    if accept:
        assert "still unread" in said["error"] and "accepted" in said["error"]
    blocked = [e["payload"] for e in w.replica.tables["event"] if e["type"] == "reconcile_blocked"
               and e["payload"].get("diffs")]
    assert blocked and all(b["unread_orders"] == ["B"] and "still unread" in b["action"] for b in blocked)
    assert not any("or the owner accepts the difference" in b["action"] for b in blocked)


@pytest.mark.parametrize("effects", range(5, 13))
def test_e9_2_the_alarm_comes_whenever_the_engine_dies_while_writing_it(effects):
    w = World(quiet({D1: ("B",)}, book_loop=True, outages=(Outage(et(D2, "15:56"), 1, kill=True, effects=effects,
                                                                   after=False),)))
    _unread(w, D1, D2, late=True)
    res = w.run()
    assert _orders(w, D2) == [], res.report()
    assert _events(w, "buys_not_checked"), res.report()  # twice is better than never


class Held:
    """The world's daily prices behind a hold that opened after the decision; the marker stays a session behind."""

    WHY = da.held_reason({"values": 506})

    def __init__(self, w, since):
        self.w, self.since, self.read = w, since, w.load

    def held(self):
        return self.WHY if self.w.clock() >= self.since else None

    def available(self, k, now):
        return self.held()

    def stored(self, k, now):
        if self.held():
            raise ld.DataNotReady(f"the daily fetch for {k} has not finished (run ./scripts/fetch_daily.sh)")
        return self.read(k, now)

    def __call__(self, k, now):
        if self.held():
            raise ld.StoreHeld(self.held())
        return self.read(k, now)


class Watched(World):
    """Reads the heartbeat's multi-day block through D2's session (no decision day)."""

    beats = ()

    def owner(self) -> None:
        super().owner()
        if self.eng is not None and et(D2, "09:31") <= self.clock() < et(D2, "15:58"):
            self.beats = (*self.beats, self.eng.daily.status())


def test_e9_4_a_carry_that_waits_for_a_held_store_says_the_hold_and_its_cure():
    w = Watched(quiet({D1: ("B",)}, book_loop=True, forced=(Forced("hold", f"-B-{D1.replace('-', '')}-buy", "never"),)))
    w.load = Held(w, et(D1, "15:55"))
    res = w.run()
    ev = [(e["type"], e["payload"]) for e in w.replica.tables["event"]]
    waits = [p for t, p in ev if t == "multi_day_waiting" and p["session"] == D2 and "no carry-over" in p["why"]]
    carry = [p for t, p in ev if t == "multi_day_carry" and p["session"] == D2 and p.get("unread")]
    assert waits and carry, res.report()
    for text in (waits[0]["why"], carry[0]["unread"]):
        assert "--confirm-revisions" in text and da.HELD in text and "has not finished" not in text
    assert len(w.beats) > 300
    for b in w.beats:
        (late,) = b["data_late"]
        assert late["held"] is True and "--confirm-revisions" in late["why"] and "--confirm-revisions" in b["note"]
        assert late["session"] in (D1, D2)


def _said(w: World, kind: str, day: str = D3) -> list[dict]:
    return [e["payload"] for e in w.replica.tables["event"] if e["type"] == kind and e["payload"].get("session") == day]


def _again(w: World) -> list[str]:
    """The sales of B the engine wrote down for D3, sent or refused (a refused one is no order at the venue)."""
    return sorted(c for c in w.check.intents if f"-B-{D3.replace('-', '')}-sell" in c)


@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("buy", ["C", None], ids=["a-buy-waits-too", "alone"])
def test_e10_1_a_sale_the_venue_has_already_made_is_not_sent_again_after_an_accepted_difference(buy, accept):
    plan = {D2: (buy,), D3: (buy,)} if buy else {D2: (), D3: ()}
    w = Owner(quiet({D1: ("B",), **plan}, book_loop=True))
    _unread(w, D2, D3)
    w.look = et(D3, "11:00") if accept else None
    res = w.run()
    assert ("B", "sell", 23.0) in _orders(w, D2)
    assert not [v for v in res.violations if "12" in v], res.report()
    if not accept:  # as before: the open difference caps the sale at the venue's count, and its own alarm stands
        return
    assert _again(w) == [], res.report()
    assert not _said(w, "multi_day_sale_refused"), res.report()
    said = [p for p in _said(w, "multi_day_waiting") if "B" in p["why"]]
    assert len(said) == 1 and "sale" in said[0]["why"] and "still unread" in said[0]["why"]
    assert not _events(w, "sale_unsent"), "left out on purpose: the engine was not down or slow"
    assert bool(_events(w, "buys_not_checked")) == bool(buy)


def test_e10_1_a_sale_that_filled_only_in_part_goes_out_again_and_its_alarm_comes():
    """QA on #2107: 11 of 23 sold, 12 still there, the difference accepted. The rest is still to be sold."""
    w = Owner(quiet({D1: ("B",), D2: (), D3: ()}, book_loop=True,
                    forced=(Forced("partial_fill", f"-B-{D2.replace('-', '')}-sell", 0.5),)))
    _unread(w, D2, D3)
    w.look = et(D3, "11:00")
    res = w.run()
    left = sum(float(p["qty"]) for s, p in w.sim.pos.items() if s == "B")
    assert 0 < left < 23, res.report()
    assert _again(w) and _said(w, "multi_day_sale_refused"), res.report()
    assert not [p for p in _said(w, "multi_day_waiting") if "not sent: the sale" in p["why"]], res.report()


@pytest.mark.parametrize("effects", range(1, 7))
def test_e10_1_the_same_answer_after_a_restart_inside_the_send(effects):
    """`heal` after D3: a healed world drops its outages, so without it no kill on D3 ever fires."""
    w = Owner(quiet({D1: ("B",), D2: ("C",), D3: ("C",)}, book_loop=True, heal="2026-08-06",
                    outages=(Outage(et(D3, "15:50"), 1, kill=True, effects=effects, after=False),)))
    _unread(w, D2, D3)
    w.look = et(D3, "11:00")
    res = w.run()
    assert w.fuse.fired and res.stats["boots"] == 2 and _again(w) == [], res.report()
    assert not _events(w, "sale_unsent") and not _said(w, "multi_day_sale_refused"), res.report()
    assert not [v for v in res.violations if "12a" in v], res.report()


@pytest.mark.parametrize("until,again", [("15:58", True), ("15:52", False)], ids=["whole-window", "heals-in-it"])
def test_e10_1_a_failed_account_read_proves_nothing(until, again):
    w = Owner(quiet({D1: ("B",), D2: ("C",), D3: ("C",)}, book_loop=True))
    _unread(w, D2, D3)
    now = w.clock
    _plant(w, "positions", lambda: et(D3, "15:45") <= now() < et(D3, until), _down)
    w.look = et(D3, "11:00")
    res = w.run()
    assert _again(w), res.report()
    # refused at first, proved made once the account is read: "refused at every try of the window" would be false
    assert bool(_said(w, "multi_day_sale_refused")) == again, res.report()


@pytest.mark.parametrize("down", [None, ("15:50", "15:51"), ("15:50", "15:52")], ids=["up", "one-minute", "two"])
@pytest.mark.parametrize("accept", [False, True])
def test_e10_1_one_failed_account_read_does_not_cost_the_days_buys(accept, down):
    """Second review of #2107: yesterday's sale of B never filled and its own lookup is down. The check for a sale
    already made fails at 15:50, today's sale goes out and is booked, so nothing asks for that check again: the failed
    read held the buy of C until the recheck at 16:00. `accept`: the owner accepted another difference in B (two
    shares more at the venue), so the check is needed."""
    tag = f"-B-{D2.replace('-', '')}-sell"
    w = Owner(quiet({D1: ("B",), D2: (), D3: ("C",)}, book_loop=True, forced=(Forced("hold", tag, "never"),)))
    now = w.clock

    def mine(i) -> bool:
        o = w.sim.orders.get(i) or {}
        return et(D2, "15:50") <= now() < et(D3, "16:20") and tag in str(o.get("client_order_id") or i)

    for call in ("order", "order_by_client_id"):
        real = getattr(w.faulty, call)
        setattr(w.faulty, call, lambda i, *a, _r=real, **k: _down() if mine(i) else _r(i, *a, **k))
    if accept:
        real_pos = w.faulty.positions

        def more(*a, **k):
            pos = real_pos(*a, **k)
            have = float((pos.get("B") or {}).get("qty") or 0)
            return {**pos, "B": {**(pos.get("B") or {"symbol": "B"}), "qty": str(have + 2)}}

        _plant(w, "positions", lambda: et(D3, "09:00") <= now(), more)
        w.look = et(D3, "11:00")
    if down:
        _plant(w, "positions", lambda: et(D3, down[0]) <= now() < et(D3, down[1]), _down)
    res = w.run()
    assert not accept or w.look is None, "the owner accepted nothing"
    assert ("B", "sell", 23.0) in _orders(w, D3), res.report()
    assert [o[:2] for o in _orders(w, D3) if o[1] == "buy"] == [("C", "buy")], res.report()


def test_e10_1_invariant_12a_when_the_old_order_is_read_inside_the_window():
    """The sale is left out from 15:50 to 15:52, then its fill is booked: nothing was ever left to send."""
    w = Owner(quiet({D1: ("B",), D2: (), D3: ("C",)}, book_loop=True))
    _unread(w, D2, D3, until="15:52")
    w.look = et(D3, "11:00")
    res = w.run()
    assert _again(w) == [] and not [v for v in res.violations if "12a" in v], res.report()


@pytest.mark.parametrize("until", ["16:20", "15:52"])
@pytest.mark.parametrize("part", [0.5, 0.96])
def test_e10_1_invariant_12a_still_catches_a_partly_filled_sale_that_is_left_out(part, until, monkeypatch):
    """The simulation excuses only a sale the venue's own record shows as made in full. Here the engine leaves out
    every sale of D3, as it did with 11 of 23 sold."""
    monkeypatch.setattr(ld.LiveDaily, "_without_made_sales",
                        lambda self, om, rule, session, targets, seen:
                        [t for t in targets if t.shares or str(session) != D3])
    w = Owner(quiet({D1: ("B",), D2: (), D3: ()}, book_loop=True,
                    forced=(Forced("partial_fill", f"-B-{D2.replace('-', '')}-sell", part),)))
    _unread(w, D2, D3, until=until)
    w.look = et(D3, "11:00")
    res = w.run()
    assert any("invariant 12a: the due sale of B" in v for v in res.violations), res.report()


# ---------------------------------------------------------------- E10-1: the rule itself, case by case
DAY, YESTERDAY = "2026-08-05", "2026-08-04"


class _Book:
    """The journal's part the check uses."""

    def __init__(self):
        self.rows: list[tuple[str, dict]] = []

    def append(self, kind, body):
        self.rows.append((kind, dict(body)))

    def entries(self, kinds=()):
        return [(0, 0, k, b) for k, b in self.rows if k in kinds]


class _Account:
    """Ledger shares per rule, the venue's shares, and what the owner accepted. `during`: runs inside the check."""

    def __init__(self, held, venue, accepted=True, clean=True, during=None):
        self.rules, self.venue, self.ok, self.clean, self.during = held, venue, accepted, clean, during
        self.seen: dict = {}
        self.asked = 0

    def run_id(self):
        return 1

    def held(self, rule):
        return {s: (q, 10.0) for s, q in self.rules.get(rule, {}).items() if q}

    def ledger_qty(self, symbol):
        return float(sum(h.get(symbol, 0.0) for h in self.rules.values()))

    def accepted_symbols(self):  # the owner's word stands also while the check fails
        return set(self.venue) if self.ok else set()

    def fresh_reconcile(self, symbols):
        self.asked += 1
        if not self.clean:
            self.seen = {}
            return dict.fromkeys(symbols, "ledger and broker differ (reconciliation)")
        self.seen = {s: (self.ledger_qty(s), float(q)) for s, q in self.venue.items()}
        if self.during is not None:
            self.during, now = None, self.during
            now(self)
        return {}

    def accepted_shares(self):
        return dict(self.seen) if self.ok else {}


def _order(rule="r", qty=23.0, side="sell", booked=0.0, symbol="B", session=YESTERDAY, **kw):
    from kaibot.engine.orders import OrderRecord, St

    return OrderRecord(f"kb-{rule}-{symbol}-{side}", rule, symbol, side, qty, session=session, state=St.ACCEPTED,
                       order_id="v", booked=booked, cum=booked, **kw)


class _Om:
    def __init__(self, *orders):
        self.orders = orders

    def working(self):
        return [x for x in self.orders if x.left > 0]


def _daily(account, journal=None):
    d = object.__new__(ld.LiveDaily)
    d.account, d.journal, d.said, d._recheck_open = account, journal or _Book(), [], False
    d.event = lambda k, b: d.said.append((k, b))
    d.gate = ld._Gate(account)
    return d


def _left_out(d, om, rule="r", **targets) -> list[str]:
    from datetime import date

    from kaibot.engine.targets import Target

    ts = [Target(rule, s, q, "sell", {}) for s, q in targets.items()]
    day = date.fromisoformat(DAY)
    try:
        seen = d._check_unread(om, rule, day, ts)
    except RuntimeError:  # as the send does: a check that raises proves nothing
        seen = {}
    got = [t.symbol for t in d._without_made_sales(om, rule, day, ts, seen)]
    return [s for s in targets if s not in got]


@pytest.mark.parametrize("case,held,target,venue,order,out", [
    ("made in full", 23, 0, 0, {}, True),
    ("filled in part: 11 of 23", 23, 0, 12, {}, False),
    ("filled but for one share", 23, 0, 1, {}, False),
    ("not made at all", 23, 0, 23, {}, False),
    ("the venue has more", 23, 0, 33, {}, False),
    ("a trim already sold", 23, 15, 15, {"qty": 8.0}, True),
    ("a trim sold in part", 23, 15, 18, {"qty": 8.0}, False),
    ("a trim yesterday, everything today", 23, 0, 15, {"qty": 8.0}, False),
    ("more is missing than yesterday's sale can explain", 23, 0, 0, {"qty": 8.0}, False),
    ("everything yesterday, a trim today", 23, 15, 0, {}, True),
    ("a split's fraction stays for its own sale", 23.5, 0, 0.5, {}, True),
    ("only a buy is unread", 23, 0, 0, {"side": "buy"}, False),
    ("the unread sale is another rule's", 23, 0, 0, {"rule": "q"}, False),
    ("the unread sale is of today", 23, 0, 0, {"session": DAY}, False)])
def test_e10_1_left_out_only_when_the_missing_shares_cover_the_whole_sale(case, held, target, venue, order, out):
    d = _daily(_Account({"r": {"B": held, "C": 5}}, {"B": venue}))
    om = _Om(_order(**order))
    for _ in range(3):  # every tick of the window
        assert _left_out(d, om, B=target, C=0, D=7) == (["B"] if out else []), case
    assert len(d.said) == out


@pytest.mark.parametrize("kw", [{"accepted": False}, {"clean": False}])
def test_e10_1_nothing_accepted_or_a_failed_check_and_the_sale_goes(kw):
    d = _daily(_Account({"r": {"B": 23}}, {"B": 0}, **kw))
    assert _left_out(d, _Om(_order()), B=0) == [] and d.said == []
    # not accepted: the venue is not even asked. A failed check is made again by the next pass that has a buy
    assert (d.account.asked, d._recheck_open) == ((1, True) if d.account.ok else (0, False))


def test_e10_1_a_check_that_raises_takes_an_earlier_answer_back():
    a = _Account({"r": {"B": 23}}, {"B": 0})
    d, om = _daily(a), _Om(_order())
    assert _left_out(d, om, B=0) == ["B"] and d._made_sales("r", DAY) == {"B": 23.0}

    def broken(symbols):
        raise RuntimeError("planted")

    a.fresh_reconcile = broken
    assert _left_out(d, om, B=0) == [] and d._made_sales("r", DAY) == {}


def test_e10_1_a_fill_booked_during_the_check_counts():
    """12 of 23 are booked while the account is read (its answer still says 23 against 11): 11 are left to sell and the
    venue has them. The sale worked out before the check, or the missing shares of the answer, would hide them."""
    order = _order()

    def books(a):
        a.rules["r"]["B"], order.booked, order.cum = 11, 12.0, 12.0

    d = _daily(_Account({"r": {"B": 23}}, {"B": 11}, during=books))
    assert _left_out(d, _Om(order), B=0) == [] and d.said == []


def _two(venue, *orders, book=None):
    a = _Account({"r": {"B": 23}, "q": {"B": 23}}, {"B": venue})
    return _daily(a, book), _Om(*orders)


def test_e10_1_two_rules_in_one_stock_only_the_one_whose_own_sale_is_unread():
    d, om = _two(23, _order("q"))
    assert _left_out(d, om, "r", B=0) == [] and _left_out(d, om, "q", B=0) == ["B"]


@pytest.mark.parametrize("first,second", [("r", "q"), ("q", "r")])
def test_e10_1_two_unread_sales_the_missing_shares_count_once(first, second):
    """46 in the books, 23 at the venue: one sale was made, one is still due, also after a restart between them."""
    d, om = _two(23, _order("r"), _order("q"))
    assert _left_out(d, om, first, B=0) == ["B"]
    d, _ = _two(23, book=d.journal)
    for _ in range(2):
        assert _left_out(d, om, second, B=0) == [] and _left_out(d, om, first, B=0) == ["B"]
    assert d.said == []  # said before the restart


def test_e10_1_two_unread_sales_both_made():
    d, om = _two(0, _order("r"), _order("q"))
    assert _left_out(d, om, "r", B=0) == ["B"] and _left_out(d, om, "q", B=0) == ["B"]


@pytest.mark.parametrize("venue,out", [(23, []), (0, ["B"])], ids=["not-made", "both-gone"])
def test_e10_1_another_rules_stop_may_have_sold_the_missing_shares(venue, out):
    """46 in the books. 23 at the venue: q's stop sold q's shares and its fill is unread too, r's sale never filled. The
    missing shares are q's, so r's sale is still due. None at the venue: both were made."""
    d, om = _two(venue, _order("r"), _order("q", purpose="stop", type="stop", tif="gtc"))
    assert _left_out(d, om, "r", B=0) == out


# ---------------------------------------------------------------- E10-1: failed account reads never double a buy
WEEKS = {"regular": ((D1, D2, D3), "15:45", "15:57", "16:20"),
         "half-day": (("2026-12-22", "2026-12-23", "2026-12-24"), "12:45", "12:57", "13:20")}
WEEK_DAYS = {days[2]: days[:2] for days, *_ in WEEKS.values()}


def _both_unread(week: str, filled: bool = True) -> tuple[Owner, str]:
    """Day 1 buys B; day 2 sells B and buys C; day 3 still wants C and no B. Neither order of day 2 is read until after
    day 3's close, and the owner accepts the differences at 11:00. C filled. `filled`: so did the sale of B; else it
    never did, and the owner accepted another difference in B (two shares more at the venue)."""
    (a, b, c), _, _, close = WEEKS[week]
    forced = {} if filled else {"forced": (Forced("hold", f"-B-{b.replace('-', '')}-sell", "never"),)}
    if week == "regular":
        w = Owner(quiet({a: ("B",), b: ("C",), c: ("C",)}, book_loop=True, **forced))
    else:
        w = Owner(quiet_in(CHRISTMAS, {**dict.fromkeys(CHRISTMAS.sessions, ("C",)), a: ("B",)}, **forced))
    _unread(w, b, c, until=close)
    if not filled:
        now, real = w.clock, w.faulty.positions

        def more(*x, **k):
            pos = real(*x, **k)
            have = float((pos.get("B") or {}).get("qty") or 0)
            return {**pos, "B": {**(pos.get("B") or {"symbol": "B"}), "qty": str(have + 2)}}

        _plant(w, "positions", lambda: et(c, "09:00") <= now() < et(c, close), more)
    w.look = et(c, "11:00")
    return w, c


def _fail(w: World, day: str, week: str, call: str, fails) -> list[bool]:
    """Every read of `call` in the send window of `day` asks `fails(n)` (n = 1, 2, ...); -> the answers given."""
    _, start, end, _ = WEEKS[week]
    now, real, got = w.clock, getattr(w.faulty, call), []

    def read(*a, **k):
        if et(day, start) <= now() < et(day, end):
            got.append(bool(fails(len(got) + 1)))
            if got[-1]:
                _down()
        return real(*a, **k)

    setattr(w.faulty, call, read)
    return got


def _never_beyond_the_target(w: World, res, day: str) -> None:
    bought = {s: sum(q for d in WEEK_DAYS[day] for x, side, q in _orders(w, d) if (x, side) == (s, "buy"))
              for s in ("B", "C")}
    assert w.look is None, "the owner accepted nothing"
    assert bought["C"] > 0 and not [o for o in _orders(w, day) if o[1] == "buy"], res.report()
    assert float((w.sim.pos.get("C") or {}).get("qty") or 0) <= bought["C"], res.report()
    assert not [v for v in res.violations if "beyond the target" in v], res.report()


@pytest.mark.parametrize("week", WEEKS)
@pytest.mark.parametrize("ns", [(), (1,), (2,), (1, 2), (1, 3), (1, 2, 3, 4)], ids=str)
def test_e10_1_a_buy_is_never_released_by_a_second_read_of_the_same_pass(ns, week):
    """Third review of #2107: the pass's check of the unread orders failed, so no hold was set for C; the check for
    sales already made read the account again, succeeded, cleared the block, and C was bought twice (76, target 38)."""
    w, day = _both_unread(week)
    start = et(day, WEEKS[week][1]) + timedelta(minutes=5)  # counted from the first pass of the window
    n = [0]

    def fails(_):
        n[0] += w.clock() >= start
        return w.clock() >= start and n[0] in ns

    got = _fail(w, day, week, "positions", fails)
    res = w.run()
    assert sum(got) == len(ns), "a read that was to fail never came"
    _never_beyond_the_target(w, res, day)


@pytest.mark.parametrize("filled", [True, False], ids=["sale-made", "sale-never-filled"])
@pytest.mark.parametrize("week", WEEKS)
@pytest.mark.parametrize("seed", range(3))
def test_e10_1_whatever_reads_fail_no_stock_is_bought_beyond_its_target_and_due_sales_go_out(seed, week, filled):
    rng = random.Random(f"{seed}-{week}-{filled}")
    w, day = _both_unread(week, filled)
    odds = {"positions": rng.choice((0.3, 0.5, 0.7, 0.9)), "account": rng.choice((0.0, 0.3)),
            "open_orders": rng.choice((0.0, 0.3))}
    got = {call: _fail(w, day, week, call, lambda _n, p=p: rng.random() < p) for call, p in odds.items()}
    res = w.run()
    assert any(got["positions"]), "no read failed"
    _never_beyond_the_target(w, res, day)
    if not filled:
        assert ("B", "sell") in [o[:2] for o in _orders(w, day)], res.report()


@pytest.mark.parametrize("ok", [True, False])
def test_e10_1_a_pass_asks_the_account_once_for_its_buys_and_its_sales(ok):
    a = _Account({"r": {"B": 23}}, {"B": 0, "D": 7}, clean=ok)
    d, om = _daily(a), _Om(_order(), _order(side="buy", symbol="D", qty=7.0))
    for n in (1, 2):
        assert _left_out(d, om, B=0, D=7) == (["B"] if ok else [])
        assert a.asked == n and d._recheck_open is not ok
        assert not ok or "still unread" in d.gate.unread["D"]
