"""engine.alpaca._Http: pacing goes through the shared budget; retry/backoff/AlpacaError behaviour is unchanged."""

import http.client
import io
import urllib.error
from datetime import date
from types import SimpleNamespace

import pytest

from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.engine import alpaca
from kaibot.engine.alpaca import AlpacaError, AlpacaPaper, _Http
from kaibot.engine.live_daily import LiveDaily
from kaibot.engine.session_hours import sessions_from_calendar


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(round(s, 6))
        self.t += s


class _Resp(io.BytesIO):
    status = 200
    headers: dict = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _err(code, headers=None):
    return urllib.error.HTTPError("https://x", code, "err", headers or {}, io.BytesIO(b'{"message":"no"}'))


UNLIMITED = BudgetSpec()


def _http(script, spec=UNLIMITED):
    clock = FakeClock()
    budget = Budget("alpaca", spec, clock)
    calls = []

    def opener(req, timeout):
        calls.append((req.get_method(), req.full_url, timeout))
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        return _Resp(step)

    h = _Http("k", "s", budget=budget, opener=opener, sleep=clock.sleep)
    return h, clock, calls, budget


def test_success_returns_json_and_sends_auth_headers():
    h, clock, calls, _ = _http([b'{"ok": 1}'])
    assert h.call("GET", "https://paper-api.alpaca.markets/v2/account", {"a": 1}) == {"ok": 1}
    assert calls == [("GET", "https://paper-api.alpaca.markets/v2/account?a=1", 30)]
    assert h.h["APCA-API-KEY-ID"] == "k" and clock.sleeps == []


def test_empty_body_is_none():
    h, *_ = _http([b""])
    assert h.call("DELETE", "https://paper-api.alpaca.markets/v2/orders/1") is None


def test_429_backs_off_then_succeeds_and_holds_the_whole_source():
    h, clock, calls, budget = _http([_err(429), _err(429), b"[]"])
    assert h.call("GET", "https://data.alpaca.markets/v2/x") == []
    assert len(calls) == 3
    assert clock.sleeps == [1.0, 2.0]  # same 2**attempt backoff as before, now via the shared budget
    budget.backoff(5)
    t0 = clock.t
    budget.acquire()
    assert clock.t == t0 + 5  # any other caller of the source waits too


def test_5xx_and_network_errors_retry_with_backoff():
    h, clock, calls, _ = _http([_err(503), urllib.error.URLError("down"), TimeoutError(), b"{}"])
    assert h.call("GET", "https://data.alpaca.markets/v2/x") == {}
    assert clock.sleeps == [1.0, 2.0, 4.0]


def test_4xx_raises_alpaca_error_without_retry():
    h, clock, calls, _ = _http([_err(422)])
    with pytest.raises(AlpacaError) as e:
        h.call("POST", "https://paper-api.alpaca.markets/v2/orders", body={"x": 1})
    assert e.value.status == 422 and "no" in e.value.body and len(calls) == 1


def test_gives_up_after_five_attempts():
    h, clock, calls, _ = _http([_err(500)] * 5)
    with pytest.raises(AlpacaError) as e:
        h.call("GET", "https://data.alpaca.markets/v2/x")
    assert e.value.status == 0 and len(calls) == 5
    assert clock.sleeps == [1.0, 2.0, 4.0, 8.0, 16.0]


def test_budget_paces_calls():
    h, clock, calls, _ = _http([b"{}"] * 4, BudgetSpec(((2, 60.0),)))
    for _ in range(4):
        h.call("GET", "https://data.alpaca.markets/v2/x")
    assert clock.sleeps == [60.0]  # 2 immediately, then the window: 2 more at t+60


def test_clients_share_one_budget_per_source(monkeypatch):
    from kaibot.common import ratelimit

    reg = ratelimit.Registry(loader=lambda: {"alpaca": BudgetSpec(((150, 60.0),)),
                                             "alpaca_trading": BudgetSpec(((150, 60.0),))})
    monkeypatch.setattr(ratelimit, "REGISTRY", reg)
    d1, d2 = alpaca.AlpacaData("k", "s"), alpaca.AlpacaData("k", "s")
    p = alpaca.AlpacaPaper("k", "s")
    assert d1.http.budget is d2.http.budget is reg.get("alpaca")
    assert p.http.budget is reg.get("alpaca_trading") and p.http.budget is not d1.http.budget


