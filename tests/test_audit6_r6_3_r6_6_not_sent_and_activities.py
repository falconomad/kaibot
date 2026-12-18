"""#1561 (audit 6, R6-3) and #1564 (R6-6): the Alpaca adapter's two silent cases. Written before the fix.

R6-3: when the local request budget had no slot before the 20 s deadline, `_Http.call` raised status 0 without sending
anything. Status 0 means "no answer, the order may be at the venue": the order manager booked the order `unknown`,
blocked the symbol and, two lookups later, called it lost; a buy was then held for the day. A call that never left
the process is now `NotSent`, which the order manager books like the venue's 429: not taken, a new attempt next pass.

R6-6: `activities()` stopped after 50 pages of 100 rows and returned what it had, oldest first, as if complete. It now
raises when the last page is still full, and a journal with no fill yet starts its read at its first order or the
reconciliation's `recon_fills_since`, never at the account's first fill.
"""

from __future__ import annotations

import urllib.error
from datetime import UTC, datetime, timedelta

import pytest

from kaibot.broker import alpaca
from kaibot.broker.protocol import BrokerError, NotSent, OrderRequest
from kaibot.engine.fence import unproved
from kaibot.engine.orders import FILL_LOOKBACK, OrderManager, St, client_order_id, refusal

T0 = datetime(2026, 12, 17, 20, 50, 10, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


class NoSlot:
    """A budget with no slot before any deadline (150 calls already made in this minute)."""

    def __init__(self, slot=False):
        self.clock, self.waited, self.slot = Clock(), 0.0, slot

    def reserve(self, latest=None):
        return self.clock.monotonic() if self.slot else None

    def acquire(self):
        return self.clock.monotonic()

    def backoff(self, s):
        self.clock.sleep(s)


def _http(budget):
    h = alpaca._Http("k", "s", source="alpaca_trading", budget=budget, timeout_s=6.0, deadline_s=20.0)
    n = {"sent": 0}

    def opener(req, timeout=None):
        n["sent"] += 1
        budget.clock.sleep(6.0)
        raise urllib.error.URLError("timed out")

    h._open = opener
    return h, n


# ---------------------------------------------------------------- R6-3: the adapter
def test_r6_3_a_call_with_no_budget_slot_before_the_deadline_is_not_sent():
    h, n = _http(NoSlot())
    with pytest.raises(NotSent) as e:
        h.call("POST", "https://paper/v2/orders", body={"client_order_id": "c1"})
    assert n["sent"] == 0
    assert isinstance(e.value, alpaca.AlpacaError) and isinstance(e.value, BrokerError)
    assert e.value.status == 0 and "not sent" in e.value.body
    assert refusal(e.value) == "not_taken"


def test_r6_3_a_call_that_went_out_and_got_no_answer_is_still_unknown():
    h, n = _http(NoSlot(slot=True))
    with pytest.raises(alpaca.AlpacaError) as e:
        h.call("POST", "https://paper/v2/orders", body={"client_order_id": "c1"})
    assert n["sent"] >= 1
    assert not isinstance(e.value, NotSent)
    assert e.value.status == 0 and refusal(e.value) == "unknown"


# ---------------------------------------------------------------- R6-3: the order manager
class J:
    def __init__(self):
        self.rows = []

    def append(self, kind, body):
        self.rows.append((len(self.rows), None, kind, dict(body)))

    def entries(self, kinds=None):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


class Venue:
    def __init__(self, answers=(), pages=None):
        self.answers, self.calls, self.after = list(answers), [], []

    def submit(self, o):
        self.calls.append(o.client_order_id)
        a = self.answers.pop(0) if self.answers else None
        if isinstance(a, BaseException):
            raise a
        return {"id": f"o{len(self.calls)}", "client_order_id": o.client_order_id, "status": "new",
                "qty": str(o.qty), "filled_qty": "0", "symbol": o.symbol, "side": o.side, "type": o.type}

    def activities(self, after=None, types=("FILL",)):
        self.after.append(after)
        return []

    def order_by_client_id(self, c):
        return None

    def open_orders(self):
        return []

    def positions(self):
        return {}


def _send(om, attempt):
    coid = client_order_id(1, "trend_momentum", "AAPL", "2026-12-17", "buy", attempt)
    return om.submit(OrderRequest("AAPL", "buy", 10, "market", "day", coid), strategy="trend_momentum",
                     purpose="buy", session="2026-12-17")


def test_r6_3_a_submit_that_was_never_sent_is_not_taken_and_the_next_pass_sends_a_new_attempt():
    v = Venue([NotSent(0, "not sent: POST https://paper/v2/orders: no request slot before the 20 s deadline")])
    om = OrderManager(v, J(), lambda: T0, run_id=None)
    r = _send(om, 1)
    assert r.state is St.REJECTED, (r.state, r.reason)
    assert unproved(r.reason), r.reason  # the daily path keeps its send open and sends again (fence.unproved)
    assert "not sent" in r.reason and not str(r.reason).startswith("lost")
    assert om.blocked("AAPL") is None and not om.refusals and not om.lost
    nxt = om.next_coid(1, "trend_momentum", "AAPL", "2026-12-17", "buy")
    assert nxt != r.coid
    r2 = om.submit(OrderRequest("AAPL", "buy", 10, "market", "day", nxt), strategy="trend_momentum", purpose="buy",
                   session="2026-12-17")
    assert r2.state is not St.REJECTED and len(v.calls) == 2


def test_r6_3_the_fence_still_tells_a_venue_refusal_apart():
    assert not unproved("403: insufficient buying power")
    assert not unproved("0: giving up on POST https://paper/v2/orders: deadline 20 s")


# ---------------------------------------------------------------- R6-6: the adapter's pages
def _paper(rows_per_page):
    b = alpaca.AlpacaPaper.__new__(alpaca.AlpacaPaper)
    b.base = "https://paper"
    calls = []

    class Http:
        def call(self, method, url, params=None, body=None):
            calls.append(dict(params or {}))
            k = len(calls)
            n = rows_per_page(k)
            return [{"id": f"a{k}-{i}", "activity_type": "FILL"} for i in range(n)]

    b.http = Http()
    return b, calls


def test_r6_6_activities_raises_when_the_last_page_is_still_full():
    b, calls = _paper(lambda k: alpaca.ACTIVITY_PAGE)
    with pytest.raises(BrokerError) as e:
        b.activities(T0 - timedelta(days=1))
    assert len(calls) == alpaca.ACTIVITY_MAX_PAGES
    assert "truncated" in str(e.value.body)


def test_r6_6_a_complete_read_ends_on_a_short_page():
    b, calls = _paper(lambda k: alpaca.ACTIVITY_PAGE if k < 3 else 7)
    rows = b.activities(T0 - timedelta(days=1))
    assert len(rows) == 2 * alpaca.ACTIVITY_PAGE + 7 and len(calls) == 3


# ---------------------------------------------------------------- R6-6: where a fresh journal starts its read
def test_r6_6_a_journal_without_fills_reads_from_recon_fills_since_not_the_accounts_first_fill():
    j = J()
    since = T0 - timedelta(hours=3)
    j.append("recon_fills_since", {"ts": since.isoformat()})
    v = Venue()
    om = OrderManager(v, j, lambda: T0, run_id=None)
    om.read_fills()
    assert v.after == [since - FILL_LOOKBACK]


def test_r6_6_a_journal_without_fills_reads_from_its_first_order():
    v = Venue()
    t = [T0 - timedelta(hours=5)]
    om = OrderManager(v, J(), lambda: t[0], run_id=None)
    _send(om, 1)
    t[0] = T0
    om.read_fills()
    assert v.after == [T0 - timedelta(hours=5) - FILL_LOOKBACK]


def test_r6_6_a_journal_with_nothing_reads_from_now():
    v = Venue()
    om = OrderManager(v, J(), lambda: T0, run_id=None)
    om.read_fills()
    assert v.after == [T0 - FILL_LOOKBACK]
