"""T6-2 (#1683, audit 6): the live send's per-order value cap and its pass cap, through `LiveDaily.send`.

Both guards were tested only as pure functions (`PreSendGate.check(max_value=...)`, `reconcile_targets(cap=...)`).
Nothing needed the live send to COMPUTE the cap and HAND IT OVER, so `max_value=state["cap"]` -> `None` or
`cap=cap` -> `None` in `live_daily.py` left every test green. Here the real send loop runs on SimBroker:

1. the value cap: one buy of the plan at ten times the builder's shares (a planted sizing bug) is withheld at the
   venue door with "above the cap", journalled once as `md_withheld`, and every other order goes out as planned;
2. the pass cap: `multi_day.pass_cap` at two orders: each pass (one tick of the send window) sends two orders, the
   other buys are withheld with the cap's reason (and go out at the next ticks) and one critical
   `multi_day_error` (step `pass_cap`) is written for the rule and session.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from test_live_daily import POL
from test_presend_gate import Quoted, _first_plan, _orders_on, data  # noqa: F401  (the module's fixture)

from kaibot.broker.sim import NY
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.engine.targets import CAP_REACHED


def _quoted(data, s, tmp_path):  # noqa: F811
    return Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)


def _withheld(h, day):
    return [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]


def test_t6_2_a_buy_ten_times_too_large_is_withheld_above_the_value_cap(data, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    big = buys[0]
    real = ld.LiveDaily._plan

    def planted(self, r, session, rid):  # the sizing bug: one buy of the first plan at 10x its shares
        p = real(self, r, session, rid)
        if p and p.get("targets") and str(session) == str(day):
            p["targets"] = [[sym, q * 10 if sym == big and purpose == "buy" else q, purpose, w]
                            for sym, q, purpose, w in p["targets"]]
        return p

    monkeypatch.setattr(ld.LiveDaily, "_plan", planted)
    h = _quoted(data, s, tmp_path)
    h.stale, h.gap = set(), {}
    h.run()
    assert not [o for o in _orders_on(h, day) if o["symbol"] == big], "the oversized buy reached the venue"
    held = _withheld(h, day)
    assert [(b["symbol"], b["side"]) for b in held] == [(big, "buy")], held
    assert "above the cap" in held[0]["why"], held[0]["why"]
    got = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(h, day))
    want = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(dry, day) if o["symbol"] != big)
    assert got == want and got  # every other order exactly as without the bug


def test_t6_2_the_pass_cap_withholds_the_third_order_and_alarms_once(data, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    assert len(_orders_on(dry, day)) > 2
    monkeypatch.setattr(ld.profiles, "pass_cap", lambda *a, **k: (2, 100.0))
    h = _quoted(data, s, tmp_path)
    h.stale, h.gap = set(), {}
    assert h.live.pass_cap == (2, 100.0)
    h.run()
    sent = _orders_on(h, day)
    per_pass = Counter(datetime.fromisoformat(o["submitted_at"]).astimezone(NY).time() for o in sent)
    first = min(per_pass)
    assert per_pass[first] == 2 and max(per_pass.values()) == 2, per_pass  # each tick of the window is one pass
    capped = [b for b in _withheld(h, day) if b["why"].startswith(CAP_REACHED)]
    assert capped and all(b["side"] == "buy" for b in capped)
    alarms = [b for k, b in h.events if k == "multi_day_error" and b.get("step") == "pass_cap"
              and b.get("session") == str(day)]
    assert len(alarms) == 1 and alarms[0]["strategy"] == s.name, alarms