# --- S74c (#147): one total deadline per trading call, so a stuck venue cannot outlast the heartbeat window ---

from kaibot.broker import alpaca as broker_alpaca  # noqa: E402
from kaibot.broker.alpaca import ORDER_DEADLINE_S, ORDER_TIMEOUT_S  # noqa: E402
from kaibot.broker.protocol import OrderRequest  # noqa: E402
from kaibot.engine.watchdog import STALE_S  # noqa: E402


def _blackhole(clock, calls):
    """A venue that accepts the connection and never answers: each attempt uses its whole timeout."""
    def opener(req, timeout):
        calls.append((req.get_method(), req.full_url, timeout))
        clock.t += timeout
        raise TimeoutError("timed out")
    return opener


def _capped(opener_for, spec=UNLIMITED):
    clock = FakeClock()
    calls: list = []
    h = _Http("k", "s", budget=Budget("alpaca_trading", spec, clock), opener=opener_for(clock, calls),
              sleep=clock.sleep, timeout_s=ORDER_TIMEOUT_S, deadline_s=ORDER_DEADLINE_S)
    return h, clock, calls


def test_the_order_deadline_is_well_inside_the_heartbeat_window():
    assert ORDER_DEADLINE_S <= 20.0 and ORDER_DEADLINE_S * 4 <= STALE_S
    assert ORDER_TIMEOUT_S < ORDER_DEADLINE_S


def test_a_blackholed_trading_call_gives_up_at_the_deadline():
    h, clock, calls = _capped(_blackhole)
    t0 = clock.t
    with pytest.raises(AlpacaError) as e:
        h.call("POST", "https://paper-api.alpaca.markets/v2/orders", body={"x": 1})
    assert e.value.status == 0 and "deadline" in e.value.body
    assert clock.t - t0 <= ORDER_DEADLINE_S  # was 5 x 30 s + 31 s of backoff, about 180 s
    assert len(calls) >= 2  # it still retries inside the deadline
    assert all(t <= ORDER_TIMEOUT_S for *_, t in calls)


def test_no_attempt_or_backoff_runs_past_the_deadline():
    h, clock, calls = _capped(_blackhole)
    t0 = clock.t
    with pytest.raises(AlpacaError):
        h.call("GET", "https://paper-api.alpaca.markets/v2/positions")
    # each attempt's timeout is cut to what is left, and no sleep is started that would end past the deadline
    assert clock.t - t0 == sum(t for *_, t in calls) + sum(clock.sleeps) <= ORDER_DEADLINE_S
    assert calls[-1][2] < ORDER_TIMEOUT_S  # the last attempt only got the time that was left


def test_5xx_on_the_order_path_stops_at_the_deadline():
    def opener_for(clock, calls):
        def opener(req, timeout):
            calls.append(timeout)
            clock.t += 3.0  # a slow 503
            raise _err(503)
        return opener
    h, clock, calls = _capped(opener_for)
    t0 = clock.t
    with pytest.raises(AlpacaError) as e:
        h.call("DELETE", "https://paper-api.alpaca.markets/v2/orders/1")
    assert e.value.status == 0 and clock.t - t0 <= ORDER_DEADLINE_S


def test_429_on_the_order_path_stops_at_the_deadline():
    def opener_for(clock, calls):
        def opener(req, timeout):
            calls.append(timeout)
            raise _err(429)
        return opener
    h, clock, calls = _capped(opener_for)
    t0 = clock.t
    with pytest.raises(AlpacaError):
        h.call("GET", "https://paper-api.alpaca.markets/v2/orders")
    assert clock.t - t0 <= ORDER_DEADLINE_S


