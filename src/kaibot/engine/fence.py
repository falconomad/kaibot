"""M13 ticket 4.3 (#477): the fencing token, checked by everything in the engine that can place an order.

`FencedBroker` wraps the engine's broker adapter (still a `BrokerAdapter`, the same calls). Every write (submit,
replace, cancel, close a position) first asks the lease (`EngineLease.fence`): the tenure must be proved fresh, or
it is renewed with its epoch (migration 0042) before the call. So a paused engine that resumes after another engine,
or another process of the same install, took the lease sends nothing: the renewal answers "not ours", the lease is
marked lost, the order is refused here (`Fenced`, nothing reaches the venue) and the main loop stops on the lost
lease. When the renewal cannot reach Supabase, an entry is refused and an order that only reduces goes out (the
fail-safe design for a Supabase outage, docs/ops/failsafe.md). Reads pass straight through.

`Fenced` is a BrokerError with status 403, so every caller already treats it as "refused, there is no order"
(engine/orders.py REFUSED): the order manager marks the order rejected, it never looks for it at the venue.

Audit 2, 5.8: a refusal because the renewal FAILED (`lease.NOT_PROVED`; not a lost lease) is not the venue's "no":
the order never left this process, like one called lost. `unproved` tells such a record apart, so the daily path
sends that buy again at its next tick of the same window (engine/live_daily.py `send`) under a new attempt. A
refusal for a lost lease ("no longer ours") stays a refusal: the engine stops on it.

Engine audit A6 (D1, D5): one call can be several writes, and the machine can sleep inside it. So the check goes with
the call down to where a request leaves (broker/authority.py, asked by broker/alpaca.py): it is made again before every
write after the first (a repeat, each cancel and the sale of a closed position), and before the first when it is older
than `FENCE_FRESH_S`. An order whose call began more than `CALL_MAX_S` ago is `NotSent`: the next pass decides anew.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

from kaibot.broker import authority
from kaibot.broker.protocol import BrokerBase, BrokerError, NotSent, OrderRequest
from kaibot.engine.lease import NOT_PROVED, TTL_S, LeaseLost

log = logging.getLogger("kaibot.engine")

FENCE_FRESH_S = 5.0  # the first write of a call rests on the check before the call while that is no older than this
# An order (a submit, the sale of a close) whose call began longer ago than this does not leave any more: a waking
# machine never sends an order of hours ago into a closed market. Above the slowest healthy call; not below the lease.
CALL_MAX_S = float(TTL_S)


def unproved(reason: str | None) -> bool:
    """Audit 2, 5.8: is an order record's reason the fence's refusal for a failed renewal? (orders.py writes it
    as "403: fenced: <why>".) Such an order never reached the venue. Soak of 30 Nov 2026 (audit 3, T-5): nor did a
    submit the venue's rate limit answered ("429: not taken (rate limit): ...", orders.NOT_TAKEN): the same
    answer, a new attempt at the next pass."""
    text = str(reason or "")
    # audit 4, E-4: or one the venue refused before making any order (a 401: orders.NOT_TAKEN_AUTH)
    # #1561 (audit 6, R6-3): or one that never left this process (no slot of the local budget: orders.NOT_SENT)
    return f"fenced: {NOT_PROVED}" in text or text.startswith("429: not taken (rate limit)") \
        or (text[:3].isdigit() and text[3:].startswith(": not taken (auth)")) \
        or text.startswith("0: not taken (not sent")


class Fenced(BrokerError):
    """The lease's fence refused the call: nothing was sent to the venue."""

    def __init__(self, why: str) -> None:
        super().__init__(403, f"fenced: {why}", f"fenced: {why}")


class FencedBroker(BrokerBase):
    """The broker adapter behind the lease's fence. `lease`: set by engine/__main__.py `fence_orders` at a normal
    start, at a degraded start (reducing only until the lease is taken) and when `confirm_lease` succeeds (None: no
    fence, as for a replay or before the start-up)."""

    wraps_broker = "inner"  # #1907: engine/profile_limits.broker_is_paper judges the broker inside

    def __init__(self, inner, lease=None) -> None:
        self.inner, self.lease = inner, lease
        self.refused = 0  # calls the fence refused (for the tests and the log)

    def __getattr__(self, name: str):
        if name.startswith("__") or name in ("inner", "lease"):
            raise AttributeError(name)
        return getattr(self.inner, name)

    def _fence(self, what: str, reducing) -> None:
        """`reducing`: a bool, or a callable asked only when the lease cannot be proved (Supabase unreachable)."""
        lease = self.lease
        if lease is None:
            return
        try:
            why = lease.fence(reducing)
        except LeaseLost:
            why = "the engine lease is no longer ours"
        if why is not None:
            self.refused += 1
            log.error("order not sent (%s): %s", what, why)
            raise Fenced(why)

    @contextmanager
    def _writing(self, what: str, reducing, order: bool = False) -> Iterator[None]:
        """The fence before the call, and again where its writes leave. `order`: the call places an order, so it is
        also bound to `CALL_MAX_S`."""
        lease = self.lease
        if lease is None:
            yield
            return
        mono, wall = getattr(lease, "mono", time.monotonic), getattr(lease, "wall", time.time)

        def since(t: tuple[float, float]) -> float:  # as EngineLease.age_s: the larger of the two clocks
            return max(mono() - t[0], wall() - t[1])

        began = mono(), wall()
        self._fence(what, reducing)
        checked: tuple[float, float] | None = (mono(), wall())  # None: used by the call's first write

        def before_write() -> None:
            nonlocal checked
            fresh, checked = checked is not None and since(checked) <= FENCE_FRESH_S, None
            if not fresh:
                self._fence(what, reducing)
            if order and since(began) > CALL_MAX_S:
                log.error("order not sent (%s): its call began %.0f s ago", what, since(began))
                raise NotSent(0, f"not sent: {what}: the call began {since(began):.0f} s ago")

        with authority.guarded(before_write):
            yield

    # ---------------------------------------------------------------- writes
    def submit(self, order: OrderRequest) -> dict:
        with self._writing(f"{order.side} {order.symbol} {order.client_order_id}", order.side == "sell", order=True):
            return self.inner.submit(order)

    def replace(self, order_id: str, *, stop_price: float | None = None, limit_price: float | None = None,
                **kw) -> dict:
        # a price change (the engine's stops and sale limits) adds nothing it holds. A quantity change reduces when the
        # order is a sale: the engine's only quantity replaces resize its protective stops (protect.py), which must
        # go on in a Supabase outage (QA-Ops on #584). The side is read from the venue, and only then; a buy, or an
        # order whose side cannot be read, is fenced like an entry.
        qty = kw.get("qty")
        side = None  # read once per call: a repeat asks the lease again, and an order's side never changes

        def reduces() -> bool:
            nonlocal side
            if qty is None:
                return True
            if side is None:
                try:
                    o = self.inner.order(order_id)
                except Exception:  # noqa: BLE001 - unknown side: not provably reducing
                    return False
                side = o.get("side") if isinstance(o, dict) else None
            return side == "sell"

        with self._writing(f"replace {order_id}", reduces):
            return self.inner.replace(order_id, stop_price=stop_price, limit_price=limit_price, **kw)

    def cancel(self, order_id: str) -> None:
        with self._writing(f"cancel {order_id}", True):
            return self.inner.cancel(order_id)

    def close_position(self, symbol: str):
        with self._writing(f"close {symbol}", True, order=True):
            return self.inner.close_position(symbol)
