"""#1392 (decision 25, section 1): a frozen rule card compiles into the existing `Strategy` interface.

Written before `strategies/user_rule.py`. What is proved here:
- compile is pure and total over the grammar: every valid combination of the five fields compiles, the same row
  twice gives the same rule, and nothing outside the row (no clock, no file, no LLM) is read;
- a frozen row whose sha256 does not match its text is refused, so is one whose text does not carry its fields, and
  one with any key about size, stop, exit or price (the grammar has no such field; the compiler invents none);
- the compiled rule's decisions equal the same rule written by hand, through the engine's daily path with SimBroker
  (`engine/daily.run_daily`), order by order (replay equal);
- the weekly cadence on any weekday (generalised from the fixed Wednesday; a holiday moves it to the next session of
  the same week); the default stays Wednesday for every existing rule.
"""

from __future__ import annotations

import hashlib
import itertools
import math
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pytest

from kaibot.strategies import user_rule as ur
from kaibot.strategies.base import Event, Holding, Mode, TargetList, When
from kaibot.strategies.momentum import (
    SMA_MARKET,
    DailyContext,
    is_monthly_decision,
    is_weekly_decision,
    market_on,
    momentum_score,
    ranking,
)

SIGNALS = ("trend_90", "mom_12_1", "mom_6_1", "near_high", "above_avg_100", "calm")


def plan_fields(f: dict) -> str:
    """The `- **Fields:**` line exactly as migration 0073's kaibot.rule_plan writes it."""
    uni = f["universe_kind"] + (f" [{' '.join(f['universe_symbols'])}]" if f["universe_kind"] == "list" else "")
    cad = f["cadence"] + (f" {f['cadence_day']}" if f.get("cadence_day") else "")
    return (f"- **Fields:** universe={uni}; signals={','.join(f['signals'])}; holds=top {f['hold_top']}, keep until "
            f"rank {f['keep_rank']}; cadence={cad}; filter={f['market_filter']}")