def test_a_slow_budget_wait_counts_against_the_deadline():
    # the source is held (another caller's 429) for longer than the deadline: no attempt is sent after it
    h, clock, calls = _capped(_blackhole)
    h.budget.backoff(ORDER_DEADLINE_S + 5)
    t0 = clock.t
    with pytest.raises(AlpacaError):
        h.call("GET", "https://paper-api.alpaca.markets/v2/positions")
    assert calls == [] and clock.t - t0 <= ORDER_DEADLINE_S  # it gives up instead of sleeping past the deadline


def test_the_happy_path_on_the_order_path_is_one_request():
    def opener_for(clock, calls):
        def opener(req, timeout):
            calls.append((req.get_method(), req.full_url, timeout))
            return _Resp(b'{"id": "o1"}')
        return opener
    h, clock, calls = _capped(opener_for)
    assert h.call("POST", "https://paper-api.alpaca.markets/v2/orders", body={"x": 1}) == {"id": "o1"}
    assert calls == [("POST", "https://paper-api.alpaca.markets/v2/orders", ORDER_TIMEOUT_S)] and clock.sleeps == []


def test_data_calls_keep_their_long_retries():
    clock = FakeClock()
    calls: list = []
    h = _Http("k", "s", budget=Budget("alpaca", UNLIMITED, clock), opener=_blackhole(clock, calls), sleep=clock.sleep)
    with pytest.raises(AlpacaError):
        h.call("GET", "https://data.alpaca.markets/v2/stocks/bars")
    assert [t for *_, t in calls] == [30] * 5 and clock.sleeps == [1.0, 2.0, 4.0, 8.0, 16.0]


def test_the_trading_client_is_capped_and_the_data_client_is_not():
    p, d = alpaca.AlpacaPaper("k", "s"), alpaca.AlpacaData("k", "s")
    assert p.http.deadline_s == ORDER_DEADLINE_S and p.http.timeout_s == ORDER_TIMEOUT_S
    assert d.http.deadline_s is None and d.http.timeout_s == 30


def _paper_blackholed():
    p = broker_alpaca.AlpacaPaper("k", "s")
    clock = FakeClock()
    calls: list = []
    p.http.budget = Budget("alpaca_trading", UNLIMITED, clock)
    p.http._open, p.http._sleep = _blackhole(clock, calls), clock.sleep
    return p, clock, calls


ORDER_PATH = {
    "submit": lambda p: p.submit(OrderRequest(symbol="A", qty=1, side="buy", type="market",
                                              client_order_id="kb-x")),
    "cancel": lambda p: p.cancel("o1"),
    "replace": lambda p: p.replace("o1", stop_price=9.5),
    "close_position": lambda p: p.close_position("A"),
    "positions": lambda p: p.positions(),
    "open_orders": lambda p: p.open_orders(),
}


@pytest.mark.parametrize("name", sorted(ORDER_PATH))
def test_every_order_path_call_ends_within_the_deadline(name):
    p, clock, calls = _paper_blackholed()
    t0 = clock.t
    with pytest.raises(AlpacaError):
        ORDER_PATH[name](p)
    assert calls and clock.t - t0 <= ORDER_DEADLINE_S


def test_a_deadline_abort_on_the_budget_wait_does_not_hold_back_other_callers():
    # S74d (#154): the call that gives up because its slot comes too late must not keep that slot booked
    h, clock, calls = _capped(_blackhole, spec=BudgetSpec(((1, 60.0),)))
    assert h.budget.reserve() == clock.t  # another caller took this minute's slot
    t0 = clock.t
    with pytest.raises(AlpacaError):
        h.call("GET", "https://paper-api.alpaca.markets/v2/positions")
    assert calls == [] and clock.t == t0  # it gave up without waiting
    assert h.budget.reserve() == t0 + 60.0  # the next caller gets the very next slot, not one a minute later


# --- soak of 30 Nov 2026 (audit 3, T-5): a call the rate limit answered at every attempt was never processed ---


def _always_429(clock, calls):
    def opener(req, timeout):
        calls.append(timeout)
        raise _err(429)
    return opener


def test_an_order_every_attempt_of_which_was_answered_429_gives_up_with_429():
    """The engine's order manager rejects such a submit as not taken and sends a new attempt at its next pass; a
    status 0 (no answer) would make it `unknown` until a lookup calls it lost."""
    h, clock, calls = _capped(_always_429)
    with pytest.raises(AlpacaError) as e:
        h.call("POST", "https://paper-api.alpaca.markets/v2/orders", body={"x": 1})
    assert e.value.status == 429 and "deadline" in e.value.body and len(calls) >= 2


