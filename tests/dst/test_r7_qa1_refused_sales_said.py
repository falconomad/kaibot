"""R7-QA-1: every sale the broker refused is said once, whatever another sale waits for. Written before the fix.

Since R7-ORDER-1 one sale whose first answer was lost held back the evening alarm of every stock for ten minutes, and
the alarm was only looked at during the session: past 16:00 (or with the engine down at the end of the window) nothing
was said at all. Now a plainly refused sale is said when the window ends, a doubtful one ("still being checked") at the
last pass before the close at the latest, and both after the close or after a restart when the engine was down then."""

from __future__ import annotations

import pytest
from scenarios import quiet, quiet_in
from world import D1, D2, D3, Outage, Week, World, et

from kaibot.broker.protocol import BrokerError

NO = BrokerError(403, '{"code":40310000,"message":"account is restricted"}')
EARLY = Week("early", ("2026-07-31", D1, D2, D3, "2026-08-06"), closes=((D2, "13:00"),))


def lost_then(no: BrokerError) -> BrokerError:
    e = BrokerError(0, "a try had no answer, its repeat was turned away")
    e.repeat = no
    return e


def go(doubtful: str | None = None, lookups_until: str | None = None, plain: tuple = ("C",),
       start: str = "15:50", s=None, **kw):
    """Every sale of D2 is refused with a 403. B's try from `doubtful` on has no answer and its repeat a 403
    (before it: a 429; None: every try is a plain 403); lookups of B by client id fail until `lookups_until`."""
    names = ("B", *plain)
    w = World(s or quiet({D1: names, D2: ()}, book_loop=True, **kw))
    submit, look, lost = w.sim.submit, w.sim.order_by_client_id, []

    def faulty(q):
        now = w.clock()
        if q.side == "sell" and et(D2, start) <= now < et(D2, "23:59"):
            if q.symbol != "B" or doubtful is None:
                raise NO
            if now < et(D2, doubtful):
                raise BrokerError(429, "too many requests")
            lost.append(q.client_order_id)
            raise lost_then(NO)
        return submit(q)

    def lookup(c):
        if lookups_until and c in lost and w.clock() < et(D2, lookups_until):
            raise BrokerError(503, "down")
        return look(c)

    w.sim.submit, w.sim.order_by_client_id = faulty, lookup
    res = w.run()
    assert res.ok, res.report()
    return w, res


def alarms(w) -> list[dict]:
    return [e["payload"] for e in w.replica.tables.get("event", []) if e.get("type") == "multi_day_sale_refused"]


def said(w, *names: str) -> dict[str, dict]:
    """symbol -> its alarm: one each, all of D2."""
    got = [(x[1], a) for a in alarms(w) for x in a["sales"]]
    assert sorted(s for s, _ in got) == sorted(names) and {a["session"] for _, a in got} == {D2}, got
    return dict(got)


def at(res, symbol: str) -> str:
    """The minute (day and time) the alarm of `symbol` was journalled as said."""
    (line,) = [t for t in res.trace if " md_sale_refused " in t and f"'{symbol}'" in t]
    return line[:11]


def checking(alarm: dict) -> bool:
    assert ("still being checked" in alarm["action"]) == bool(alarm.get("checking"))
    return bool(alarm.get("checking"))


# ------------------------------------------------------------ the second person's four cases (w4.py)
def test_the_plain_one_is_said_at_once_and_the_doubtful_one_when_it_is_settled():
    w, res = go("15:56")
    got = said(w, "B", "C")
    assert at(res, "C") == "08-04 15:57" and "08-04 15:57" < at(res, "B") < "08-04 16:00"
    assert not checking(got["B"]) and not checking(got["C"])


@pytest.mark.parametrize("until", ["16:05", "15:59"])
def test_lookups_down_near_the_close_hold_back_no_alarm(until):
    w, res = go("15:56", until)
    got = said(w, "B", "C")
    assert at(res, "C") == "08-04 15:57" and at(res, "B") == "08-04 15:59"
    assert not checking(got["C"]) and checking(got["B"]) and "403" in got["B"]["sales"][0][3]


@pytest.mark.parametrize("down", [3, 6, 120])
def test_an_engine_down_at_the_end_of_the_window_says_both_after_the_close(down):
    w, res = go("15:56", outages=(Outage(et(D2, "15:57"), down, effects=6),))
    assert w.stats["kills"] == 1
    said(w, "B", "C")
    assert min(at(res, "B"), at(res, "C")) >= "08-04 16:00"


# ------------------------------------------------------------ one stock alone (w2.py)
@pytest.mark.parametrize("doubtful", [None, "15:56"], ids=["plain", "lost"])
@pytest.mark.parametrize("when, down", [("15:57", 1), ("15:57", 3), ("15:57", 120), ("15:58", 1), ("15:58", 6)])
def test_one_refused_sale_and_a_restart_around_the_end_of_the_window(doubtful, when, down):
    w, _ = go(doubtful, plain=(), outages=(Outage(et(D2, when), down, effects=1),))
    said(w, "B")


@pytest.mark.parametrize("until", ["16:00", "16:07", "18:00"])
def test_one_refused_sale_and_lookups_down_past_the_close(until):
    w, res = go("15:56", until, plain=())
    assert checking(said(w, "B")["B"]) and at(res, "B") == "08-04 15:59"


# ------------------------------------------------------------ and
def test_an_engine_down_until_the_next_morning_says_them_then():
    w, res = go("15:56", outages=(Outage(et(D2, "15:57"), 18 * 60, effects=6),))
    said(w, "B", "C")
    assert max(at(res, "B"), at(res, "C")) < "08-05 15:50"


def test_a_restart_in_the_evening_says_nothing_again():
    w, _ = go("15:56", "16:05", outages=(Outage(et(D2, "16:30"), 2),))
    said(w, "B", "C")


@pytest.mark.parametrize("until, down", [(None, 0), ("13:05", 0), (None, 6)], ids=["healthy", "lookups", "down"])
def test_an_early_close(until, down):
    kw = {"outages": (Outage(et(D2, "12:57"), down, effects=6),)} if down else {}
    w, res = go("12:56", until, start="12:50", s=quiet_in(EARLY, {D1: ("B", "C"), D2: ()}, book_loop=True, **kw))
    got = said(w, "B", "C")
    if down:
        assert at(res, "C") >= "08-04 13:00"
    else:
        assert at(res, "C") == "08-04 12:57" and at(res, "B") <= "08-04 12:59"
        assert checking(got["B"]) == bool(until)