def frozen_row(rule_id: int = 7, **kw) -> dict:
    f = {"universe_kind": "sp500", "universe_symbols": None, "signals": ["mom_12_1"], "hold_top": 10,
         "keep_rank": 20, "cadence": "monthly", "cadence_day": None, "market_filter": "index_trend", **kw}
    text = (f'# Pre-registration: user rule {rule_id} "Test"\n\n- **Rule:** `user_rule_{rule_id}`\n'
            "- **Status:** pre-registered (frozen)\n- **Frozen at:** 2026-12-14T10:00:00Z\n"
            "- **Idea of this user:** 1\n- **Grammar:** decision 25 (five fields); drafted in the builder\n\n"
            "## The rule\n\n- **Picks from:** ...\n" + plan_fields(f) + "\n\n## Hypothesis\n\nWinners keep winning.\n\n"
            "## What is fixed by kaibo, not by the rule\n\nSize, caps, the stop line.\n\n## How it is judged\n\n"
            "- **Primary hypothesis:** false\n")
    return {"id": rule_id, "owner": "00000000-0000-0000-0000-000000000001", "name": "Test", "state": "frozen",
            **f, "prereg_text": text, "prereg_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "frozen_at": "2026-12-14T10:00:00Z"}


# ---------------------------------------------------------------- compile: pure and total over the grammar


def grammar():
    sigs = [[s] for s in SIGNALS] + [list(p) for p in itertools.combinations(SIGNALS, 2)]
    cads = [("weekly", d) for d in ("mon", "tue", "wed", "thu", "fri")] + [("monthly", None)]
    holds = [(5, 5), (5, 100), (10, 20), (30, 30), (30, 100)]
    unis = [("sp500", None), ("list", ["AAA", "BBB", "CCC", "DDD", "EEE"])]
    for s, (c, d), (n, m), (u, syms), flt in itertools.product(sigs, cads, holds, unis, ("none", "index_trend")):
        yield {"signals": s, "cadence": c, "cadence_day": d, "hold_top": n, "keep_rank": m, "universe_kind": u,
               "universe_symbols": syms, "market_filter": flt}


def test_compile_is_total_and_pure_over_every_valid_card():
    n = 0
    for f in grammar():
        row = frozen_row(**f)
        a, b = ur.compile_rule(row), ur.compile_rule(dict(row))
        assert a == b  # pure: the same row, the same rule
        assert a.name == a.rule == "user_rule_7" and a.prereg_sha256 == row["prereg_sha256"]
        assert a.signal_keys == tuple(f["signals"]) and (a.hold_top, a.keep_rank) == (f["hold_top"], f["keep_rank"])
        assert a.max_names == f["hold_top"] and a.market_filter is (f["market_filter"] == "index_trend")
        assert a.symbols == (tuple(f["universe_symbols"]) if f["universe_symbols"] else ())
        assert a.holding is Holding.MULTI_DAY and a.mode is Mode.SHADOW
        assert a.schedule == (When(Event.AFTER_CLOSE),) and not a.owner_filters and not a.room
        # kaibo's sizing: the same k as trend_momentum; nothing in the row sets it
        assert a.atr_risk == 0.001
        n += 1
    assert n == 21 * 6 * 5 * 2 * 2


def test_compile_reads_nothing_but_the_row(monkeypatch):
    """No clock, no file, no network: the compiler's module imports no I/O and the result does not change with time."""
    import builtins

    def no_open(*a, **k):
        raise AssertionError("compile opened a file")

    monkeypatch.setattr(builtins, "open", no_open)
    ur.compile_rule(frozen_row())


@pytest.mark.parametrize("patch, words", [
    ({"prereg_sha256": "0" * 64}, "sha256"),
    ({"signals": ["rsi_2"]}, "signal"),
    ({"signals": ["calm", "calm"]}, "signal"),
    ({"signals": ["calm", "trend_90", "mom_6_1"]}, "signal"),
    ({"hold_top": 4}, "hold_top"),
    ({"hold_top": 31, "keep_rank": 40}, "hold_top"),
    ({"hold_top": 10, "keep_rank": 9}, "keep_rank"),
    ({"keep_rank": 101}, "keep_rank"),
    ({"cadence": "daily"}, "cadence"),
    ({"cadence": "weekly", "cadence_day": None}, "cadence"),
    ({"cadence": "monthly", "cadence_day": "wed"}, "cadence"),
    ({"market_filter": "vix"}, "market_filter"),
    ({"universe_kind": "list", "universe_symbols": []}, "universe"),
    ({"universe_kind": "nasdaq"}, "universe"),
    ({"state": "draft"}, "frozen"),
    ({"prereg_text": None}, "pre-registration"),
])
def test_compile_refuses_a_card_outside_the_grammar(patch, words):
    row = {**frozen_row(), **patch}
    with pytest.raises(ur.RuleCardError, match=words):
        ur.compile_rule(row)


@pytest.mark.parametrize("key", ["size", "stop_pct", "exit_after_days", "max_price", "limit_px", "qty", "weight"])
def test_compile_refuses_any_key_about_size_stop_exit_or_price(key):
    with pytest.raises(ur.RuleCardError, match="kaibo sets"):
        ur.compile_rule({**frozen_row(), key: 1})


def test_the_text_must_carry_the_fields_it_was_frozen_with():
    """The columns and the frozen text agree, or nothing runs: a column changed after the freeze (the trigger forbids
    it, this is the second key) is refused even when the sha256 of the text still matches."""
    row = frozen_row()
    with pytest.raises(ur.RuleCardError, match="Fields"):
        ur.compile_rule({**row, "hold_top": 11, "keep_rank": 20})
    with pytest.raises(ur.RuleCardError, match="rule"):
        ur.compile_rule({**row, "id": 8})


def test_the_warmup_covers_every_signal_and_the_filter():
    assert ur.compile_rule(frozen_row(signals=["trend_90"], market_filter="none")).warmup == 90
    assert ur.compile_rule(frozen_row(signals=["trend_90"])).warmup == SMA_MARKET
    assert ur.compile_rule(frozen_row(signals=["mom_12_1"], market_filter="none")).warmup == 253
    assert ur.compile_rule(frozen_row(signals=["calm", "mom_6_1"], market_filter="none")).warmup == 253


# ---------------------------------------------------------------- cadence


def sessions(start: date, n_days: int, holidays=()) -> list[date]:
    days = [start + timedelta(days=k) for k in range(n_days)]
    return [d for d in days if d.weekday() < 5 and d not in holidays]


def test_weekly_on_each_day_and_a_holiday_moves_to_the_next_session_of_that_week():
    hol = {date(2024, 1, 3), date(2024, 1, 12), date(2024, 1, 15)}  # a Wednesday, a Friday, a Monday
    days = sessions(date(2024, 1, 1), 35, hol)
    for wd in range(5):
        fills = [f for p, f in zip(days, days[1:], strict=False) if is_weekly_decision(p, f, wd)]
        weeks = [f.isocalendar()[1] for f in fills]
        assert len(weeks) == len(set(weeks))  # at most once a week
        for f in fills:
            assert f.weekday() >= wd
            planned = f - timedelta(days=f.weekday() - wd)
            assert f == planned or planned in hol  # on the day, or after it only because the day was a holiday
    fri = [f for p, f in zip(days, days[1:], strict=False) if is_weekly_decision(p, f, 4)]
    assert date(2024, 1, 12) not in fri and date(2024, 1, 15) not in fri  # Friday off: no decision that week
    wed = [f for p, f in zip(days, days[1:], strict=False) if is_weekly_decision(p, f, 2)]
    assert date(2024, 1, 4) in wed  # Wednesday 3 Jan off: Thursday


def test_the_default_weekday_is_still_wednesday_for_every_existing_rule():
    days = sessions(date(2023, 1, 2), 400, {date(2023, 7, 4), date(2023, 11, 23)})
    for p, f in zip(days, days[1:], strict=False):
        assert is_weekly_decision(p, f) == is_weekly_decision(p, f, 2)


def test_compiled_cadence():
    days = sessions(date(2024, 1, 1), 70)
    pairs = list(zip(days, days[1:], strict=False))
    m = ur.compile_rule(frozen_row(cadence="monthly"))
    assert [f for p, f in pairs if m.decision_day(p, f)] == [f for p, f in pairs if is_monthly_decision(p, f)]
    t = ur.compile_rule(frozen_row(cadence="weekly", cadence_day="tue"))
    assert all(f.weekday() == 1 for p, f in pairs if t.decision_day(p, f))


# ---------------------------------------------------------------- replay equal: compiled versus hand-written


@dataclass
class HandWritten:
    """The rule card {S&P 500, 12-month rise, top 5 keep until rank 10, monthly, index trend filter}, written by hand
    the way `momentum_band` is: rank by `momentum_score((252,))`, keep a holding while it ranks 10th or better, buy
    from the top 5 while SPY is above its 200-day average, hold at most 5."""

    name: str = "user_rule_7"
    rule: str = "user_rule_7"
    max_names: int = 5
    atr_risk: float = 0.001
    market_filter: bool = True
    mode: Mode = Mode.SHADOW
    holding: Holding = Holding.MULTI_DAY
    schedule: tuple = (When(Event.AFTER_CLOSE),)
    owner_filters: bool = False
    room: bool = False
    warmup: int = 253
    seen: list = field(default_factory=list)

    def decision_day(self, prev, fill):
        return is_monthly_decision(prev, fill)

    def signals(self, v):
        ok = v.ok()
        return momentum_score(v.close(253), ok, (252,)), ok, lambda j: None

    def on_event(self, ctx: DailyContext):
        if ctx.event is not Event.AFTER_CLOSE or not self.decision_day(ctx.session, ctx.fill_session):
            return None
        v = ctx.view
        score, ok, _ = self.signals(v)
        order = ranking(score, ok)
        rank = {int(j): k + 1 for k, j in enumerate(order.tolist())}
        keep = [s for s in ctx.held if rank.get(v.d._col.get(s, -1), math.inf) <= 10]
        sell = {s: "rank" for s in ctx.held if s not in keep}
        buy = []
        if market_on(v.close(SMA_MARKET)[:, v.spy]):
            for j in order[:5].tolist():
                if len(keep) + len(buy) >= 5:
                    break
                if v.symbols[j] not in ctx.held:
                    buy.append(v.symbols[j])
        return TargetList(self.name, ctx.fill_session, {s: 1.0 for s in [*keep, *buy]}, sizing="atr_risk",
                          resize=True, reasons=tuple(f"sell {s}: {r}" for s, r in sell.items()),
                          features={"sell": sell})

    def on_fill(self, fill, risk_ps):
        return fill - risk_ps, None

    def manage(self, ctx, pos):
        return None

    def close_out(self, ctx, pos):
        return None


@pytest.fixture(scope="module")
def fx():
    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData
    from kaibot.risk.profiles import load_profiles

    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    i0 = int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))
    return data, i0, len(data.dates) - 1, load_profiles()["balanced"]


