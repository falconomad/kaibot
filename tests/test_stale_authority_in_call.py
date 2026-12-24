"""Engine audit A6 (D1, D2, D5): the machine sleeps INSIDE a call. The authority to write (the lease's fence, the send
window) is asked again before every write that follows, and elapsed time counts on the wall clock too.

Real `_Http`, `AlpacaPaper`, `FencedBroker`, `EngineLease` and `OrderManager`; the venue, the lease table and the
clocks are fakes. The monotonic clock stops while the machine sleeps (macOS, Linux CLOCK_MONOTONIC); the wall clock
and the database go on."""

from __future__ import annotations

import io
import itertools
import json
import urllib.error
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakeStore

from kaibot.broker import alpaca
from kaibot.broker.protocol import BrokerError, NotSent, OrderRequest
from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.engine import fence as fence_mod
from kaibot.engine.fence import Fenced, FencedBroker, unproved
from kaibot.engine.journal import Journal
from kaibot.engine.lease import EngineLease, LeaseLost, machine_key
from kaibot.engine.orders import OrderManager
from kaibot.engine.targets import Target, reconcile_targets

T0 = datetime(2026, 12, 23, 20, 50, 10, tzinfo=UTC)  # 15:50:10 ET
WINDOW_END = datetime(2026, 12, 23, 20, 57, tzinfo=UTC)
NAP = 7200.0


class World:
    def __init__(self):
        self.m, self.w = 1000.0, 0.0
        self.store = FakeStore()
        self.store.lease_now = self.now
        self.naps: list = []  # one callable per sleep(), run at its end

    def monotonic(self):
        return self.m

    def wall(self):
        return T0.timestamp() + self.w

    def now(self):
        return T0 + timedelta(seconds=self.w)

    def run(self, d):  # awake: both clocks
        self.m += d
        self.w += d

    def sleep(self, d):
        self.run(d)
        if self.naps:
            self.naps.pop(0)()

    def nap(self, secs=NAP):  # the machine sleeps: the monotonic clock stops
        self.w += secs

    def lease(self, host):
        return EngineLease(self.store, "h-" + host, host, mono=self.monotonic, wall=self.wall,
                           machine=machine_key(host, host))


class Resp:
    status = 200

    def __init__(self, o):
        self.o = o

    def read(self):
        return json.dumps(self.o).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def http_error(code, body=b"busy"):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(body))


def reset():
    return urllib.error.URLError("reset")


def paper(w, answers, spec=None):
    """(AlpacaPaper over the scripted answers, the log of (method, path, seconds of wall time))."""
    b = alpaca.AlpacaPaper("k", "s")
    log = []

    def opener(req, timeout=None):
        log.append((req.get_method(), req.full_url.split("/v2")[1].split("?")[0], round(w.w, 3)))
        a = answers.pop(0)
        a = a() if callable(a) else a
        if isinstance(a, Exception):
            raise a
        return Resp(a)

    b.http = alpaca._Http("k", "s", budget=Budget("t", spec or BudgetSpec(), w), opener=opener, sleep=w.sleep,
                          wall=w.wall, timeout_s=6.0, deadline_s=20.0)
    return b, log


def writes(log):
    return [x for x in log if x[0] != "GET"]


BUY = OrderRequest("B", "buy", 10, "market", "day", "kb1-tm-B-20261223-target-1")
SELL = OrderRequest("B", "sell", 10, "market", "day", "kb1-tm-B-20261223-exit-1")
OK = {"id": "o1", "status": "accepted"}


@pytest.fixture
def w():
    return World()


def manager(w, broker, tmp_path):
    return OrderManager(broker, Journal(tmp_path / "j.sqlite"), now=w.now)


# ---------------------------------------------------------------- D1: a repeated write
@pytest.mark.parametrize("first", [reset, lambda: http_error(503)])
@pytest.mark.parametrize("order", [BUY, SELL])
def test_a_repeat_after_a_sleep_is_not_sent_and_stays_unknown(w, tmp_path, first, order):
    a, other = w.lease("mac"), w.lease("vm")
    a.acquire()
    b, log = paper(w, [first(), OK])
    w.naps = [lambda: (w.nap(), other.acquire())]  # the lid closes during the back-off; the VM takes the lease
    om = manager(w, FencedBroker(b, a), tmp_path)
    r = om.submit(order, strategy="tm", purpose="target", session="2026-12-23")
    assert len(writes(log)) == 1
    assert str(r.state) == "unknown" and not unproved(r.reason)  # looked up, never assumed unsent


