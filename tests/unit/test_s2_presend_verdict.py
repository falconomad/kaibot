"""Audit 4, S-2 (P2), the minimal honest step: every order of the live multi-day path carries its pre-trade verdict
(which checks ran, their numbers, the result) in its meta, journalled with its `om_intent`. `risk.gate.evaluate` is
not rewritten (the audit's January item)."""

from __future__ import annotations

from test_presend_gate import POL, Quoted, data  # noqa: F401  (the module's fixture)

from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.strategies import momentum as mom


def test_every_live_multi_day_order_has_a_pre_trade_verdict(data, tmp_path):  # noqa: F811
    s = mom.VERSIONS["trend_momentum"]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    intents = [b for *_, b in h.journal.entries(kinds=("om_intent",)) if b.get("purpose") != "stop"]
    assert intents and any(b["side"] == "buy" for b in intents) and any(b["side"] == "sell" for b in intents)
    for b in intents:
        v = b["meta"].get("presend")
        assert v and v["v"] == 1 and v["side"] == b["side"], b
        if b["side"] == "sell":
            assert v["result"] == "pass" and "sale" in v["checks"]
            continue
        assert v["result"] in ("pass", "cut"), v
        q, c = v["checks"]["quote"], v["checks"]["cash"]
        assert {"close", "collar_pct", "cap", "bid", "ask", "age_s", "move_pct", "value"} <= set(q), q
        assert abs(q["move_pct"]) <= q["collar_pct"] and q["value"] <= q["cap"]
        assert c["cost"] is not None and c["room"] is not None and c["cost"] <= c["room"] + 1e-6 \
            or v["result"] == "cut", c