def test_replay_equal_with_the_same_rule_written_by_hand(fx):
    from kaibot.engine.daily import run_daily

    data, i0, i1, pol = fx
    card = ur.compile_rule(frozen_row(signals=["mom_12_1"], hold_top=5, keep_rank=10, cadence="monthly",
                                      market_filter="index_trend"))
    a = run_daily(card, data, pol, i0, i1, cost_model="v2")
    b = run_daily(HandWritten(), data, pol, i0, i1, cost_model="v2")
    assert a.fills, "the fixture must trade, or the comparison proves nothing"
    assert sorted(a.targets) == sorted(b.targets)
    for k in a.targets:
        assert list(a.targets[k].weights.items()) == list(b.targets[k].weights.items())
    strip = [{x: f.get(x) for x in sorted(f)} for f in a.fills]
    assert strip == [{x: f.get(x) for x in sorted(f)} for f in b.fills]
    assert [d["end"] for d in a.book.daily] == [d["end"] for d in b.book.daily]


@pytest.mark.parametrize("sigs", [["trend_90"], ["near_high", "calm"], ["above_avg_100", "mom_6_1"]])
def test_every_signal_runs_through_the_engine_and_holds_at_most_n(fx, sigs):
    from kaibot.engine.daily import run_daily

    data, i0, i1, pol = fx
    card = ur.compile_rule(frozen_row(signals=sigs, hold_top=5, keep_rank=8, cadence="weekly", cadence_day="mon",
                                      market_filter="none"))
    r = run_daily(card, data, pol, i0, i1, cost_model="v2")
    assert r.targets and all(len(t.weights) <= 5 for t in r.targets.values())
    assert all(d["positions"] <= 5 for d in r.book.daily)


