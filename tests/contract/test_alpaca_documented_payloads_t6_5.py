"""T6-5 (#1686, audit 6): Alpaca paper's answers, as Alpaca DOCUMENTS them, through the engine's real decoders.

Until now every venue answer in the net was written by this team twice (tests/contract/fake_alpaca_http.py and
broker/sim.py), and the contract test only proves the two fakes agree. tests/fixtures/alpaca_paper_documented/ holds
order, activity, account and position answers built field by field from Alpaca's API reference (fetched 17 Dec 2026;
see the folder's README.md: they are NOT recordings of the paper account, which this team may not call), and one
session of one buy (accepted, filled 4 then 6 a minute apart, the activities read again after the fill).

Each is passed through what the engine runs on a real answer: the paper adapter `AlpacaPaper` (its HTTP layer given
the fixture instead of the network), `payloads.checked` (#545), the order manager's fill booking and order polling,
the dividend amount and the account check. When the owner records real answers on the Mac (docs/ops/replay.md), they
go in a folder beside this one and this file runs over both.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path

import pytest
from adapter_drivers import _Time

from kaibot.broker import payloads
from kaibot.broker.alpaca import ORDER_DEADLINE_S, ORDER_TIMEOUT_S, AlpacaPaper, _Http
from kaibot.broker.protocol import OrderRequest
from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.engine import live_daily as ld
from kaibot.engine.clock import SimClock
from kaibot.engine.journal import Journal
from kaibot.engine.orders import OrderManager, St, client_order_id

DOCS = Path(__file__).resolve().parents[1] / "fixtures" / "alpaca_paper_documented"
PAPER = "https://paper-api.alpaca.markets"
# Alpaca's documented order statuses (Order schema, `status`)
STATUSES = {"new", "partially_filled", "filled", "done_for_day", "canceled", "expired", "replaced", "pending_cancel",
            "pending_replace", "accepted", "pending_new", "accepted_for_bidding", "pending_review", "stopped",
            "rejected", "suspended", "calculated", "held"}
ORDERS = sorted(DOCS.glob("order_*.json"))
COID = client_order_id("1", "trend_momentum", "A", "2026-09-15", "buy", 1)


def load(name: str):
    return json.loads((DOCS / name).read_text().replace("{coid}", COID))


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Venue:
    """The paper endpoint answering from the fixtures: `answers` (method, path) -> JSON or a callable."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, str], object] = {}
        self.requests: list[tuple[str, str, dict, dict | None]] = []

    def opener(self, req, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        assert f"{url.scheme}://{url.netloc}" == PAPER, req.full_url  # never anywhere else
        body = json.loads(req.data) if req.data else None
        self.requests.append((req.get_method(), url.path, dict(urllib.parse.parse_qsl(url.query)), body))
        out = self.answers.get((req.get_method(), url.path))
        if out is None:
            raise urllib.error.HTTPError(PAPER, 404, "not found", {}, io.BytesIO(b'{"message":"not found"}'))
        out = out(body) if callable(out) else out
        return _Response(json.dumps(out).encode())


def adapter(venue: Venue) -> AlpacaPaper:
    b = AlpacaPaper("documented-fixture-key", "documented-fixture-secret")  # never sent anywhere: see Venue
    t = _Time()
    b.http = _Http("documented-fixture-key", "documented-fixture-secret",
                   budget=Budget("alpaca_trading", BudgetSpec(), t), opener=venue.opener, sleep=t.sleep,
                   timeout_s=ORDER_TIMEOUT_S, deadline_s=ORDER_DEADLINE_S)
    return b


# ---------------------------------------------------------------- one answer at a time


@pytest.mark.parametrize("path", ORDERS, ids=[p.stem for p in ORDERS])
def test_t6_5_every_documented_order_answer_is_read_by_the_adapter_unmarked(path):
    o = load(path.name)
    assert o["status"] in STATUSES
    v = Venue()
    v.answers[("GET", f"/v2/orders/{o['id']}")] = o
    got = adapter(v).order(o["id"])
    assert payloads.INVALID not in got, got[payloads.INVALID]
    assert got == o
    payloads.order(got)
    if float(o["filled_qty"]) > 0:
        assert payloads.fill_price(got) > 0


def test_t6_5_the_documented_fill_activities_are_booked_as_fills():
    rows = load("activities_fill.json")
    v = Venue()
    v.answers[("GET", "/v2/account/activities")] = rows
    got = adapter(v).activities(datetime(2026, 9, 15, tzinfo=UTC))
    assert not [r for r in got if payloads.INVALID in r]
    fills = [payloads.fill(r) for r in got]
    assert [f["side"] for f in fills] == ["buy", "buy"]
    # Alpaca's own bookkeeping of the executions agrees with their sum
    assert sum(float(f["qty"]) for f in fills) == float(rows[-1]["cum_qty"]) == 10
    assert all(float(r["cum_qty"]) + float(r["leaves_qty"]) == 10 for r in rows)
    assert [r["type"] for r in rows] == ["partial_fill", "fill"]


def test_t6_5_the_documented_dividend_rows_are_read_with_their_sign():
    div, nra = load("activities_div.json")
    assert payloads.dividend_amount(div) == 5.1 and payloads.dividend_amount(nra) == -1.53
    assert float(div["qty"]) * float(div["per_share_amount"]) == pytest.approx(payloads.dividend_amount(div))


def test_t6_5_the_documented_account_is_open_and_its_shorting_flag_is_read():
    acct = load("account.json")
    assert ld.account_restriction(acct) is None
    assert ld.account_restriction({**acct, "status": "ACCOUNT_UPDATED"}) == "status ACCOUNT_UPDATED"
    assert ld.account_restriction({**acct, "trading_blocked": True}) == "trading_blocked"
    v = Venue()
    v.answers[("GET", "/v2/account")] = acct
    assert adapter(v).account()["shorting_enabled"] is False  # a JSON boolean, as documented


def test_t6_5_the_documented_positions_are_keyed_by_symbol_with_decimal_strings():
    v = Venue()
    v.answers[("GET", "/v2/positions")] = load("positions.json")
    pos = adapter(v).positions()
    assert set(pos) == {"A"}
    p = pos["A"]
    assert float(p["qty"]) == 5 and float(p["qty_available"]) == 4 and float(p["avg_entry_price"]) == 100.0
    assert p["side"] == "long"


# ---------------------------------------------------------------- one session


def test_t6_5_one_documented_session_books_two_executions_once_and_ends_filled():
    """The session file's steps, through the adapter and the order manager: the buy is accepted, its first
    execution (4) is booked at the next read, the second (6) at the one after, and a read that lists both again
    books nothing more. The order ends `filled` at 10 shares."""
    session = json.loads((DOCS / "session_partial_then_fill.json").read_text())
    steps = session["steps"]
    fills = load("activities_fill.json")
    clock = SimClock(datetime.fromisoformat(steps[0]["at"].replace("Z", "+00:00")))
    v = Venue()
    om = OrderManager(adapter(v), Journal(now=clock), clock)
    booked: list = []
    for n, step in enumerate(steps):
        clock.set(datetime.fromisoformat(step["at"].replace("Z", "+00:00")))
        order = load(step["order"])
        v.answers[("GET", f"/v2/orders/{order['id']}")] = order
        v.answers[("GET", "/v2/orders:by_client_order_id")] = order
        v.answers[("GET", "/v2/orders")] = [order] if order["status"] in ("new", "accepted", "partially_filled") \
            else []
        v.answers[("GET", "/v2/account/activities")] = [fills[i] for i in step["activities"]]
        if "submit" in step:
            v.answers[("POST", "/v2/orders")] = lambda body, s=step: {**load(s["submit"]),
                                                                       "client_order_id": body["client_order_id"]}
            req = OrderRequest("A", "buy", 10, "market", "day", COID)
            r = om.submit(req, strategy="trend_momentum", purpose="buy", session="2026-09-15")
            assert r.state is not St.REJECTED and r.order_id == order["id"], r
        booked += om.sync()
        assert not om.invalid and not om.foreign, (n, om.invalid, om.foreign)
    assert [(f.qty, f.px) for f in booked] == [(4.0, 100.02), (6.0, 100.035)]
    r = om.orders[COID]
    assert r.state is St.FILLED and r.booked == 10
    assert [b for m, p, _, b in v.requests if m == "POST"] == [OrderRequest("A", "buy", 10, "market", "day",
                                                                            COID).body()]


def test_t6_5_every_documented_status_has_a_state_in_the_order_manager():
    """Alpaca's documented statuses against the order manager's table (`orders.VENUE`; a status outside it reads as
    ACCEPTED, i.e. still working). `replaced` is followed by `_poll` itself (`replaced_by`). `pending_review` (in
    today's reference, not in the table) reads as working: written down here so the next new status is seen."""
    from kaibot.engine.orders import VENUE

    assert STATUSES - set(VENUE) == {"replaced", "pending_review"}
    assert set(VENUE) <= STATUSES
