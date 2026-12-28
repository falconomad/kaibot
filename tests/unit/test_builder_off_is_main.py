"""With none of the single builder's settings on, the live path is what it was before them (#2115): every evening's
decision record, every send's plan, every order and fill. The digests were taken with this same code on main at
b911c58, the commit the builder started from. A later change of the live path that means to change one of them records
it anew. Keys that only measure or explain (`RECORD_ONLY`, engine audit A6 D4 and A2 E2) are left out."""

from __future__ import annotations

import hashlib
import json

import pytest
from test_live_daily import POL, Harness, venue_fills, venue_orders
from test_live_daily import data as _data

from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.strategies import momentum as mom

data = _data
# decisions and events: with R50-WEB-1's `risk_off`; without that field they are as before it
MAIN = {
    "trend_momentum": {"decisions": "825864bf1950e450", "plans": "44c81d2cb5d5eefa", "events": "08d6fef31887d6da",
                       "orders": "6fdf9b4264a37a85", "fills": "f064fbff43177a78"},
    "mom_12_1_band": {"decisions": "e3d542d2ab8bef5f", "plans": "25c0d3d24dd269f3", "events": "aa3df5ee959e279f",
                      "orders": "68cdb1fc30266b74", "fills": "d5c0d279349926dd"},
}
RECORD_ONLY = {"took_s", "planned_at", "px", "sizing"}


def _round(x):
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, dict):
        return {str(k): _round(v) for k, v in x.items()}
    return [_round(v) for v in x] if isinstance(x, list | tuple) else x


def digests(data, tmp_path, name) -> dict[str, str]:
    s = mom.VERSIONS[name]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()

    def said(kind):
        return [{k: v for k, v in b.items() if k not in RECORD_ONLY} for *_, b in h.journal.entries(kinds=(kind,))]

    parts = {"decisions": said("md_decision"), "plans": said("md_send"),
             "events": h.events, "orders": venue_orders(h.broker), "fills": venue_fills(h.broker)}
    assert all(len(v) > 5 for v in parts.values())
    return {k: hashlib.sha256(json.dumps(_round(v), sort_keys=True, default=str).encode()).hexdigest()[:16]
            for k, v in parts.items()}


@pytest.mark.parametrize("name", ["trend_momentum", "mom_12_1_band"])
def test_everything_off_is_main(data, tmp_path, name):
    assert digests(data, tmp_path, name) == MAIN[name]
