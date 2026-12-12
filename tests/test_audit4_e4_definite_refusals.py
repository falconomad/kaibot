"""Audit 4, E-4 (P2): a submit the venue answered 400, 401 or 404 was booked as "no answer" (`unknown`), then called
lost ("its submit had no answer"), and `lost_today` held the buy for the whole session.

A definite answer is never "no answer". Now (engine/orders.py `refusal`):
- transient refusals (401, a 403 page from the venue's front end, 429): rejected as NOT TAKEN
  (`fence.unproved`), so the send stays open and the next pass sends a new attempt inside the window;
- the order's own fault (400, 404, 405, 422; a coded 403 as before): a final rejection, never "lost", and an alarm
  (`refusals`, said by the engine as `multi_day_error` step `order_refused`);
- no answer, 5xx and "client_order_id must be unique" without the order read back stay `unknown`, as before.
The idempotent client-order-id rules are unchanged: a resend of a dead process's intent (#775) that gets a transient
refusal stays `unknown` (the refusal says nothing of the dead process's own call)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine.fence import unproved
from kaibot.engine.orders import LOST_UNANSWERED, OrderManager, St, client_order_id, refusal

HTML401 = "<html>401 Authorization Required</html>"
CODED401 = '{"code":40110000,"message":"request is not authorized"}'
HTML403 = "<html><head><title>403 Forbidden</title></head></html>"
CODED403 = '{"code":40310000,"message":"insufficient buying power"}'
T0 = datetime(2026, 12, 16, 20, 50, 10, tzinfo=UTC)


class J:
    def __init__(self):
        self.rows = []

    def append(self, kind, body):
        self.rows.append((len(self.rows), None, kind, dict(body)))

    def entries(self, kinds=None):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


class Venue:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def submit(self, o):
        self.calls.append(("submit", o.client_order_id))
        a = self.answers.pop(0) if self.answers else None
        if isinstance(a, BrokerError):
            raise a
        return {"id": f"o{len(self.calls)}", "client_order_id": o.client_order_id, "status": "new",
                "qty": str(o.qty), "filled_qty": "0", "symbol": o.symbol, "side": o.side, "type": o.type}

    def order_by_client_id(self, c):
        self.calls.append(("by_cid", c))
        return None

    def open_orders(self):
        return []

    def activities(self, after=None, types=("FILL",)):
        return []

    def positions(self):
        return {}

    def order(self, i):
        return None


def _submit(om, attempt=1, side="buy"):
    coid = client_order_id(1, "trend_momentum", "AAPL", "2026-12-16", side, attempt)
    return om.submit(OrderRequest("AAPL", side, 10, "market", "day", coid), strategy="trend_momentum", purpose=side,
                     session="2026-12-16")


def _om(*answers):
    t = [T0]
    v = Venue(answers)
    return OrderManager(v, J(), lambda: t[0], run_id=None), v, t


@pytest.mark.parametrize(("status", "body", "kind"), [
    (401, HTML401, "not_taken"), (401, CODED401, "not_taken"), (403, HTML403, "not_taken"),
    (429, '{"code":42910000}', "not_taken"),
    (403, CODED403, "refused"), (403, "fenced: lease not proved", "refused"), (403, "", "not_taken"),
    (403, "insufficient buying power", "refused"),
    (400, '{"code":40010000,"message":"invalid qty"}', "final"), (404, '{"message":"asset not found"}', "final"),
    (405, "method not allowed", "final"), (422, '{"code":42210000,"message":"asset AAPL is not active"}', "final"),
    (422, '{"code":40010001,"message":"client_order_id must be unique"}', "unknown"),
    (0, "giving up on POST", "unknown"), (500, "oops", "unknown"), (503, "down", "unknown"),
])
def test_refusal_classes(status, body, kind):
    assert refusal(BrokerError(status, body)) == kind


@pytest.mark.parametrize("status,body", [(401, HTML401), (401, CODED401), (403, HTML403)])
def test_an_auth_refusal_is_not_taken_and_never_lost(status, body):
    om, v, t = _om(BrokerError(status, body))
    r = _submit(om)
    assert r.state is St.REJECTED and unproved(r.reason), r.reason
    assert not om.blocked("AAPL"), "nothing is working at the venue: the symbol is free"
    for dt in (130, 170, 200):  # the lookups that used to call it lost
        t[0] = T0 + timedelta(seconds=dt)
        om.recover()
    assert r.state is St.REJECTED and not str(r.reason).startswith("lost")
    assert om.lost_today("AAPL", "trend_momentum", "buy", t[0]) is None
    assert not [c for c in v.calls if c[0] == "by_cid"], "a definite answer is never looked for"
    nxt = om.next_coid(1, "trend_momentum", "AAPL", "2026-12-16", "buy")
    assert nxt.endswith("-2"), "the next pass sends a new attempt"
    r2 = om.submit(OrderRequest("AAPL", "buy", 10, "market", "day", nxt), strategy="trend_momentum", purpose="buy",
                   session="2026-12-16")
    assert r2.state is not St.REJECTED and len([c for c in v.calls if c[0] == "submit"]) == 2


@pytest.mark.parametrize("status,body", [(400, "bad"), (404, "asset not found"), (422, "asset not active")])
def test_an_order_fault_is_final_with_an_alarm_and_never_lost(status, body):
    om, _, t = _om(BrokerError(status, body))
    r = _submit(om)
    assert r.state is St.REJECTED and not unproved(r.reason) and r.reason.startswith(f"{status}:")
    assert om.refusals == {r.coid: r.reason}
    for dt in (130, 170, 200):
        t[0] = T0 + timedelta(seconds=dt)
        om.recover()
    assert r.state is St.REJECTED and r.reason != LOST_UNANSWERED
    assert om.lost_today("AAPL", "trend_momentum", "buy", t[0]) is None


def test_no_answer_is_still_no_answer():
    om, _, t = _om(BrokerError(0, "giving up on POST"))
    r = _submit(om)
    assert r.state is St.UNKNOWN and om.blocked("AAPL")


def test_a_transient_refusal_of_a_resend_after_lost_stays_in_the_lost_chain():
    """#944's rule: an attempt called lost goes again only under its own client id. A 401 on that resend took nothing,
    but says nothing of the first call either: the record stays lost (sent again under the same id), never a new id."""
    om, v, t = _om(BrokerError(0, "giving up"), BrokerError(401, HTML401))
    r = _submit(om, side="sell")
    for dt in (130, 170, 200):
        t[0] = T0 + timedelta(seconds=dt)
        om.recover()
    assert str(r.reason).startswith("lost")
    nxt = om.next_coid(1, "trend_momentum", "AAPL", "2026-12-16", "sell")
    assert nxt == r.coid
    r2 = om.submit(OrderRequest("AAPL", "sell", 10, "market", "day", nxt), strategy="trend_momentum",
                   purpose="sell", session="2026-12-16")
    assert r2 is r and r.state is St.REJECTED and r.reason.startswith("lost:") and "not taken" in r.reason
    assert om.next_coid(1, "trend_momentum", "AAPL", "2026-12-16", "sell") == r.coid


def test_a_dead_process_intent_resent_and_answered_401_stays_unknown():
    """#775: the dead process's own call may have reached the venue; a 401 now says nothing of it."""
    om, v, t = _om(BrokerError(401, HTML401))
    coid = client_order_id(1, "trend_momentum", "AAPL", "2026-12-16", "buy", 1)
    om._append("om_intent", {"coid": coid, "strategy": "trend_momentum", "symbol": "AAPL", "side": "buy", "qty": 10,
                             "type": "market", "tif": "day", "limit": None, "stop": None, "order_class": "simple",
                             "take_profit": None, "stop_loss": None, "purpose": "buy", "session": "2026-12-16",
                             "meta": {}, "created": T0.isoformat()})
    r = om.orders[coid]
    om._state(r, St.INTENT, last_miss=T0.isoformat())
    om.resend(coid)
    assert r.state is St.UNKNOWN


