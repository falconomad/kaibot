"""May this write still leave? Asked where a request leaves the process, before every write (engine audit A6, D1/D5).

The lease's fence and the send window are checked by the engine before it calls the broker. One call can be several
writes (a repeat after a lost answer, the cancels and the sale of a closed position) and the machine can sleep inside
it, so those checks can be hours old when a write goes out. The caller leaves its questions here for the length of its
call (`guarded`: engine/fence.FencedBroker; `sending_until`: engine/targets.py), and an adapter asks them with
`before_write` right before each write it makes (broker/alpaca.py `_Http.call`). Reads are never asked. Context
variables, so that nothing in the `Broker` protocol changes; a simulator, whose calls take no time, need not ask."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

from kaibot.broker.protocol import NotSent

_ask: ContextVar[Callable[[], None] | None] = ContextVar("kaibot_write_guard", default=None)
_until: ContextVar[tuple[Callable[[], datetime], datetime] | None] = ContextVar("kaibot_send_until", default=None)


@contextmanager
def guarded(ask: Callable[[], None]) -> Iterator[None]:
    """`ask()` raises a `BrokerError` when a write of this call may not leave any more."""
    token = _ask.set(ask)
    try:
        yield
    finally:
        _ask.reset(token)


@contextmanager
def sending_until(clock: Callable[[], datetime], until: datetime | None) -> Iterator[None]:
    """No write of this call leaves at or after `until` on `clock` (None: no window)."""
    token = _until.set(None if until is None else (clock, until))
    try:
        yield
    finally:
        _until.reset(token)


def before_write() -> None:
    """Raises a `BrokerError` when the next write may not leave; it was then not sent."""
    ask, window = _ask.get(), _until.get()
    if ask is not None:
        ask()
    if window is not None:  # last: the question above can take time
        clock, until = window
        now = clock()
        if now >= until:
            raise NotSent(0, f"not sent: the send window ended at {until.isoformat()} (now {now.isoformat()})")
