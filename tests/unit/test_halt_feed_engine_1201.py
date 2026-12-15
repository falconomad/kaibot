"""#1201 (audit 4, E-5), the engine side: the trade-halt feed (kaibot.ingest.trade_halts, #1489) on the live
multi-day send.

- A BUY of a stock the feed says is halted now (`halted(sym) is True`) is withheld through
  `PreSendGate.check(halted=True)`; one `buy_skipped_halted` event per stock and session.
- A SALE of a halted stock is held (no order, its protective stop stays) and asked again at every tick of the send
  window, the same retry a withheld order gets; never forced. One `sale_held_halted` event per stock and session.
  Once the stock trades again the sale goes out; a sale still held when the window ends is due at the next session.
- Unknown (`halted(sym) is None`: the feed is down, stale, outside its window) or no feed at all: nothing changes.
- The feed is read at most once per pass of the target loop, and a sale never waits for the quote read.

No test here reads the network: every feed is a fake, or the real `HaltFeed` with a fake fetch.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from test_live_daily import POL, Harness, _at
from test_presend_gate import Quoted, _first_plan, _orders_on, data  # noqa: F401  (the module's fixture)

from kaibot.broker.sim import NY
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.engine.execution import PreSendGate
from kaibot.engine.targets import Target
from kaibot.ingest import trade_halts as th
from kaibot.strategies import momentum as mom


class Feed:
    """A fake HaltFeed: `halts` symbol -> [(from, until)] (aware datetimes); `known` False: unknown; `fail`: raises."""

    def __init__(self, halts=None, known=True, fail=False):
        self.halts = dict(halts or {})
        self.known, self.fail = known, fail
        self.reads: list[datetime] = []

    def read(self, now):
        self.reads.append(now)
        if self.fail:
            raise RuntimeError("feed down")
        if not self.known:
            return th.unknown("feed down")
        return th.HaltStatus(True, frozenset(s for s, spans in self.halts.items()
                                             if any(a <= now < b for a, b in spans)), now)


def _harness(data, tmp_path, feed=None, quotes=True):  # noqa: F811
    s = mom.VERSIONS["trend_momentum"]
    cls = Quoted if quotes else Harness
    h = cls(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.live.halts = feed
    return s, h


def _events(h, kind):
    return [b for k, b in h.events if k == kind]


def _pass(h, rule, day, targets):
    """One pass of the target loop's pre-send check: (target, side, qty) -> the gate's answer."""
    check = h.live._gate_check(rule, day, [t for t, _, _ in targets])
    return [check(t, side, qty) for t, side, qty in targets]


def _stock(data, h):  # noqa: F811 (a stock of the view with a prior close)
    return sorted(x for x in data.symbols if x > "AAA")[0]


# ---------------------------------------------------------------- one pass of the gate


def test_a_buy_of_a_halted_stock_is_withheld_by_the_gate_with_one_event_per_stock_and_session(data, tmp_path):  # noqa: F811
    from test_live_daily import I0

    day = data.day(I0)
    feed = Feed()
    _, h = _harness(data, tmp_path, feed)
    (rule,) = h.live.active()
    b = _stock(data, h)
    feed.halts = {b: [(_at(day, time(15, 0)), _at(day, time(16, 0)))]}
    buy = Target(rule.name, b, 10, "buy")
    for minute in (50, 51, 52):
        h.clock.set(_at(day, time(15, minute)))
        (why,) = _pass(h, rule, day, [(buy, "buy", 10)])
        assert why == PreSendGate().check("buy", 10, close=None, quote=None, now=h.clock(), halted=True)
        assert buy.meta["presend"]["result"] == "withheld" and buy.meta["presend"]["checks"]["halt"]["halted"] is True
    ev = _events(h, "buy_skipped_halted")
    assert len(ev) == 1, ev  # once per stock and session, not once per tick
    assert ev[0]["symbol"] == b and ev[0]["session"] == str(day) and ev[0]["strategy"] == rule.name
    assert len(feed.reads) == 3  # one read per pass


def test_a_sale_of_a_halted_stock_is_held_and_never_waits_for_the_quote_read(data, tmp_path):  # noqa: F811
    from test_live_daily import I0

    day = data.day(I0)
    feed = Feed()
    _, h = _harness(data, tmp_path, feed)
    (rule,) = h.live.active()
    feed.halts = {"AAA": [(_at(day, time(15, 49)), _at(day, time(15, 53)))]}
    sale = Target(rule.name, "AAA", 0, "sell")
    for minute in (50, 52):
        h.clock.set(_at(day, time(15, minute)))
        (why,) = _pass(h, rule, day, [(sale, "sell", 5)])
        assert why and "halted" in why and "held" in why
        assert sale.meta["presend"]["result"] == "held"
    assert h.asked == []  # a sale never waits for (or triggers) the quote read
    ev = _events(h, "sale_held_halted")
    assert len(ev) == 1 and ev[0]["symbol"] == "AAA" and ev[0]["session"] == str(day)
    h.clock.set(_at(day, time(15, 53)))  # it trades again: the sale goes out, exactly as without the feed
    (why,) = _pass(h, rule, day, [(sale, "sell", 5)])
    assert why is None and sale.meta["presend"]["result"] == "pass"


def test_the_feed_is_read_at_most_once_per_pass(data, tmp_path):  # noqa: F811
    from test_live_daily import I0

    day = data.day(I0)
    feed = Feed()
    _, h = _harness(data, tmp_path, feed)
    (rule,) = h.live.active()
    names = sorted(x for x in data.symbols if x > "AAA")[:3]
    h.clock.set(_at(day, time(15, 51)))
    plan = [(Target(rule.name, "AAA", 0, "sell"), "sell", 5)] + [(Target(rule.name, x, 1, "buy"), "buy", 1)
                                                                    for x in names]
    assert _pass(h, rule, day, plan) == [None] * 4
    assert len(feed.reads) == 1


def test_unknown_a_broken_feed_or_no_feed_changes_nothing(data, tmp_path):  # noqa: F811
    from test_live_daily import I0

    day = data.day(I0)
    got = []
    for n, feed in enumerate((None, Feed(known=False), Feed(fail=True))):
        (tmp_path / str(n)).mkdir()
        _, h = _harness(data, tmp_path / str(n), feed)
        (rule,) = h.live.active()
        b = _stock(data, h)
        h.clock.set(_at(day, time(15, 51)))
        sale, buy = Target(rule.name, "AAA", 0, "sell"), Target(rule.name, b, 10, "buy")
        got.append(_pass(h, rule, day, [(sale, "sell", 5), (buy, "buy", 10)]))
        assert not _events(h, "buy_skipped_halted") and not _events(h, "sale_held_halted")
    assert got[0] == got[1] == got[2] == [None, None]


def test_without_quotes_a_halted_buy_is_still_withheld(data, tmp_path):  # noqa: F811
    """A path without a quote source but with a feed (not the live engine's wiring, which has both): the halt still
    withholds the buy, through the same gate."""
    from test_live_daily import I0

    day = data.day(I0)
    feed = Feed()
    _, h = _harness(data, tmp_path, feed, quotes=False)
    (rule,) = h.live.active()
    b = _stock(data, h)
    feed.halts = {b: [(_at(day, time(15, 0)), _at(day, time(16, 0)))]}
    h.clock.set(_at(day, time(15, 51)))
    (why,) = _pass(h, rule, day, [(Target(rule.name, b, 10, "buy"), "buy", 10)])
    assert why and "halted" in why


def test_the_real_feed_through_the_engine_fetches_at_most_once_a_minute_and_never_the_network(data, tmp_path):  # noqa: F811
    """The engine with the real `HaltFeed` and a fake fetch: one fetch a minute whatever the passes, and only inside
    the source's window (the send window lies inside it)."""
    from test_live_daily import I0

    day = data.day(I0)
    calls = []

    def fetch():
        calls.append(h.clock())
        now = h.clock()
        return (f'<?xml version="1.0"?><rss version="2.0" xmlns:ndaq="{th.NS}"><channel>'
                f"<pubDate>{now.strftime('%a, %d %b %Y %H:%M:%S GMT')}</pubDate><ndaq:numItems>0</ndaq:numItems>"
                "</channel></rss>").encode()

    feed = th.HaltFeed(fetch=fetch)
    _, h = _harness(data, tmp_path, feed)
    (rule,) = h.live.active()
    assert th.window(day) is not None  # the fixture's day is an NYSE session
    for sec in (0, 10, 20, 61):
        h.clock.set(_at(day, time(15, 51)) + timedelta(seconds=sec))
        _pass(h, rule, day, [(Target(rule.name, "AAA", 0, "sell"), "sell", 5)])
    assert len(calls) == 2
    h.clock.set(_at(day, time(17, 0)))  # outside the window: not fetched
    _pass(h, rule, day, [(Target(rule.name, "AAA", 0, "sell"), "sell", 5)])
    assert len(calls) == 2


# ---------------------------------------------------------------- the live daily path, session by session


def test_a_held_stock_halted_at_1550_is_sold_once_it_resumes(data, tmp_path):  # noqa: F811
    """The stock is halted from 15:49 to 15:53 on the session its sale is due: no order while it is halted, the sale
    goes out at the 15:53 tick under its first client order id, fills, and the send completes in its window."""
    (tmp_path / "dry").mkdir()
    s, _, _, dry = _first_plan(data, tmp_path)
    sale = min((o for o in dry.broker.orders.values() if o["side"] == "sell"), key=lambda o: int(o["id"][1:]))
    day = datetime.fromisoformat(sale["submitted_at"]).astimezone(NY).date()
    sym = sale["symbol"]
    feed = Feed({sym: [(_at(day, time(15, 49)), _at(day, time(15, 53)))]})
    _, h = _harness(data, tmp_path, feed)
    h.run()
    mine = [o for o in _orders_on(h, day) if o["symbol"] == sym and o["side"] == "sell"]
    assert len(mine) == 1, mine
    assert datetime.fromisoformat(mine[0]["submitted_at"]).astimezone(NY).time() == time(15, 53)
    assert mine[0]["status"] == "filled" and mine[0]["client_order_id"].endswith("-1")
    assert float(mine[0]["qty"]) == float(sale["qty"])
    ev = [b for b in _events(h, "sale_held_halted") if b["session"] == str(day)]
    assert len(ev) == 1 and ev[0]["symbol"] == sym
    assert [b for *_, b in h.journal.entries(kinds=("md_sent",)) if b["session"] == str(day)]  # completed
    # every other order of the run is the dry run's
    key = lambda o: (o["submitted_at"][:10], o["symbol"], o["side"], float(o["qty"]))  # noqa: E731
    assert sorted(map(key, h.broker.orders.values())) == sorted(map(key, dry.broker.orders.values()))


def test_a_halted_buy_candidate_is_skipped_and_bought_at_the_next_session(data, tmp_path):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    sym = buys[0]
    feed = Feed({sym: [(_at(day, time(9, 25)), _at(day, time(16, 5)))]})
    _, h = _harness(data, tmp_path, feed)
    h.run()
    assert not [o for o in _orders_on(h, day) if o["symbol"] == sym]
    got = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(h, day))
    want = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(dry, day) if o["symbol"] != sym)
    assert got == want and got
    ev = [b for b in _events(h, "buy_skipped_halted") if b["session"] == str(day)]
    assert len(ev) == 1 and ev[0]["symbol"] == sym
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    assert [(b["symbol"], b["side"]) for b in held] == [(sym, "buy")] and "halted" in held[0]["why"]
    nxt = data.day(data.index_of(day) + 1)
    later = [o for o in _orders_on(h, nxt) if o["symbol"] == sym]
    assert len(later) == 1 and later[0]["side"] == "buy" and later[0]["status"] == "filled"


# ---------------------------------------------------------------- wiring


def test_replays_and_research_have_no_feed(data, tmp_path):  # noqa: F811
    """Built without `halts` (research, replays, the DST world unless a scenario asks): no feed, nothing read."""
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    assert h.live.halts is None
    assert ld.for_engine.__kwdefaults__ is None or ld.for_engine.__kwdefaults__.get("halts") is None


def test_the_live_engine_builds_the_real_feed(monkeypatch):
    from kaibot.engine import __main__ as entry

    monkeypatch.setenv("KAIBOT_MULTIDAY", "on")
    seen = {}
    monkeypatch.setattr(ld, "for_engine", lambda eng, load, **kw: seen.update(kw) or "built")
    factory = entry.daily_path()
    assert factory(object()) == "built"
    assert isinstance(seen.get("halts"), th.HaltFeed)