def test_the_audit_probe_401_400_404_no_longer_end_lost():
    """E_probe_401.py's table, after the fix: 400/401/404 never end 'lost: ... no answer'."""
    for status in (400, 401, 404, 403, 422, 429):
        om, _, t = _om(BrokerError(status, HTML401 if status == 401 else '{"code":1}'))
        r = _submit(om)
        for dt in (130, 170, 200):
            t[0] = T0 + timedelta(seconds=dt)
            om.recover()
        assert r.reason != LOST_UNANSWERED and om.lost_today("AAPL", "trend_momentum", "buy", t[0]) is None, status


# ---------------------------------------------------------------- the engine's alarm, and the send window
def test_the_engine_says_an_order_fault_once(tmp_path, monkeypatch):
    from test_live_daily_engine import SEND, DailyAccount

    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    real = a.broker.submit

    def submit(o):
        if o.side == "buy":
            raise BrokerError(422, '{"code":42210000,"message":"asset B is not active"}')
        return real(o)

    a.broker.submit = submit
    a.ticks(a.open2, SEND, SEND + 7)
    said = [e["payload"] for e in a.store.tables["event"] if e["type"] == "multi_day_error"
            and e["payload"].get("step") == "order_refused"]
    assert len(said) == 1 and said[0]["symbol"] == "B" and "422" in said[0]["error"]
    recs = [r for r in a.eng.daily.om.orders.values() if r.side == "buy"]
    assert len(recs) == 1 and recs[0].state is St.REJECTED, "final: not sent again in the window"


