"""#1196 (E-1, E-7) against the lease's fence: the beat inside a send pass renews the lease, and that renewal is no
way around the fence. Written for the DST failures of #1351 (planted lease bugs no longer found): they came from
the send's beat reaching the lease before the fence did, not from a weaker guarantee. These tests hold the
guarantee itself, on the real lease, fence, beat (engine/__main__.make_beat), order manager and target loop:

- the lease lost in the middle of a send: the next order is NOT sent (whether the send's beat or the fence finds
  the loss first), the loop is told to stop, and no beat writes the heartbeat row of the engine that now holds it;
- a renewal that FAILS inside the send (Supabase unreachable) is not swallowed: the lease is not ok, the next entry
  is refused at the fence, a sale still goes out (docs/ops/failsafe.md);
- E-7: through the kept-alive connection a failed lease call is still an exception (a failed renewal, never a lost
  lease), and an answer that is not 2xx is never read as an empty "yes"/"no".
"""

from __future__ import annotations

import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fakes import FakeStore
from test_engine_lease import Time as _Time

from kaibot.broker import keepalive
from kaibot.broker.protocol import OrderRequest
from kaibot.engine import __main__ as main
from kaibot.engine import live_daily as ld
from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.fence import Fenced, FencedBroker
from kaibot.engine.lease import NOT_PROVED, EngineLease, machine_key
from kaibot.engine.orders import OrderManager, St
from kaibot.engine.store import Store, StoreError
from kaibot.engine.targets import Target, reconcile_targets

SESSION = "2026-12-16"
WINDOW = datetime(2026, 12, 16, 20, 50, 7, tzinfo=UTC)  # 15:50:07 ET, the send window's first pass


class Time(_Time):
    """test_engine_lease's one clock (database, monotonic, wall), at the send window of 16 Dec."""

    def db(self):
        return WINDOW + timedelta(seconds=self.s)


class J:
    def __init__(self):
        self.rows = []

    def append(self, kind, body):
        self.rows.append((len(self.rows), None, kind, dict(body)))
        return len(self.rows)

    def entries(self, kinds=None):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


class Venue:
    """Answers every submit after `per_s` seconds of the one clock (the lease's and the send's); `after(n)` runs
    once the n-th order is in (another engine takes the lease, Supabase goes away, ...)."""

    def __init__(self, t: Time, per_s: float, after=None):
        self.t, self.per_s, self.after, self.calls = t, per_s, after or (lambda n: None), []

    def submit(self, o: OrderRequest):
        self.t.s += self.per_s
        self.calls.append((o.side, o.symbol))
        self.after(len(self.calls))
        return {"id": f"v-{o.client_order_id}", "client_order_id": o.client_order_id, "status": "accepted",
                "qty": str(o.qty), "filled_qty": "0", "symbol": o.symbol, "side": o.side}


class Daily:
    """Just what `LiveDaily._send_beat` reads."""

    def __init__(self, now):
        self.now, self.progress, self._beat_at = now, None, None


def engine(t: Time, per_s: float, after=None):
    """One engine process: its lease (taken), the fenced broker, the beat (heartbeat + renewal) wired into the
    send loop as `for_engine` wires it."""
    store = FakeStore()
    store.lease_now = t.db
    lease = EngineLease(store, "H", "mac", mono=t.mono, wall=t.wall, machine=machine_key("mac", "UUID-A"))
    lease.acquire()
    venue = Venue(t, per_s, after)
    broker = FencedBroker(venue, lease)
    eng = SimpleNamespace(store=store, process="engine", code="test", trading_detail=lambda: {})
    stop: dict = {"now": False}
    beat = main.make_beat(eng, lease, "mac", stop)
    now = t.db
    d = Daily(now)
    d.progress = lambda st: beat(st)
    om = OrderManager(broker, J(), now)
    return SimpleNamespace(store=store, lease=lease, venue=venue, broker=broker, stop=stop, d=d, om=om, now=now,
                           beat=beat)


def send(e, targets):
    progress = ld.LiveDaily._send_beat(e.d, "trend_momentum", datetime(2026, 12, 16).date(), len(targets))
    held = {("trend_momentum", "C"): 10.0, ("trend_momentum", "F"): 10.0}
    return reconcile_targets(e.om, ExecutionPolicy("near_close"), targets, held,
                             now=e.now(), session=SESSION, run=1, clock=e.now, progress=progress)


def other_engine_takes_the_lease(t, store):
    """Another process of this install starts: a new tenure at once (test_lease_fencing's model check)."""
    EngineLease(store, "H", "mac", mono=t.mono, wall=t.wall, machine=machine_key("mac", "UUID-A")).acquire()