def test_five_attempts_answered_429_give_up_with_429():
    h, clock, calls, _ = _http([_err(429)] * 5)
    with pytest.raises(AlpacaError) as e:
        h.call("GET", "https://data.alpaca.markets/v2/x")
    assert e.value.status == 429 and len(calls) == 5


@pytest.mark.parametrize("other", [TimeoutError("timed out"), _err(503)])
def test_a_429_after_or_before_an_unanswered_attempt_gives_up_with_0(other):
    """One attempt that may have reached the venue (no answer, a 5xx): the call stays ambiguous (status 0)."""
    for script in ([other, _err(429), _err(429), _err(429), _err(429)],
                   [_err(429), _err(429), _err(429), _err(429), other]):
        h, clock, calls, _ = _http(list(script))
        with pytest.raises(AlpacaError) as e:
            h.call("POST", "https://paper-api.alpaca.markets/v2/orders", body={"x": 1})
        assert e.value.status == 0


# ---------------------------------------------------------------- R5-ENGINE-1 / -2: a blank, wrong or cut answer
def _paper(script):
    clock = FakeClock()
    p, calls = AlpacaPaper("k", "s"), []

    def opener(req, timeout):
        calls.append((req.get_method(), req.full_url, req.data))
        step = script.pop(0) if script else b""
        if isinstance(step, Exception):
            raise step
        return _Resp(step) if isinstance(step, bytes) else step

    p.http = _Http("k", "s", budget=Budget("alpaca_trading", UNLIMITED, clock), opener=opener, sleep=clock.sleep,
                   timeout_s=6.0, deadline_s=20.0, wall=clock.monotonic)
    return p, calls


READS = {
    "account": (lambda p: p.account(), b'{"status": "ACTIVE"}', {"status": "ACTIVE"}),
    "clock": (lambda p: p.clock(), b'{"is_open": false}', {"is_open": False}),
    "calendar": (lambda p: p.calendar("2026-08-04"), b'[{"date": "2026-08-04"}]', {"date": "2026-08-04"}),
    "positions": (lambda p: p.positions(), b'[{"symbol": "GE"}]', {"GE": {"symbol": "GE"}}),
    "open_orders": (lambda p: p.open_orders(), b"[]", []),
    "activities": (lambda p: p.activities(), b"[]", []),
    "asset": (lambda p: p.asset("GE"), b'{"symbol": "GE"}', {"symbol": "GE"}),
    "order": (lambda p: p.order("1"), b'{"id": "1"}', {"id": "1"}),
    "order_by_client_id": (lambda p: p.order_by_client_id("c"), b'{"id": "1"}', {"id": "1"}),
}


@pytest.mark.parametrize("name", READS)
@pytest.mark.parametrize("blank", [b"", b"null"])
def test_a_blank_answer_of_any_read_is_no_answer(name, blank):
    read, good, want = READS[name]
    p, calls = _paper([blank, good])
    assert read(p) == want and len(calls) == 2  # asked again
    p, calls = _paper([blank] * 9)
    with pytest.raises(AlpacaError) as e:
        read(p)
    assert e.value.status == 0 and len(calls) <= 5


@pytest.mark.parametrize("name", READS)
@pytest.mark.parametrize("odd", [b'{"message": "internal"}', b"{}", b'"x"'])
def test_an_answer_of_another_shape_is_no_answer(name, odd):
    p, _ = _paper([odd])
    with pytest.raises(AlpacaError) as e:
        READS[name][0](p)
    assert e.value.status == 0


def test_an_empty_list_is_an_answer():
    p, calls = _paper([b"[]"] * 4)
    assert (p.calendar("2026-08-02"), p.positions(), p.open_orders(), p.activities()) == (None, {}, [], [])
    assert len(calls) == 4


class _Cut(_Resp):
    def read(self, *a):
        raise http.client.IncompleteRead(b'{"id"', 20)


