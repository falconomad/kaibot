"""Audit 8, E8-3: a Custom run's own "sell everything at this fall" ends that run only. It retired the rule by name,
so every later run (Kaibo default too) sat in cash until someone edited the Mac's settings, and nothing said so. Kaibo's
own line retires the rule as before; a session of a run whose rule is retired says so."""

from __future__ import annotations

import pytest
from test_engine_reads_run_profile import _account, _answer, _ev
from test_failsafe_drills import DAY1
from test_live_daily_engine import MD
from test_m9_commands import _cmd


def _ended(tmp_path, monkeypatch, settings, kind="custom", **kw):
    """Day 1 buys B, day 2 opens 30 % lower: the book ends at 5 %."""
    monkeypatch.delenv("KAIBOT_REENABLE", raising=False)
    a = _account(tmp_path, monkeypatch, gap_b=0.7, book_end=5.0)
    a.answer = lambda args: _answer(args["p_run"], kind=kind, settings=settings)
    if kind is None:
        a.eng.run["profile_id"] = None
    a.ticks(a.open1, 0, 30)
    a.broker.pos["B"] = {"qty": 40, "avg_entry_price": a.px_b}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 40, "px": a.px_b,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 4)
    assert a.eng.daily.account.book_ended()
    return a


def _halt(a, kind):
    return [h for h in a.store.tables.get("halt", []) if h["kind"] == kind]


def _next_run(a):
    _cmd(a, "new_run", {"amount_usd": 5000, "level": "balanced"}, "nr")
    a.ticks(a.open2, 4, 20)
    a.eng.apply_commands()
    a.ticks(a.open2, 20, 25)


@pytest.mark.parametrize("line", [5.0, None])
def test_e8_3_customs_own_line_ends_the_run_and_not_the_rule(tmp_path, monkeypatch, line):
    a = _ended(tmp_path, monkeypatch, {"run_end_pct": line})
    a.ticks(a.open2, 4, 10)
    assert "B" not in a.broker.pos  # sold, as asked
    (h,) = _halt(a, "book_drawdown")
    assert "reached its end of 5%" in h["reason"] and "the rule is not retired" in h["reason"]
    (e,) = _ev(a, "multi_day_book_ended")
    assert e["own_line"] is True
    assert _halt(a, "multi_day_retired") == _ev(a, "multi_day_retired") == []
    assert a.eng.daily.retirement(MD) is None
    a.restart()
    assert a.eng.daily.account.book_ended() and a.eng.daily.retirement(MD) is None  # this run stays ended
    _next_run(a)
    assert [r.name for r in a.eng.daily.active()] == [MD] and not a.eng.daily.account.book_ended()
    assert not [e for e in _ev(a, "multi_day_no_decision") if "buys nothing" in e["note"]]


@pytest.mark.parametrize("kind,settings", [("custom", {"max_exposure_pct": 60}), ("guided", {}), (None, {})])
def test_e8_3_kaibos_own_line_retires_the_rule_and_the_next_run_says_so(tmp_path, monkeypatch, kind, settings):
    a = _ended(tmp_path, monkeypatch, settings, kind=kind)
    assert "the rule is not retired" not in _halt(a, "book_drawdown")[0]["reason"]
    assert "own_line" not in _ev(a, "multi_day_book_ended")[0]
    assert len(_halt(a, "multi_day_retired")) == 1 and a.eng.daily.active() == []
    before = len(_ev(a, "multi_day_no_decision"))
    _next_run(a)
    said = _ev(a, "multi_day_no_decision")[before:]
    assert len(said) == 1 and said[0]["strategy"] == MD
    assert "this run buys nothing" in said[0]["note"] and "retired" in said[0]["note"]
    assert said[0]["reenable"].startswith(f"KAIBOT_REENABLE={MD}:")