# ---------------------------------------------------------------- the lease lost in the middle of a send
@pytest.mark.parametrize("per_s", [12.0, 1.0], ids=["the send's beat finds it", "the fence finds it"])
def test_the_lease_lost_mid_send_stops_the_next_order(per_s):
    """12 s an order: the beat after the first order renews (SEND_BEAT_S passed) and finds the tenure gone. 1 s an
    order: the beat is throttled and the fence's own renewal before the second order finds it. Either way the
    second and third buys never reach the venue, the loop is told to stop, and the lease is marked lost."""
    t = Time()
    holder = {}

    def after(n):
        if n == 1:
            other_engine_takes_the_lease(t, holder["store"])

    e = engine(t, per_s, after)
    holder["store"] = e.store
    res = send(e, [Target("trend_momentum", s, 10) for s in ("B", "D", "E")])
    assert e.venue.calls == [("buy", "B")], "an order went out on a lease the store no longer grants"
    assert e.lease.lost and e.broker.refused == 2
    assert [r.state for r in res.sent] == [St.ACCEPTED, St.REJECTED, St.REJECTED]
    assert all("no longer ours" in str(r.reason) for r in res.sent[1:])
    if per_s > ld.SEND_BEAT_S:
        assert e.stop.get("lease_lost") and e.stop["now"], "the beat's LeaseLost must stop the main loop"


def test_after_the_loss_no_beat_writes_the_heartbeat_row():
    """The heartbeat row belongs to the engine that holds the lease (engine/__main__.make_beat): once this engine's
    tenure is gone, neither the send's beats for the rest of the pass nor the loop's beat after the tick write it."""
    t = Time()
    holder = {}
    def after(n):
        if n == 1:
            other_engine_takes_the_lease(t, holder["store"])
            holder["store"].beats.clear()  # what is written from here on was written after the loss
            t.s += 15  # the next order's beat is due (SEND_BEAT_S)

    e = engine(t, 1.0, after)
    holder["store"] = e.store
    e.beat({"state": "alive"})
    assert e.store.beats["engine"]["lease"] == "ok"
    send(e, [Target("trend_momentum", s, 10) for s in ("B", "D", "E", "F", "G")])
    t.s += 30
    e.d.progress({"state": "sending"})  # a beat of the rest of the pass
    e.beat({"state": "trading"})  # the loop's beat after the tick
    assert e.lease.lost and e.stop.get("lease_lost")
    assert "engine" not in e.store.beats, e.store.beats


def test_the_planted_fence_is_still_backed_by_the_beat_and_the_loop():
    """Even with the fence planted away (it trusts the engine's own view), a loss the send's beat found stops the
    loop (`stop`) and marks the lease lost, which the order path (`order_path`, trading halted) and the next loop
    pass act on. This is why the DST's two-host 'without the fence' scenario plants the renewal of the tick's beats
    away too."""
    t = Time()
    holder = {}
    e = engine(t, 12.0, lambda n: n == 1 and other_engine_takes_the_lease(t, holder["store"]))
    holder["store"] = e.store
    e.lease.fence = lambda reducing: None  # planted: no renewal per order
    send(e, [Target("trend_momentum", s, 10) for s in ("B", "D")])
    assert e.lease.lost and e.stop.get("lease_lost") and e.stop["now"]


# ---------------------------------------------------------------- a renewal that fails inside the send
def test_a_failed_renewal_in_the_send_is_not_swallowed_entries_stop_sales_go():
    """Supabase goes away after the pass's first order (the sale). The beat's renewal fails (the send goes on: a
    report), but it is not swallowed into a yes: the lease is no longer ok, and each buy is refused at the fence
    (renewed with force, failed, tried once more). Nothing is called lost: the tenure was not taken."""
    t = Time()
    holder = {}

    def after(n):
        if n == 1:
            holder["store"].lease_fail = True

    e = engine(t, 12.0, after)
    holder["store"] = e.store
    res = send(e, [Target("trend_momentum", "B", 10), Target("trend_momentum", "D", 10),
                   Target("trend_momentum", "C", 0), Target("trend_momentum", "F", 0)])
    # sales first (they fund the buys); Supabase is gone after the first: the second sale still goes out
    assert e.venue.calls == [("sell", "C"), ("sell", "F")]
    assert not e.lease.ok and not e.lease.lost and e.lease.last_error
    refused = [r for r in res.sent if r.state is St.REJECTED]
    assert [r.symbol for r in refused] == ["B", "D"] and all(NOT_PROVED in str(r.reason) for r in refused)
    assert not e.stop.get("lease_lost")


def test_the_send_beat_renews_at_most_as_often_as_the_lease_allows():
    """The beat right after an order whose fence just renewed does not call Supabase again (RENEW_MIN_GAP_S): one
    lease call per order plus the pass's first beat, never more."""
    t = Time()
    e = engine(t, 1.0)
    calls = e.store.lease_calls
    send(e, [Target("trend_momentum", s, 10) for s in ("B", "D", "E", "F")])
    assert e.store.lease_calls - calls <= 4 + 1


