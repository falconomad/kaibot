"""Engine audit A6, D1: the Mac sleeps inside an order call, after the first attempt got no answer, and another engine
takes the lease before the client repeats it. `FaultyBroker` stands in for the whole HTTP client, so the client's
repeat is played by `Repeats` below, which asks the write's authority exactly as broker/alpaca.py `_Http.call` does."""

from __future__ import annotations

from datetime import timedelta

from scenarios import quiet_in
from world import MARCH_GAP, World, et

from kaibot.broker import authority
from kaibot.broker.protocol import BrokerError
from kaibot.engine.fence import FencedBroker

D1, D2 = MARCH_GAP.evenings[1:3]


class Repeats:
    """The first buy of D1: its first attempt is lost, the lease changes hands, the client repeats it."""

    wraps_broker = "inner"

    def __init__(self, inner, w) -> None:
        self.inner, self.w = inner, w
        self.hit: list[str] = []
        self.reached: list[tuple[str, str]] = []  # (client order id, the lease's holder then) of every submit

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self.inner, name)

    def submit(self, order):
        if not self.hit and order.side == "buy" and self.w.clock() >= et(D1, "15:50"):
            self.hit.append(order.client_order_id)
            authority.before_write()  # the first attempt leaves; its answer never comes
            store, now = self.w.replica, self.w.clock()
            store.lease_epoch += 1
            store.lease = {**store.lease, "holder": "H-other", "host": "other", "machine": "other",
                           "epoch": store.lease_epoch, "expires_at": now + timedelta(seconds=90)}
            try:
                authority.before_write()
            except BrokerError:
                raise BrokerError(0, "giving up on POST: not repeated") from None
        self.reached.append((order.client_order_id, (self.w.replica.lease or {}).get("holder")))
        return self.inner.submit(order)


def play():
    w = World(quiet_in(MARCH_GAP, {D1: ("B", "C"), D2: ("C",)}, lease=True, heal=D2))
    client = Repeats(w.broker.inner, w)
    w.broker = FencedBroker(client)
    return w.run(), client


def test_a_repeat_on_another_engines_lease_never_reaches_the_venue():
    res, client = play()
    assert client.hit and not [x for x in client.reached if x[1] == "H-other"]
    assert res.stats["lease_lost"] == 1  # the engine stops; it comes back once the other lease has run out
    assert not res.violations, res.violations


def test_without_the_question_the_repeat_goes_out_and_the_test_sees_it(monkeypatch):
    monkeypatch.setattr(authority, "before_write", lambda: None)
    _, client = play()
    assert (client.hit[0], "H-other") in client.reached


def test_the_unanswered_buy_is_looked_up_not_doubled():
    _, client = play()
    ids = [c for c, _ in client.reached]
    assert len(ids) == len(set(ids)) and client.hit[0] not in ids