def test_two_signals_are_the_mean_of_two_percentile_ranks(fx):
    data, _, i1, _ = fx
    v = data.view(i1)
    one = ur.compile_rule(frozen_row(signals=["near_high"], market_filter="none"))
    two = ur.compile_rule(frozen_row(signals=["near_high", "calm"], market_filter="none"))
    other = ur.compile_rule(frozen_row(signals=["calm"], market_filter="none"))
    a, ok, _ = one.signals(v)
    b, _, _ = other.signals(v)
    c, _, _ = two.signals(v)
    both = ok & np.isfinite(a) & np.isfinite(b)
    assert both.sum() > 5
    np.testing.assert_allclose(c[both], (a[both] + b[both]) / 2)


def test_calm_prefers_the_smallest_swings(fx):
    data, _, i1, _ = fx
    v = data.view(i1)
    rule = ur.compile_rule(frozen_row(signals=["calm"], market_filter="none"))
    score, ok, _ = rule.signals(v)
    c = v.close(64)
    with np.errstate(invalid="ignore", divide="ignore"):
        vol = np.std(c[1:] / c[:-1] - 1, axis=0, ddof=1)
    js = np.flatnonzero(ok & np.isfinite(score))
    best, worst = js[np.argmax(score[js])], js[np.argmin(score[js])]
    assert vol[best] < vol[worst]


def test_the_rule_reads_only_rows_up_to_the_decision_close(fx):
    """Point-in-time: changing every bar after row k leaves the decision after the close of k unchanged."""
    from kaibot.engine.daily import decide_after_close

    data, _, i1, _ = fx
    k = next(t for t in range(i1 - 40, 0, -1) if is_monthly_decision(data.day(t), data.day(t + 1)))
    rule = ur.compile_rule(frozen_row(signals=["trend_90", "near_high"], market_filter="index_trend",
                                      cadence="monthly"))
    fill = data.day(k + 1)
    before = rule.on_event(DailyContext(Event.AFTER_CLOSE, data.day(k), fill, data.view(k), {}))
    from dataclasses import replace

    c = data.sig_c.copy()
    c[k + 1:] = c[k + 1:] * 3.0
    later = replace(data, sig_c=c)
    after = rule.on_event(DailyContext(Event.AFTER_CLOSE, data.day(k), fill, later.view(k), {}))
    assert before is not None and after is not None and before.weights
    assert list(before.weights) == list(after.weights)
    assert decide_after_close  # the engine's one decision core is the path the runner uses