# ---------------------------------------------------------------- E-7: a failed call looks the same to the fence
class FakeResp:
    def __init__(self, status, body):
        self.status, self._body, self.will_close, self.reason = status, body, False, "R"

    def read(self):
        return self._body

    def getheaders(self):
        return [("Content-Type", "application/json")]


class FakeConn:
    answers: list = []

    def __init__(self, host, port, timeout):
        self.timeout, self.sock = timeout, None

    def request(self, method, path, body=None, headers=None):
        if FakeConn.answers and isinstance(FakeConn.answers[0], BaseException):
            raise FakeConn.answers.pop(0)

    def getresponse(self):
        return FakeConn.answers.pop(0) if FakeConn.answers else FakeResp(200, b"true")

    def close(self):
        pass


@pytest.fixture
def kept(monkeypatch):
    for v in keepalive.PROXY_VARS:
        monkeypatch.delenv(v, raising=False)
    keepalive._local.__dict__.clear()
    FakeConn.answers = []
    real = keepalive.open_url
    monkeypatch.setattr(keepalive, "open_url", lambda req, timeout=None: real(req, timeout, connect=FakeConn))
    monkeypatch.setattr("kaibot.engine.store.time.sleep", lambda s: None)
    yield
    keepalive._local.__dict__.clear()


def lease_over_http():
    t = Time()
    store = Store("https://example.supabase.co", "k")
    lease = EngineLease(store, "H", "mac", mono=t.mono, wall=t.wall, machine="m")
    lease.held, lease.epoch = True, 1
    lease._mark_ok()
    return t, lease


@pytest.mark.parametrize("fail", [
    ConnectionResetError("reset by peer"),  # a kept connection the far end dropped
    TimeoutError("timed out"),
    FakeResp(503, b'{"message": "unavailable"}'),
    FakeResp(302, b""),  # a redirect (a captive portal, a moved host): urlopen would not have said "no" either
    FakeResp(301, b"<html>moved</html>"),
], ids=["reset", "timeout", "503", "302 empty", "301 html"])
def test_a_failed_lease_call_over_the_kept_connection_is_a_failed_renewal_never_a_lost_lease(kept, fail):
    t, lease = lease_over_http()
    FakeConn.answers = [fail] * 4  # both tries of the lease call (attempts=2), and the fence's one more renewal
    fb = FencedBroker(SimpleNamespace(submit=lambda o: pytest.fail("sent")), lease)
    t.s += 1
    with pytest.raises(Fenced, match="lease not proved"):
        fb.submit(OrderRequest("B", "buy", 1, "market", "day", "kb1-x-B-20261216-target-1"))
    assert not lease.lost and not lease.ok and lease.last_error


def test_a_lease_call_answered_false_is_still_the_lost_lease(kept):
    t, lease = lease_over_http()
    FakeConn.answers = [FakeResp(200, b"false")]
    fb = FencedBroker(SimpleNamespace(submit=lambda o: pytest.fail("sent")), lease)
    with pytest.raises(Fenced, match="no longer ours"):
        fb.submit(OrderRequest("B", "sell", 1, "market", "day", "kb1-x-B-20261216-exit-1"))
    assert lease.lost


def test_a_redirect_is_an_http_error_as_urlopen_would_end_it(kept):
    """urlopen follows a redirect (a POST becomes a GET elsewhere, or a 307/308 HTTPError); the kept connection
    does not follow it, so it must not hand back the 3xx's empty body as an answer (an empty answer is `None` to
    the store: to the lease that reads as "not ours")."""
    FakeConn.answers = [FakeResp(302, b"")]
    with pytest.raises(urllib.error.HTTPError) as e:
        keepalive.open_url(urllib.request.Request("https://example.supabase.co/rest/v1/rpc/x", data=b"{}"), 5)
    assert e.value.code == 302
    with pytest.raises(StoreError):
        FakeConn.answers = [FakeResp(302, b""), FakeResp(302, b"")]
        Store("https://example.supabase.co", "k")._lease_rpc("engine_lease_renew", {})


def test_the_send_beat_still_beats_with_a_fresh_heartbeat_row():
    """(E-1 itself, unchanged) the pass's first beat writes the heartbeat row with state `sending`."""
    t = Time()
    e = engine(t, 12.0)
    send(e, [Target("trend_momentum", "B", 10)])
    assert e.store.beats["engine"]["state"] == "sending"
    assert e.store.beats["engine"]["lease"] == "ok"
    assert datetime.fromisoformat(e.store.beats["engine"]["ts"]) <= datetime.now(UTC) + timedelta(seconds=1)