@pytest.mark.parametrize("order", [BUY, SELL])
def test_a_repeat_asks_the_fence_even_when_no_time_passed_on_either_clock(w, order):
    """The lease is gone by the repeat (taken by hand, another process of the install): no clock shows it."""
    a = w.lease("mac")
    a.acquire()
    b, log = paper(w, [reset(), OK])
    w.naps = [lambda: w.store.lease.update(epoch=w.store.lease["epoch"] + 1)]
    with pytest.raises(BrokerError) as e:
        FencedBroker(b, a).submit(order)
    assert e.value.status == 0 and not isinstance(e.value, (NotSent, Fenced)) and len(writes(log)) == 1
    assert a.lost  # the main loop stops on it


def test_every_repeat_of_a_write_renews_the_lease_and_a_read_never_does(w):
    a = w.lease("mac")
    a.acquire()
    n = []
    real = w.store.lease_renew
    w.store.lease_renew = lambda *x, **k: (n.append(w.w), real(*x, **k))[1]
    b, log = paper(w, [reset(), http_error(503), http_error(429), OK, reset(), reset(), {"id": "a"}])
    f = FencedBroker(b, a)
    assert f.submit(BUY)["id"] == "o1"
    assert len(writes(log)) == 4 and len(n) == 4  # once before the call, once before each of the three repeats
    assert f.account() == {"id": "a"} and len(n) == 4


def test_the_wall_clock_ends_a_write_without_any_fence_and_a_read_goes_on(w):
    b, log = paper(w, [reset(), OK])  # the watchdog's own client has no fence
    w.naps = [w.nap]
    with pytest.raises(alpaca.AlpacaError) as e:
        b.submit(BUY)
    assert e.value.status == 0 and not isinstance(e.value, NotSent) and len(log) == 1
    b, log = paper(w, [reset(), {"id": "a"}])
    w.naps = [w.nap]
    assert b.account() == {"id": "a"} and len(log) == 2


def test_a_wall_clock_stepping_back_does_not_extend_the_limit(w):
    b, log = paper(w, [lambda: (w.run(5), TimeoutError())[1]] * 5)
    w.naps = [lambda: w.nap(-3600)]
    m0 = w.m
    with pytest.raises(alpaca.AlpacaError):
        b.submit(BUY)
    assert w.m - m0 <= 20.0 and len(log) == 3


def test_a_refused_repeat_after_only_429_keeps_the_venues_word(w, tmp_path):
    a, other = w.lease("mac"), w.lease("vm")
    a.acquire()
    b, log = paper(w, [http_error(429), OK])
    w.naps = [lambda: (w.nap(), other.acquire())]
    r = manager(w, FencedBroker(b, a), tmp_path).submit(BUY, strategy="tm", purpose="target", session="2026-12-23")
    assert len(writes(log)) == 1 and r.reason.startswith("429: not taken")


# ---------------------------------------------------------------- D1: the first write, on an old check
def test_the_first_write_asks_again_when_its_check_is_old(w):
    """The local request budget holds the call back; the machine sleeps meanwhile."""
    a, other = w.lease("mac"), w.lease("vm")
    a.acquire()
    b, log = paper(w, [OK])
    b.http.budget.backoff(3)
    w.naps = [lambda: (w.nap(), other.acquire())]
    with pytest.raises(BrokerError) as e:
        FencedBroker(b, a).submit(BUY)
    assert log == [] and isinstance(e.value, (NotSent, Fenced))


def test_a_first_write_after_a_long_budget_wait_is_fenced_again(w):
    a = w.lease("mac")
    a.acquire()
    b, log = paper(w, [OK])
    b.http.budget.backoff(fence_mod.FENCE_FRESH_S + 1)
    w.naps = [lambda: w.store.lease.update(epoch=w.store.lease["epoch"] + 1)]
    with pytest.raises(Fenced):  # nothing was sent: a refusal, as before the call
        FencedBroker(b, a).submit(BUY)
    assert log == []


def test_a_quick_first_write_costs_one_renewal_only(w):
    a = w.lease("mac")
    a.acquire()
    n = []
    real = w.store.lease_renew
    w.store.lease_renew = lambda *x, **k: (n.append(1), real(*x, **k))[1]
    b, log = paper(w, [OK])
    FencedBroker(b, a).submit(BUY)
    assert len(log) == 1 and len(n) == 1


