"""#1592 E36-10, relay half (audit 6). Written before the fix.

1. A failed broadcast was dropped: `Coalescer.take` had cleared `dirty`, so nothing was sent again until some price
   changed. Now the prices are marked to resend and the next second sends them.
2. Every snapshot carried each stock's last trade under one `as_of` of now, so a stock that last traded minutes ago
   looked as fresh as the rest. Each broadcast now also carries `times: {SYM: ISO trade time}` (Alpaca's trade `t`),
   which the dashboard reads (PR #1803)."""

from __future__ import annotations

from test_price_stream import FakeHttp, ps, relay

T1, T2 = "2026-12-17T15:01:02.123456789Z", "2026-12-17T15:09:30.5Z"


def test_e36_10_a_failed_broadcast_is_sent_again_the_next_second():
    http = FakeHttp()
    http.fail_broadcast = True
    r, clock, _ = relay(http)
    r.tick()
    r.ws.queue.append([{"T": "t", "S": "XOM", "p": 158.6, "t": T1}])
    r.tick()
    assert http.broadcasts == []
    http.fail_broadcast = False
    clock.t += 1.5
    r.tick()  # no new trade: the dropped prices go out again
    assert [b["prices"] for b in http.broadcasts] == [{"XOM": 158.6}]


def test_e36_10_each_broadcast_carries_each_stocks_own_trade_time():
    held = [{"symbol": s, "market_value": "1000", "asset_class": "us_equity"} for s in ("AAA", "BBB")]
    http = FakeHttp(positions=held)
    r, clock, _ = relay(http)
    r.tick()
    r.ws.queue.append([{"T": "t", "S": "AAA", "p": 10.0, "t": T1}, {"T": "t", "S": "BBB", "p": 20.0, "t": T2}])
    r.tick()
    p = http.broadcasts[-1]
    assert p["prices"] == {"AAA": 10.0, "BBB": 20.0}
    assert p["times"] == {"AAA": T1, "BBB": T2}


def test_e36_10_the_coalescer_keeps_times_with_prices_and_forgets_them_together():
    c = ps.Coalescer(gap=1.0)
    c.trade("AAA", 10.0, at=T1)
    c.trade("BBB", 20.0)  # no time: no entry in `times`
    c.trade("CCC", 30.0, at=12345)  # not a time string: ignored
    assert c.take(0.0) == {"AAA": 10.0, "BBB": 20.0, "CCC": 30.0}
    assert c.times_of(["AAA", "BBB", "CCC"]) == {"AAA": T1}
    c.trade("AAA", 10.0, at=T2)  # same price, a later trade: the time moves and it is sent again
    assert c.take(1.0) == {"AAA": 10.0, "BBB": 20.0, "CCC": 30.0} and c.times_of(["AAA"]) == {"AAA": T2}
    c.keep(["BBB"])
    assert c.times_of(["AAA"]) == {}
    c.trade("BBB", 21.0, at=T1)
    c.reset()
    assert c.times_of(["BBB"]) == {}


def test_e36_10_resend_marks_the_prices_dirty():
    c = ps.Coalescer(gap=1.0)
    c.trade("AAA", 10.0)
    assert c.take(0.0) == {"AAA": 10.0}
    assert c.take(1.0) is None
    c.resend()
    assert c.take(1.0) == {"AAA": 10.0}