ORDER = OrderRequest(symbol="GE", qty=1, side="buy", type="market", client_order_id="kb1-s-GE-20260804-buy-1")


TWICE = b'{"message": "client_order_id must be unique"}'


def _refused(body):
    return urllib.error.HTTPError("https://x", 422, "e", {}, body)


def test_an_order_whose_answer_was_cut_is_never_a_second_order():
    """The repeat carries the same client order id; the venue refuses it and the first order is adopted."""
    first = b'{"id": "1", "client_order_id": "kb1-s-GE-20260804-buy-1", "qty": "1", "filled_qty": "0"}'
    twice = _refused(io.BytesIO(TWICE))
    p, calls = _paper([_Cut(), twice, first])
    assert p.submit(ORDER)["id"] == "1"
    assert [c[0] for c in calls] == ["POST", "POST", "GET"] and calls[0][2] == calls[1][2]


def test_a_refusal_whose_body_was_cut_is_asked_again_not_taken_as_a_refusal():
    first = b'{"id": "1", "client_order_id": "kb1-s-GE-20260804-buy-1", "qty": "1", "filled_qty": "0"}'
    p, calls = _paper([TimeoutError(), _refused(_Cut()), _refused(io.BytesIO(TWICE)), first])
    assert p.submit(ORDER)["id"] == "1" and len(calls) == 4


@pytest.mark.parametrize("act", [lambda p: p.submit(ORDER), lambda p: p.replace("1", stop_price=9.0),
                                 lambda p: p.close_position("GE")])
@pytest.mark.parametrize("body", [b"", b"null", b'{"message": "internal"}'])
def test_a_write_with_no_usable_answer_is_sent_once_and_its_outcome_is_unknown(act, body):
    p, calls = _paper([body])
    p.open_orders = lambda: []
    with pytest.raises(AlpacaError) as e:
        act(p)
    assert e.value.status == 0 and len(calls) == 1


def test_a_position_close_with_a_cut_answer_is_sent_once():
    p, calls = _paper([b"[]", _Cut()])
    with pytest.raises(AlpacaError) as e:
        p.close_position("GE")
    assert e.value.status == 0 and [c[0] for c in calls] == ["GET", "DELETE"]


def test_a_blank_calendar_answer_never_closes_a_session():
    """The decision of Monday 3 Aug was moved from Tuesday's session to Wednesday's by one blank answer."""
    p, calls = _paper([b"", b'[{"date": "2026-08-04", "close": "16:00"}]'])
    assert sessions_from_calendar(p.calendar)[0](date(2026, 8, 3)) == date(2026, 8, 4) and len(calls) == 2
    told = []
    p, _ = _paper([b"null"] * 9)  # blank for the whole call: the local calendar answers, and it is said
    assert sessions_from_calendar(p.calendar, lambda d, e: told.append(d))[0](date(2026, 8, 3)) == date(2026, 8, 4)
    assert told == [date(2026, 8, 4)]


@pytest.mark.parametrize("answer", [b"", b"null", b'{"message": "internal"}', b"{}"])
def test_an_account_that_was_not_read_is_no_restricted_account(answer):
    """Seed 607: one such answer at 15:52 paged the owner "restricted" and held every buy of the session."""
    said, day = [], date(2026, 12, 30)
    p, _ = _paper([answer] * 9)
    me = SimpleNamespace(broker=p, shorting=False, restricted=None, gate=SimpleNamespace(restricted=None),
                         event=lambda t, b: said.append((t, b)), now=lambda: None, _shorting_day=None,
                         _shorting_tries=(None, 0, None))
    me._account_state = lambda acct: LiveDaily._account_state(me, acct)
    assert LiveDaily._read_shorting(me, day) is False
    assert me._shorting_day is None and me._shorting_tries[:2] == (day, 1)  # read again at a later pass
    assert me.shorting is True and me.restricted is None and [t for t, _ in said] == ["multi_day_shorting_on"]
    p.http._open = _paper([b'{"status": "ACTIVE", "shorting_enabled": false}'])[0].http._open
    assert LiveDaily._read_shorting(me, day) is True and me.shorting is False and me.restricted is None