def test_an_auth_burst_at_1550_costs_one_pass_not_the_session(tmp_path, monkeypatch):
    """401 at the first two passes of the window (15:50, 15:51): the buy goes out at 15:52, once."""
    from test_live_daily_engine import SEND, DailyAccount

    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    real, n = a.broker.submit, {"k": 0}

    def submit(o):
        n["k"] += 1
        if n["k"] <= 2:
            raise BrokerError(401, HTML401)
        return real(o)

    a.broker.submit = submit
    a.ticks(a.open2, SEND, SEND + 7)
    (o,) = a.md_orders()
    assert o["side"] == "buy" and o["client_order_id"].endswith("-3")
    assert not [e for e in a.store.tables["event"] if e["type"] == "multi_day_error"
                and e["payload"].get("step") == "order_refused"]


def test_dst_an_auth_burst_in_the_window_costs_two_passes_not_the_session(monkeypatch):
    """The DST world, the live process's book loop: Alpaca's front end answers every submit 401 at 15:50 and 15:51
    ET on D2 (sell B, buy C due). Both go out at 15:52 under their third attempt; nothing is called lost, no alarm."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent / "dst"))
    import world
    from scenarios import quiet
    from world import D1, D2, NY, World

    from kaibot.broker.faulty import Forced
    from kaibot.engine.core import Engine
    from kaibot.risk.profiles import load_profiles

    none = {level: [] for level in load_profiles()}
    monkeypatch.setattr(world, "Engine", lambda *a, **k: Engine(*a, intraday=False, strategies=none, **k))
    day = D2.replace("-", "")
    w = World(quiet({D1: ("B",), D2: ("C",)},
                    forced=(Forced("auth_burst", f"submit|{day}T1950"), Forced("auth_burst", f"submit|{day}T1951"))))
    res = w.run()
    assert res.ok, res.report()
    assert [f for f in w.broker.log if f[1] == "auth_burst"], "the burst was injected"
    sent = [o for o in w.sim.orders.values() if f"-{day}-" in str(o.get("client_order_id"))]
    assert {(o["symbol"], o["side"]) for o in sent} == {("B", "sell"), ("C", "buy")}, sent
    assert {datetime.fromisoformat(o["submitted_at"]).astimezone(NY).strftime("%H:%M") for o in sent} == {"15:52"}
    assert all(o["client_order_id"].endswith("-3") for o in sent), [o["client_order_id"] for o in sent]
    om = w.eng.daily.om
    assert not om.lost and not om.refusals
