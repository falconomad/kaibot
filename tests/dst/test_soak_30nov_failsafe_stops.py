"""The nightly soak of 30 Nov 2026 (run 46370097723, main at 1e03bf16): seeds 797021937, 797022191 and 797023025.

Their traces are full of broker 429s, but the 429s are not what broke them: each seed still fails with `rate_limit`
switched off, and passes with its corporate action switched off (the dice are keyed by fault, so one fault off
leaves the others' draws as they were). What they share is a watchdog stop the engine's order manager never knew.

- 797021937 (a 2-for-1 split under that stop): fixed by #911 (the split booked at its announced ratio).
- 797023025 (a 2-for-1 split): the engine, killed after the 15:50 send, came back after the close. Its start-up
  adopts the fail-safe stops of the sleeves the ledger holds BEFORE it books the fills, so the watchdog's stop on
  the buy that filled while it was down was not adopted. At the next open the split made the stop fill (at its
  pre-split price); a fill on an unknown order, adopted only at a send, which kept every buy back for two
  sessions: the 12a miss at 1e03bf16, and the unbought name on main.
- 797022191 (a cash merger): the watchdog's stop rested in a stock the merger removed. The account guard took it
  for an unknown order (a stop is not a "working symbol" and the stock was no longer held) and stopped every buy
  for good.

Fixed in the engine: the start-up adopts again for the sleeves its sync booked (`LiveDaily._adopt_booked_at_start`);
a fail-safe stop that filled while the engine ran is adopted at the next read of the fills
(`LiveDaily._adopt_filled_stops`); a cash merger cancels the daily path's working orders in the stock
(`LiveDaily.cancel_symbol`), and the account guard counts an order the order manager placed or adopted as known.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from scenarios import quiet
from world import D1, D2, D3, Outage, et, run_scenario

from kaibot.broker.faulty import Forced, _minute
from kaibot.engine import live_daily as ld

# Audit 6 (E36-2 #1539, E36-7 #1544): these seeds' story is a fail-safe stop on the live rule, which the fail-safes no
# longer place (and the engine now cancels at its next sync): the world they were found in (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

# D1 buys B at 15:50; the engine is killed at 15:51, before the fill is booked, and is back at 16:36: the watchdog
# has rested an emergency stop on B meanwhile. Before D2's open B splits 2-for-1 (or is bought for cash)
KILLED_AFTER_SEND = (Outage(et(D1, "15:51"), 45, kill=True),)
SPLIT = quiet({D1: ("B",), D2: ("C",)}, watchdog=True, book_loop=True, outages=KILLED_AFTER_SEND,
              forced=(Forced("ca_split", f"B|{D2}", 2),))
MERGER = quiet({D1: ("B",), D2: (), D3: ("C",)}, watchdog=True, book_loop=True, outages=KILLED_AFTER_SEND,
               forced=(Forced("ca_merger", f"B|{D2}", 1.2),))


def _no_start_adoption(monkeypatch):
    monkeypatch.setattr(ld.LiveDaily, "_adopt_booked_at_start", lambda self, om, before, today: [])


def _no_running_adoption(monkeypatch):
    monkeypatch.setattr(ld.LiveDaily, "_adopt_filled_stops", lambda self, om: [])


def _no_merger_adoption(monkeypatch):
    monkeypatch.setattr(ld.LiveDaily, "_adopt_gone", lambda self, symbol: [])


def _buys(res, day: str, symbol: str) -> list[str]:
    tag = f"-{symbol}-{day.replace('-', '')}-buy-"
    return [t for t in res.trace if " om_intent " in t and tag in t]


def _dmstop(res, symbol: str) -> list[str]:
    return [t for t in res.trace if f"kbdm-trend_momentum-{symbol}-" in t and "dmstop" in t]


def test_the_start_adopts_the_watchdog_stop_on_a_buy_it_books():
    res = run_scenario(SPLIT)
    assert res.ok, res.report()
    adopted = [t for t in _dmstop(res, "B") if " om_intent " in t]
    assert adopted and adopted[0].startswith(f"{D1[5:]} 16:"), res.report()  # at the start, on D1's evening
    assert _buys(res, D2, "C"), res.report()


def test_a_fail_safe_stop_that_fills_while_the_engine_runs_is_adopted_at_the_next_read(monkeypatch):
    """Without the start's adoption (as before): the stop fills at D2's open and is booked within minutes, not at
    D2's send, so C is bought in D2's window."""
    _no_start_adoption(monkeypatch)
    res = run_scenario(SPLIT)
    assert res.ok, res.report()
    fill = [t for t in _dmstop(res, "B") if " fill " in t]
    assert fill and fill[0].startswith(f"{D2[5:]} 09:"), res.report()
    assert _buys(res, D2, "C"), res.report()


def test_without_either_adoption_the_buys_wait_behind_a_foreign_fill(monkeypatch):
    """The teeth: both adoptions planted away (the engine at 1e03bf16): C is not bought on D2."""
    _no_start_adoption(monkeypatch)
    _no_running_adoption(monkeypatch)
    res = run_scenario(SPLIT)
    assert not _buys(res, D2, "C"), res.report()


def test_a_stop_in_a_stock_a_cash_merger_removed_is_cancelled_and_never_blocks_the_buys():
    res = run_scenario(MERGER)
    assert res.ok, res.report()
    assert any("dmstop" in t and "state=canceled" in t for t in res.trace), res.report()
    assert _buys(res, D3, "C"), res.report()


def test_the_account_guard_knows_the_managers_own_stop_while_its_cancel_is_lost(monkeypatch):
    """The merger's cancel planted away: the stop rests on, the guard still lets the buys out (it is the engine's
    own order, adopted at the start)."""
    monkeypatch.setattr(ld.LiveDaily, "cancel_symbol", lambda self, symbol, why: [])
    res = run_scenario(MERGER)
    assert res.ok, res.report()
    assert _buys(res, D3, "C"), res.report()


def test_without_the_start_adoption_the_merged_stop_blocks_every_buy(monkeypatch):
    """The teeth: the stop never adopted (as at 1e03bf16: no start-up adoption, and since the soak of 13 Dec no
    adoption by the merger's cancel either), so neither the cancel nor the guard knows it."""
    _no_start_adoption(monkeypatch)
    _no_merger_adoption(monkeypatch)
    res = run_scenario(MERGER)
    assert any("latest decision wanted ('C',)" in v for v in res.violations), res.report()


# Nightly soak of 12-13 Dec 2026 (run 49135274574, seed 626475047, christmas_no_calendar): the engine is PAUSED (not
# killed) for two minutes after D1's buy filled, so the watchdog rests its emergency stop on B and the engine wakes in
# the same process: no start-up, so no start-up adoption. The cash merger at D2's open removed B before any send
# adopted the stop; `cancel_symbol` cancelled only the orders the manager knew, the stop rested on and the account
# guard stopped every buy for good (C never bought).
PAUSED_AFTER_FILL = (Outage(et(D1, "15:54"), 2, kill=False),)
MERGER_PAUSED = quiet({D1: ("B",), D2: (), D3: ("C",)}, watchdog=True, book_loop=True, outages=PAUSED_AFTER_FILL,
                      forced=(Forced("ca_merger", f"B|{D2}", 1.2),))


def test_a_fail_safe_stop_never_adopted_is_cancelled_by_the_cash_merger_and_never_blocks_the_buys():
    res = run_scenario(MERGER_PAUSED)
    assert res.ok, res.report()
    assert any("dmstop" in t and "state=canceled" in t for t in res.trace), res.report()
    assert _buys(res, D3, "C"), res.report()


def test_without_the_merger_adoption_the_paused_engines_stop_blocks_every_buy(monkeypatch):
    """The teeth (main at 9070f8f): the merger's cancel adopts nothing, the stop rests on, C is never bought."""
    _no_merger_adoption(monkeypatch)
    res = run_scenario(MERGER_PAUSED)
    assert any("latest decision wanted ('C',)" in v for v in res.violations), res.report()


def test_the_merger_cancel_of_an_unadopted_stop_is_tried_again_when_open_orders_were_unreadable(monkeypatch):
    """The open orders unreadable at the merger's cancel (the adoption returns None): asked again at the next sync,
    so the stop is cancelled and the buys go out on D3."""
    from kaibot.engine import protect

    real, calls = protect.ProtectiveStops.adopt, []

    def first_unread(self, sleeves, session=None, only=None):
        calls.append(only)
        if only == {"B"} and len(calls) == 1:
            return None
        return real(self, sleeves, session, only)

    monkeypatch.setattr(protect.ProtectiveStops, "adopt", first_unread)
    res = run_scenario(MERGER_PAUSED)
    assert res.ok, res.report()
    assert any("dmstop" in t and "state=canceled" in t for t in res.trace), res.report()
    assert _buys(res, D3, "C"), res.report()


# ---------------------------------------------------------------- 429s in the send window (audit 3, T-5)
CALLS = ("submit", "order", "order_by_client_id", "open_orders", "activities", "positions", "account", "clock")


def _storm(day: str, start: str, minutes: int, calls=CALLS) -> tuple[Forced, ...]:
    t0 = et(day, start)
    return tuple(Forced("rate_limit", f"{c}|{_minute(t0 + timedelta(minutes=k))}") for c in calls
                 for k in range(minutes))


STORM = quiet({D1: ("B",), D2: ("C",)}, book_loop=True, forced=_storm(D2, "15:50", 4, ("submit",)))


@pytest.mark.parametrize("minutes, calls, by, buy", [(4, ("submit",), "15:54", True), (6, CALLS, "15:56", False)])
def test_a_due_sale_reaches_the_venue_in_its_window_through_429s(minutes, calls, by, buy):
    """D1 buys B, D2 sells it: every call named is answered 429 from 15:50 for `minutes` minutes. A submit answered
    429 never reached the venue: rejected as not taken (`orders.NOT_TAKEN`), the send stays open and the loop sends
    a new attempt at the next pass (one a minute; the live adapter's own retries and backoff sit inside each
    attempt) until the venue takes one, inside the window (to 15:57). The buy goes out the same way, unless every
    call failed long enough for the loop-errors halt (3 in a row) to stop entries for the rest of the window
    (`buy` False)."""
    res = run_scenario(quiet({D1: ("B",), D2: ("C",)}, book_loop=True, forced=_storm(D2, "15:50", minutes, calls)))
    assert res.ok, res.report()
    took = [t for t in res.trace if " om_state " in t and "-B-" in t and "-sell-" in t and "state=accepted" in t]
    assert took and took[0][:11] <= f"{D2[5:]} {by}", res.report()
    assert buy == any(" om_state " in t and "-C-" in t and "-buy-" in t and "state=accepted" in t
                      and t.startswith(D2[5:]) for t in res.trace), res.report()
    attempts = {t.split("coid=")[1].split()[0] for t in res.trace if " om_intent " in t and "-B-" in t
                and "-sell-" in t and t.startswith(D2[5:])}
    assert 1 <= len(attempts) <= minutes + 1, attempts  # bounded: at most one attempt a pass (one a minute)


def test_closing_the_send_on_an_unknown_submit_is_a_violation(monkeypatch):
    """The teeth (the engine before this fix): a 429 made the order `unknown`, the send closed at the next pass with
    its shares counted as working, and the sale waited for the next session; the oracle (tightened: a 429 is not a
    sale that reached the venue) says so."""
    from kaibot.engine import orders

    real = orders.OrderManager._state

    def as_before(self, r, state, **kw):
        if state is orders.St.REJECTED and str(kw.get("reason") or "").startswith("429: "):
            state = orders.St.UNKNOWN
        return real(self, r, state, **kw)

    monkeypatch.setattr(orders.OrderManager, "_state", as_before)
    monkeypatch.setattr(ld.LiveDaily, "_unconfirmed", lambda self, rule, session: [])  # #944's half, planted away
    res = run_scenario(STORM)
    assert any("invariant 12a: the due sale of B" in v for v in res.violations), res.report()
