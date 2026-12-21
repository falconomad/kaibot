"""M38 B3 (#1907, decision 31 section 4 guardrail 1): a Custom run whose limits are relaxed past the hard book
ceilings trades only on a broker proven to be paper. Proven means: the simulator (`SimBroker`, research and side
runs), or an adapter whose trading base URL is exactly `config.PAPER_TRADING_URL` (the paper adapter's fixed URL).
Anything else, including an adapter that does not say, is not paper: the relaxed session is refused. No other URL
is named here."""

from __future__ import annotations

from kaibot.engine.config import PAPER_TRADING_URL
from kaibot.risk.gate import BookLimits, relaxed_fields


def broker_is_paper(broker: object) -> bool:
    from kaibot.broker.sim import SimBroker

    if isinstance(broker, SimBroker):
        return True
    return getattr(broker, "base", None) == PAPER_TRADING_URL


def relaxed_refusal(lim: BookLimits, broker: object) -> str | None:
    """Why a session with these book limits may not start on this broker (None: it may). Limits within the hard
    ceilings are fine anywhere (every profile's book); relaxed ones only on paper."""
    relaxed = relaxed_fields(lim)
    if relaxed and not broker_is_paper(broker):
        return f"relaxed limits ({', '.join(relaxed)}) need the paper broker: the session is refused"
    return None