@pytest.mark.parametrize("order", [BUY, SELL])
def test_an_order_whose_fence_check_slept_does_not_leave_hours_late(w, order):
    """One engine only: the lease is still ours after the sleep, but the order was decided two hours ago."""
    a = w.lease("mac")
    a.acquire()
    real = w.store.lease_renew

    def slow(*x, **k):
        w.nap()
        w.store.lease_renew = real
        return real(*x, **k)

    w.store.lease_renew = slow
    b, log = paper(w, [OK])
    with pytest.raises(NotSent):  # definite: a new attempt at the next pass
        FencedBroker(b, a).submit(order)
    assert log == []


# ---------------------------------------------------------------- reductions while Supabase cannot be read
def test_a_sale_is_repeated_when_the_fence_read_fails_slowly(w):
    """Supabase hangs (two tries of 10 s): the time it took is not taken from the sale's own 20 s."""
    a = w.lease("mac")
    a.acquire()

    def hangs(*x, **k):
        w.run(21)
        raise OSError("supabase down")

    b, log = paper(w, [lambda: (setattr(w.store, "lease_renew", hangs), reset())[1], OK])
    assert FencedBroker(b, a).submit(SELL)["id"] == "o1" and len(writes(log)) == 2


def test_a_sale_goes_out_and_is_repeated_when_the_fence_read_fails_a_buy_is_not(w):
    a = w.lease("mac")
    a.acquire()
    b, log = paper(w, [lambda: (setattr(w.store, "lease_fail", True), reset())[1], OK])
    f = FencedBroker(b, a)
    assert f.submit(SELL)["id"] == "o1" and len(writes(log)) == 2
    w.store.lease_fail = False
    b, log = paper(w, [lambda: (setattr(w.store, "lease_fail", True), reset())[1], OK])
    with pytest.raises(BrokerError) as e:
        FencedBroker(b, a).submit(BUY)
    assert e.value.status == 0 and len(writes(log)) == 1


def test_a_sale_that_timed_out_is_still_repeated_when_the_fence_read_hangs(w):
    """As above with a first try that took its whole 6 s: what is left is enough for the repeat."""
    a = w.lease("mac")
    a.acquire()

    def hangs(*x, **k):
        w.run(FENCE_HANG_S)
        raise OSError("supabase down")

    b, log = paper(w, [lambda: (w.run(6), setattr(w.store, "lease_renew", hangs), TimeoutError())[2], OK])
    assert FencedBroker(b, a).submit(SELL)["id"] == "o1" and len(writes(log)) == 2


FENCE_HANG_S = 21  # engine/store.py `_lease_rpc`: two tries of 10 s, a second apart


def test_one_call_stays_well_inside_the_heartbeat_window_however_slow_both_sides_are(w):
    """The beat before the call may be SEND_BEAT_S old. Every mix of venue failures (at once, slow, a time-out) and
    fence reads (quick, slow, hanging): the call ends with a margin before the watchdog acts."""
    from kaibot.engine.live_daily import SEND_BEAT_S
    from kaibot.engine.watchdog import STALE_S

    worst = 0.0
    for venue in itertools.product((0, 3, 6), repeat=2):
        for asks in itertools.product((0, 6, 11.5, FENCE_HANG_S), repeat=4):
            v = World()
            a = v.lease("mac")
            a.acquire()
            took, left = iter(asks), iter((*venue, 6, 6, 6))

            def slow(*x, _v=v, _t=took, **k):
                _v.run(next(_t, FENCE_HANG_S))
                raise OSError("supabase down")

            v.store.lease_renew = slow
            b, _ = paper(v, [lambda _v=v, _l=left: (_v.run(next(_l)), TimeoutError())[1]] * 5)
            m0 = v.m
            with pytest.raises(alpaca.AlpacaError):
                FencedBroker(b, a).submit(SELL)
            worst = max(worst, v.m - m0)
    assert SEND_BEAT_S + worst <= STALE_S - 15


def test_a_resized_stop_reads_its_side_once_per_call(w):
    """Supabase down: the side read is up to 20 s more, never once per repeat."""
    a = w.lease("mac")
    a.acquire()
    w.store.lease_fail = True
    b, log = paper(w, [{"id": "s1", "side": "sell"}, reset(), http_error(503), OK])
    assert FencedBroker(b, a).replace("s1", qty=5) == OK
    assert [x[0] for x in log] == ["GET", "PATCH", "PATCH", "PATCH"]


