"""Audit 8, T8-2 (#1853, weekly stateful seed 953042285): a day order of an earlier session that the order manager
never read is no working order of today (`targets.ended_with_session`, soak of 5 Dec 2026), so its shares are bought
again unless the reconciliation knows that the venue has them. The seed's program had no reconciliation; the live
engine has one, but it stood on the session-start check: a clean check was never repeated and the minute drift check
leaves out a stock with an open order. Shown here on the whole engine (the book loop):

- the venue shows yesterday's fill only after 09:30, and order lookups and activities fail from then on: before the
  fix 23 more shares were bought (46 held, target 23) without a word;
- two rules traded the stock in opposite directions and neither fill was read: the shares and the cash agree, so no
  reconciliation can see it, and the second rule bought again.

Now such an order makes the send reconcile again first. Buys wait while it fails or differs, sales go out, every pass
of the window tries again, and a window that ends without a clean check is said in plain words."""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, D3, VENUE_CASH, Scripted2, World, et

from kaibot.broker.protocol import BrokerError
from kaibot.engine import live_daily as ld
from kaibot.risk.profiles import load_profiles

SEEN = "10:00"  # when the venue's reads show the fill (after the session-start check)


def _down(*_a, **_k):
    raise BrokerError(503, "planted: unavailable")


def _plant(w: World, call: str, when, answer) -> None:
    """`call` of the venue answers `answer(*args)` while `when()`, else as the venue does."""
    real = getattr(w.faulty, call)
    setattr(w.faulty, call, lambda *a, **k: answer(*a, **k) if when() else real(*a, **k))


def _unread(w: World, day: str, nxt: str, until: str = "16:20", late: bool = False, activities=lambda *a, **k: []):
    """From the send of `day` to `until` of `nxt`: order lookups down, no fill activity (`activities`). `late`: the
    venue's positions and cash show the fill only from SEEN on, and the activities are down from then on."""
    now, a, b, seen = w.clock, et(day, "15:50"), et(nxt, until), et(nxt, SEEN)
    out = lambda: a <= now() < b  # noqa: E731
    hidden = lambda: late and a <= now() < seen  # noqa: E731
    _plant(w, "order", out, _down)
    _plant(w, "order_by_client_id", out, _down)
    _plant(w, "activities", out, lambda *x, **k: _down() if late and now() >= seen else activities(*x, **k))
    real = w.faulty.account
    _plant(w, "positions", hidden, lambda *x, **k: {})
    _plant(w, "account", hidden, lambda *x, **k: {**real(), "cash": str(VENUE_CASH)})


def _orders(w: World, day: str) -> list[tuple]:
    from kaibot.broker.sim import NY
    return [(o["symbol"], o["side"], float(o["qty"])) for o in w.sim.orders.values()
            if str(o["submitted_at"]) and _ny_day(o, NY) == day]


def _ny_day(o: dict, tz) -> str:
    from datetime import datetime
    return str(datetime.fromisoformat(str(o["submitted_at"])).astimezone(tz).date())


def _events(w: World, step: str) -> list[dict]:
    return [e["payload"] for e in w.replica.tables["event"]
            if e["type"] == "multi_day_error" and e["payload"].get("step") == step]


def test_a_fill_the_venue_shows_after_the_session_start_is_not_bought_again():
    w = World(quiet({D1: ("B",)}, book_loop=True))
    _unread(w, D1, D2, late=True)
    res = w.run()
    assert _orders(w, D1) == [("B", "buy", 23.0)]
    assert _orders(w, D2) == [], res.report()
    assert not [v for v in res.violations if "beyond the target" in v], res.report()
    (said,) = _events(w, "buys_not_checked")
    assert said["session"] == D2 and said["symbols"] == ["B"] and "not sent" in said["action"]


def test_the_check_is_tried_again_in_the_window_and_the_buy_goes_out_once_it_is_clean():
    """The buy of D1 never filled (held at the venue to its close), the lookups and activities come back at 15:53:
    the carry goes out in the same window, and nothing is said about buys that waited to the end."""
    from kaibot.broker.faulty import Forced

    w = World(quiet({D1: ("B",)}, book_loop=True, forced=(Forced("hold", f"-B-{D1.replace('-', '')}-buy", "never"),)))
    now = w.clock
    _plant(w, "order", lambda: et(D1, "15:50") <= now() < et(D2, "15:53"), _down)
    _plant(w, "activities", lambda: et(D2, "15:45") <= now() < et(D2, "15:53"), _down)
    res = w.run()
    assert _orders(w, D2) == [("B", "buy", 23.0)], res.report()
    assert not _events(w, "buys_not_checked")


@pytest.mark.parametrize("broken", [False, True], ids=["differs", "check-raises"])
def test_a_sale_goes_out_while_the_buys_wait(broken, monkeypatch):
    if broken:  # a defect in the check itself never holds a sale
        def raises(self, symbols):
            raise RuntimeError("planted")

        monkeypatch.setattr(ld.EngineAccount, "fresh_reconcile", raises)
    w = World(quiet({D1: ("B",), D2: ("B", "C"), D3: ("C", "D")}, book_loop=True))
    _unread(w, D2, D3, late=True)
    res = w.run()
    assert _orders(w, D2) == [("C", "buy", _orders(w, D2)[0][2])]
    assert ("B", "sell", 23.0) in _orders(w, D3), res.report()
    assert not [o for o in _orders(w, D3) if o[:2] == ("C", "buy")], res.report()
    assert _events(w, "buys_not_checked")[0]["session"] == D3


@pytest.mark.parametrize("both", [True, False], ids=["opposite", "one-side"])
def test_two_rules_unread_fills_that_cancel_out_are_not_bought_again(both):
    """Rule 1 sold B and rule 2 bought it in one session (the sale filled first, so the venue took both). Neither
    fill is read: ledger 23 (rule 1), venue 23 (rule 2), the same cash to a few cents. `one-side`: rule 2 alone, its
    order read as always: the stock's two rules do not make a buy wait for nothing."""
    w = World(quiet({D1: ("B",), D2: ()} if both else {D1: (), D2: ()}, book_loop=True, rules=2))
    second = Scripted2(plan=((D2, ("B",)),))
    w.rules[1] = ld.Rule(second, w._builder(second, load_profiles()["balanced"]))
    w.sim.wash_check = False  # at the real venue the sale fills within the second, before the buy arrives
    if both:
        _unread(w, D2, D3)
    res = w.run()
    assert ("B", "buy", 23.0) in _orders(w, D2)
    assert not [o for o in _orders(w, D3) if o[1] == "buy"], res.report()
    if both:
        assert _events(w, "buys_not_checked")[0]["symbols"] == ["B"]
