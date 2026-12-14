"""Fourth audit E-1 and E-7 (#1196): the send loop beats (heartbeat and lease renewal) from inside the pass, the
watchdog judges the beat's age only (a send whose beat is fresh is left alone, a stale one is acted on as before),
and the order path keeps one HTTPS connection per host. The DST proof is the finding "slow venue starves the
heartbeat" (tests/dst/scenarios.py FINDINGS) with its planted bug `silent_send`."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_watchdog import beat, setup

from kaibot.broker import keepalive
from kaibot.broker.protocol import OrderRequest
from kaibot.engine import live_daily as ld
from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.orders import OrderManager
from kaibot.engine.targets import Target, reconcile_targets
from kaibot.engine.watchdog import Watchdog

NY = ZoneInfo("America/New_York")


class J:
    def __init__(self):
        self.rows = []

    def append(self, kind, body):
        self.rows.append((len(self.rows), None, kind, dict(body)))
        return len(self.rows)

    def entries(self, kinds=None):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


class Slow:
    def __init__(self, clock, per_s):
        self.clock, self.per_s = clock, per_s

    def submit(self, o: OrderRequest):
        self.clock[0] += timedelta(seconds=self.per_s)
        return {"id": f"v-{o.client_order_id}", "client_order_id": o.client_order_id, "status": "accepted",
                "qty": str(o.qty), "filled_qty": "0", "symbol": o.symbol, "side": o.side}


def at(hh, mm, ss=0):
    return datetime(2026, 12, 16, hh, mm, ss, tzinfo=NY).astimezone(UTC)


class Daily:
    """Just what `LiveDaily._send_beat` reads."""

    def __init__(self, clock):
        self.now = lambda: clock[0]
        self.progress = None
        self._beat_at = None
        self.beats: list[tuple[datetime, dict]] = []


def test_the_send_loop_beats_at_least_every_ten_seconds_of_a_slow_pass():
    clock = [at(15, 50, 7)]
    d = Daily(clock)
    d.progress = lambda st: d.beats.append((clock[0], st))
    progress = ld.LiveDaily._send_beat(d, "trend_momentum", datetime(2026, 12, 16).date(), 54)
    om = OrderManager(Slow(clock, 4.9), J(), lambda: clock[0])
    res = reconcile_targets(om, ExecutionPolicy("near_close"), [Target("trend_momentum", f"S{i:02d}", 5)
                                                                 for i in range(54)], {},
                            now=clock[0], session="2026-12-16", run=1, clock=lambda: clock[0], until=at(15, 57),
                            progress=progress)
    assert len(res.sent) == 54
    times = [at(15, 50, 7)] + [t for t, _ in d.beats] + [clock[0]]
    assert d.beats[0][0] == at(15, 50, 7), "no beat as the pass began"
    assert max((b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)) <= 15.0
    assert len(d.beats) < 54 / 2, "a beat after every order: throttled to one per SEND_BEAT_S"
    assert all(st["state"] == "sending" and st["sending"]["planned"] == 54 for _, st in d.beats)
    assert d.beats[-1][1]["sending"]["done"] > 40


def test_a_beat_that_fails_never_stops_the_send():
    clock = [at(15, 50, 7)]
    om = OrderManager(Slow(clock, 1.0), J(), lambda: clock[0])

    def broken():
        raise RuntimeError("Supabase down")

    res = reconcile_targets(om, ExecutionPolicy("near_close"), [Target("r", f"S{i}", 5) for i in range(3)], {},
                            now=clock[0], session="2026-12-16", run=1, clock=lambda: clock[0], progress=broken)
    assert len(res.sent) == 3


def test_without_a_progress_hook_nothing_beats():
    clock = [at(15, 50, 7)]
    d = Daily(clock)
    ld.LiveDaily._send_beat(d, "r", datetime(2026, 12, 16).date(), 1)()  # (research: progress None)


# ---------------------------------------------------------------- the watchdog judges the age only
def test_a_fresh_beat_of_a_send_pass_is_left_alone(tmp_path):
    eng, broker, clock, store, _ = setup(tmp_path, minutes=55)
    store.upsert("heartbeat", {"process": "engine", "ts": (clock() - timedelta(seconds=12)).isoformat(),
                               "detail": {"state": "sending"}}, "process")
    before = {k: dict(v) for k, v in broker.orders.items()}
    out = Watchdog(broker, store, now=clock).step()
    assert out["state"] == "ok" and broker.orders == before


def test_a_stale_send_pass_is_acted_on_as_before(tmp_path):
    eng, broker, clock, store, _ = setup(tmp_path, minutes=55)
    store.upsert("heartbeat", {"process": "engine", "ts": (clock() - timedelta(minutes=3)).isoformat(),
                               "detail": {"state": "sending"}}, "process")
    out = Watchdog(broker, store, now=clock).step()
    assert out["state"] == "engine_stale" and out["canceled"] == ["A"]
    beat(store, clock())  # (the shared helper still works)


# ---------------------------------------------------------------- E-7: one connection per host
class FakeResp:
    def __init__(self, status, body, close=False):
        self.status, self._body, self.will_close, self.reason = status, body, close, "R"

    def read(self):
        return self._body

    def getheaders(self):
        return [("Content-Type", "application/json")]


class FakeConn:
    made = 0

    def __init__(self, host, port, timeout):
        FakeConn.made += 1
        self.host, self.timeout, self.sock, self.sent, self.answers = host, timeout, None, [], []
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        if self.answers and isinstance(self.answers[0], Exception):
            raise self.answers.pop(0)
        self.sent.append((method, path, body, headers))

    def getresponse(self):
        return self.answers.pop(0) if self.answers else FakeResp(200, b'{"ok": true}')

    def close(self):
        self.closed = True


@pytest.fixture
def no_proxy(monkeypatch):
    for v in keepalive.PROXY_VARS:
        monkeypatch.delenv(v, raising=False)
    keepalive._local.__dict__.clear()
    FakeConn.made = 0
    yield
    keepalive._local.__dict__.clear()


def req(path="/v2/orders", method="POST", body=b"{}"):
    return urllib.request.Request(f"https://paper-api.alpaca.markets{path}", data=body, method=method,
                                  headers={"APCA-API-KEY-ID": "k"})


def test_requests_to_one_host_reuse_one_connection(no_proxy):
    for _ in range(5):
        with keepalive.open_url(req(), timeout=6, connect=FakeConn) as r:
            assert r.read() == b'{"ok": true}' and r.status == 200
    assert FakeConn.made == 1 and keepalive.reused() == 4


def test_an_idle_connection_is_not_reused(no_proxy, monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(keepalive.time, "monotonic", lambda: t[0])
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    t[0] += keepalive.IDLE_S + 1
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    assert FakeConn.made == 2


def test_an_http_error_is_urllibs_and_keeps_the_connection(no_proxy):
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    conn = keepalive._pool()[("paper-api.alpaca.markets", 443)][0]
    conn.answers.append(FakeResp(422, b'{"message": "refused"}'))
    with pytest.raises(urllib.error.HTTPError) as e:
        keepalive.open_url(req(), timeout=6, connect=FakeConn)
    assert e.value.code == 422 and e.value.read() == b'{"message": "refused"}'
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    assert FakeConn.made == 1


def test_a_broken_connection_is_dropped_and_raised_as_urlerror(no_proxy):
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    conn = keepalive._pool()[("paper-api.alpaca.markets", 443)][0]
    conn.answers.append(ConnectionResetError("reset"))
    with pytest.raises(urllib.error.URLError):
        keepalive.open_url(req(), timeout=6, connect=FakeConn)
    assert conn.closed and FakeConn.made == 1
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    assert FakeConn.made == 2


def test_a_timeout_is_a_timeouterror(no_proxy):
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    keepalive._pool()[("paper-api.alpaca.markets", 443)][0].answers.append(TimeoutError("slow"))
    with pytest.raises(TimeoutError):
        keepalive.open_url(req(), timeout=6, connect=FakeConn)


def test_a_proxy_or_plain_http_goes_through_urlopen(no_proxy, monkeypatch):
    seen = []
    monkeypatch.setattr(keepalive.urllib.request, "urlopen", lambda r, timeout=None: seen.append(r.full_url) or
                        io.BytesIO(b""))
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:3128")
    keepalive.open_url(req(), timeout=6, connect=FakeConn)
    monkeypatch.delenv("HTTPS_PROXY")
    keepalive.open_url(urllib.request.Request("http://localhost:1/x"), timeout=6, connect=FakeConn)
    assert len(seen) == 2 and FakeConn.made == 0


def test_the_adapters_use_it():
    from kaibot.broker.alpaca import AlpacaPaper

    assert AlpacaPaper("k", "s").http._open is keepalive.open_url
