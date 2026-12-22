"""M38 B3 (#1907, decision 31 section 4 guardrail 1): a Custom run whose limits are relaxed past the hard book
ceilings trades only on a broker proven to be paper. Proven means: the simulator (`SimBroker`, research and side
runs), or an adapter whose trading base URL is exactly `config.PAPER_TRADING_URL` (the paper adapter's fixed URL).
Anything else, including an adapter that does not say, is not paper: the relaxed session is refused. No other URL
is named here.

Behind a wrapper (the lease's fence, the fault layer) the broker inside is judged, never what the wrapper says of
itself (QA-Ops on #1935). A wrapper names the attribute that holds it in the class attribute `wraps_broker`; it is
read from the class, so an adapter's own attribute or a forwarding `__getattr__` can never open one."""

from __future__ import annotations

from kaibot.engine.config import PAPER_TRADING_URL
from kaibot.risk.gate import BookLimits, relaxed_fields

MAX_WRAPPERS = 8  # the live process has one (the fence), a fault test two; a loop ends here and is not paper


def broker_is_paper(broker: object) -> bool:
    from kaibot.broker.sim import SimBroker

    for _ in range(MAX_WRAPPERS):
        held = getattr(type(broker), "wraps_broker", None)
        if not isinstance(held, str):
            break
        broker = getattr(broker, held, None)
    else:
        return False
    if isinstance(broker, SimBroker):
        return True
    return getattr(broker, "base", None) == PAPER_TRADING_URL


def nets_refusal(nets_off: frozenset[str], broker: object) -> str | None:
    """M38 B4 (#1908, decision 31 guardrail 1): a run with a safety net switched off starts only on paper."""
    if nets_off and not broker_is_paper(broker):
        return f"safety nets off ({', '.join(sorted(nets_off))}) need the paper broker: the session is refused"
    return None


def relaxed_refusal(lim: BookLimits, broker: object) -> str | None:
    """Why a session with these book limits may not start on this broker (None: it may). Limits within the hard
    ceilings are fine anywhere (every profile's book); relaxed ones only on paper."""
    relaxed = relaxed_fields(lim)
    if relaxed and not broker_is_paper(broker):
        return f"relaxed limits ({', '.join(relaxed)}) need the paper broker: the session is refused"
    return None