# ---------------------------------------------------------------- D2: the lease's own answer
def test_a_renewal_answer_read_after_a_sleep_is_not_fresh(w):
    a, other = w.lease("mac"), w.lease("vm")
    a.acquire()
    real = w.store.lease_renew

    def slow(*x, **k):  # the database renews at once; the machine sleeps before it reads the answer
        r = real(*x, **k)
        w.nap()
        other.acquire()
        w.store.lease_renew = real
        return r

    w.store.lease_renew = slow
    assert a.renew(force=True) is False and not a.ok and a.age_s() >= NAP
    with pytest.raises(LeaseLost):
        a.renew(force=True)


@pytest.mark.parametrize("order", [BUY, SELL])
def test_an_order_after_such_an_answer_is_refused(w, order):
    a, other = w.lease("mac"), w.lease("vm")
    a.acquire()
    real = w.store.lease_renew

    def slow(*x, **k):
        r = real(*x, **k)
        w.nap()
        other.acquire()
        w.store.lease_renew = real
        return r

    w.store.lease_renew = slow
    b, log = paper(w, [OK])
    with pytest.raises(Fenced):
        FencedBroker(b, a).submit(order)
    assert log == [] and a.lost


def test_an_acquire_answer_read_after_a_sleep_is_not_fresh(w):
    a = w.lease("mac")
    real = w.store.lease_acquire

    def slow(*x, **k):
        r = real(*x, **k)
        w.nap()
        return r

    w.store.lease_acquire = slow
    a.acquire()
    assert a.held and not a.ok
    assert a.renew() and a.ok  # the next heartbeat asks again at once


# ---------------------------------------------------------------- D5: closing a position
def test_each_write_of_a_close_is_checked(w):
    a, other = w.lease("mac"), w.lease("vm")
    a.acquire()
    b, log = paper(w, [[{"id": "s1", "symbol": "B", "status": "new"}], None, [], OK])
    w.naps = [lambda: (w.nap(), other.acquire())]  # while it waits for the cancel
    with pytest.raises(BrokerError):
        FencedBroker(b, a).close_position("B")
    assert [x[0] for x in writes(log)] == ["DELETE"] and "/orders/" in writes(log)[0][1]


def test_a_close_that_slept_is_not_sent_late_and_an_undisturbed_one_is_as_before(w):
    a = w.lease("mac")
    a.acquire()
    mine = [{"id": "s1", "symbol": "B", "status": "new"}]
    b, log = paper(w, [mine, None, [], OK])
    w.naps = [w.nap]
    with pytest.raises(NotSent):
        FencedBroker(b, a).close_position("B")
    assert len(writes(log)) == 1
    b, log = paper(w, [mine, None, [], OK])
    assert FencedBroker(b, a).close_position("B") == OK and len(writes(log)) == 2


# ---------------------------------------------------------------- the send window
class Policy:
    def request(self, symbol, side, qty, now, coid, bid=None, ask=None):
        return OrderRequest(symbol, side, qty, "market", "day", coid)


def one_pass(w, om, session="2026-12-23"):
    return reconcile_targets(om, Policy(), [Target("tm", "B", 10, "target")], {}, now=w.now(), session=session,
                             run=1, clock=w.now, until=WINDOW_END)


def test_the_send_window_holds_where_the_write_happens(w, tmp_path):
    """The order is due at 15:56:55; the budget's slot comes at 15:57:05: nothing leaves, a new attempt is open."""
    w.run((WINDOW_END - T0).total_seconds() - 5)
    a = w.lease("mac")
    a.acquire()
    b, log = paper(w, [OK])
    b.http.budget.backoff(10)
    om = manager(w, FencedBroker(b, a), tmp_path)
    r, = one_pass(w, om).sent
    assert log == [] and str(r.state) == "rejected" and unproved(r.reason)


def test_a_repeat_after_the_window_is_not_sent_and_stays_unknown(w, tmp_path):
    w.run((WINDOW_END - T0).total_seconds() - 5)
    a = w.lease("mac")
    a.acquire()
    b, log = paper(w, [lambda: (w.run(6), TimeoutError())[1], OK])
    om = manager(w, FencedBroker(b, a), tmp_path)
    r, = one_pass(w, om).sent
    assert len(writes(log)) == 1 and str(r.state) == "unknown"


def test_the_window_of_one_pass_does_not_bind_a_later_call(w, tmp_path):
    a = w.lease("mac")
    a.acquire()
    b, log = paper(w, [OK, OK])
    f = FencedBroker(b, a)
    r, = one_pass(w, manager(w, f, tmp_path)).sent
    assert str(r.state) != "rejected"
    w.run(3600)
    f.submit(SELL)
    assert len(writes(log)) == 2
