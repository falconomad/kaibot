"""R17-QA-1: the share ratio of one of Alpaca's stock dividend records, read in one place for the live engine
(`engine/corp_guard`, the record a split row is booked by) and the daily store (`ingest/daily_bars`), which may not
import each other."""

from __future__ import annotations

import math
from collections.abc import Mapping

RATES_AGREE = 1e-4  # the two rates are rounded apart: they agree within this part of the ratio


def _rate(v: object) -> float | None:
    """A finite number above zero (a decimal string too), else None."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return None
    try:
        x = float(v)
    except ValueError:
        return None
    return x if math.isfinite(x) and x > 0 else None


def stock_dividend_ratio(row: Mapping) -> float | None:
    """New shares per old share, None when the record gives no usable ratio. Alpaca's `rate` is the total after it
    (1.05 for 5%), `additional_rate` (since 12 Dec 2026) the extra (0.05). A `rate` below 1 without the other is the
    extra, as Alpaca's page called it until then. Never a guess: two rates that do not agree, a rate that is no number
    above zero and a lone `rate` of exactly 1 are no ratio."""
    rate, extra = row.get("rate"), row.get("additional_rate")
    total = _rate(rate)
    if extra is None:
        return None if total is None or total == 1.0 else total if total > 1.0 else 1.0 + total
    more = _rate(extra)
    if more is None or (rate is not None and (total is None or abs(total - 1.0 - more) > RATES_AGREE * (1.0 + more))):
        return None
    return 1.0 + more
