"""M38 Q1 (#1916, decision 31): Custom's safety switches off, on paper, alone and all together, read by the engine
itself from the run's saved profile (tests/dst/profiles.py; invariants 17 and 18).

1. The pairs: for each switch a small scenario in which the net visibly acts while it is on, and the same scenario with
   the switch off, in which it does not. Without the first half a run with the switch off proves nothing.
2. All of them off at once on a bad day: Stop and sell still sells everything, the books match the venue.
3. What the switches can never reach: a broker that is not paper, a profile nobody can read, a version saved during the
   session, a second engine.
4. The teeth: an engine that ignores a switch, or a guard that acts while it is off, is a violation.
5. The seeds: `KAIBOT_DST_SWITCH_SEEDS` per switch alone and with everything off (default 0, the ordinary test run has
   the hand-written ones; `dst.yml`, on every pull request, runs 5), and at most two two-host seeds with everything off
   (a two-host seed costs over a minute). All together on the big book: tests/dst/test_dst_nets_off.py.

The daily loss cap and the market filter are money rules, the others act on the live process or the send. The
last-resort stop is a database function: see `profiles.py`."""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import timedelta

import pytest
from hosts import TwoHostSeeds, two_host_scenario
from profiles import ALL_OFF, SWITCHES, bad_week, by_name, saved
from scenarios import quiet_in, stock_filters_ignored
from world import (
    BOOK_NAMES,
    D0,
    SUMMER,
    Outage,
    Real,
    Result,
    World,
    book_names,
    daily_from,
    et,
    history_shapes,
    minute_frames,
    real_plan,
    run_scenario,
    run_seed,
)

S0, S1, S2 = SUMMER.sessions
NETS_ON = {"max_exposure_pct": 60}  # a Custom profile that sets one ordinary number: every net on, the same path
N = int(os.environ.get("KAIBOT_DST_SWITCH_SEEDS", "0"))
FIRST = int(os.environ.get("KAIBOT_DST_FIRST", "1"))
FALL = tuple((s, S1, 0.7) for s in ("B", "C"))  # the held stocks open 30% down: about 3% of the pot


def play(settings: dict, plan: dict, before=None, **kw) -> tuple[World, object]:
    w = World(quiet_in(SUMMER, plan, switches=saved(settings), **kw))
    if before is not None:
        before(w)
    return w, w.run()


def ok(w, res, sessions: int = 3):
    assert res.ok, res.report()
    assert res.stats["profile_sessions"] == sessions and w.profile_check.judged >= 1, res.stats  # not vacuous
    return res


def fills(w, day: str, side: str = "buy") -> dict:
    return {f["symbol"]: f["transaction_time"][11:16] for f in w.sim.fills
            if f["side"] == side and f["transaction_time"][:10] == day}


def halts(w) -> list[str]:
    return [h["kind"] for h in w.replica.tables.get("halt", [])]


def skipped(w) -> list[tuple]:
    return [(e["payload"]["kind"], e["payload"]["net_off"]) for e in w.replica.tables["event"]
            if e["type"] == "halt_skipped"]


# ---------------------------------------------------------------- 0. the four profiles, end to end (#1917)


@pytest.mark.parametrize(("kind", "settings"), [
    ("default", {"level": "balanced"}),  # saved as {}: it has no setting
    ("guided", {"level": "conservative"}),
    ("flexible", {"level": "aggressive", "market_filter": False}),
    ("custom", NETS_ON), ("custom", ALL_OFF)], ids=["kaibo default", "guided", "flexible", "custom", "custom off"])
def test_each_profile_starts_buys_and_sells(kind, settings):
    """As main run, by the owner's `new_run` command: it buys, sells what leaves the plan, keeps the books, names its
    kind and its switches at every session, and Stop and sell ends it flat. B leaves the plan on the second day."""
    level = settings.get("level", "balanced")
    w, res = play(settings, {S0: ("B", "C"), S1: ("C",), S2: ("C",)}, kind=kind, level=level)
    ok(w, res)
    assert set(fills(w, S0)) == {"B", "C"} and set(fills(w, S1, "sell")) == {"B"}
    w, res = play(settings, {S0: ("B", "C"), S1: ("B", "C"), S2: ("B", "C")}, kind=kind, level=level,
                  flatten=et(S1, "11:00"))
    ok(w, res, 2)
    assert set(fills(w, S1, "sell")) == {"B", "C"} and not any(float(p["qty"]) for p in w.sim.pos.values())


# ---------------------------------------------------------------- 1. each switch, on and off


def test_the_daily_loss_cap():
    day = dict(plan={S0: ("B", "C"), S1: ("B", "C", "D"), S2: ("B", "C", "D")}, moves=FALL)
    w, res = play(NETS_ON, **day)
    ok(w, res)
    assert halts(w) == ["daily_stop"] and not fills(w, S1) and set(fills(w, S2)) == {"D"}  # the buy waits a day
    w, res = play({"daily_loss_pct": None}, **day)
    ok(w, res)
    assert halts(w) == [] and set(fills(w, S1)) == {"D"} and res.stats["switches_reached"]["daily_loss_pct"] > 0


def test_the_order_cap():
    day = dict(plan={S0: ("B", "C", "D")}, pass_cap=(1, 1.5))
    w, res = play(NETS_ON, **day)
    ok(w, res)
    assert len(set(fills(w, S0).values())) == 3  # one order a pass: three minutes
    w, res = play({"pass_cap": False}, **day)
    ok(w, res)
    assert len(fills(w, S0)) == 3 and len(set(fills(w, S0).values())) == 1  # all in the first pass


def test_the_automatic_halts():
    """Three failed passes from 15:49 trip the kill switch; it clears after five clean ones, too late for the buys."""
    day = dict(plan={S0: ("B", "C")}, host=(("loop_error", et(S0, "15:49"), et(S0, "15:52")),))
    w, res = play(NETS_ON, **day)
    ok(w, res)
    assert halts(w) == ["engine_errors"] and not fills(w, S0) and set(fills(w, S1)) == {"B", "C"}
    w, res = play({"net_auto_halts": False}, **day)
    ok(w, res)
    assert halts(w) == [] and set(fills(w, S0)) == {"B", "C"}
    assert skipped(w) == [("engine_errors", "net_auto_halts")]


@pytest.mark.parametrize("off", [False, True])
def test_the_market_filter(off):
    """SPY closes below its 200-day average the evening before the first decision; the real rule decides."""
    w = World(quiet_in(SUMMER, {}, book=BOOK_NAMES, rule="real", moves=(("SPY", D0, 0.7),),
                       switches=saved({"market_filter": False} if off else NETS_ON)))
    res = ok(w, w.run())
    assert res.stats["profile_sessions"] == 3
    assert (len(fills(w, S0)) >= 5) if off else (w.sim.fills == [])


def test_the_backup_guard():
    """B is halted as its order goes out, so it rests; the engine then goes silent for seven minutes."""
    day = dict(plan={S0: ("B", "C")}, host=(("halt", "B", et(S0, "15:50"), et(S1, "09:40")),),
               outages=(Outage(et(S0, "15:52"), 7, kill=False),), watchdog=True)

    def first(w):
        return next(o["status"] for o in w.sim.orders.values() if o["symbol"] == "B")

    w, res = play(NETS_ON, **day)
    ok(w, res)
    assert res.stats["watchdog_acts"] == 1 and first(w) == "canceled" and halts(w) == ["watchdog"]
    w, res = play({"net_watchdog": False}, **day)
    ok(w, res)
    assert res.stats["watchdog_acts"] == 0 and first(w) == "expired" and halts(w) == []
    assert skipped(w) == [("watchdog", "net_watchdog")]


@pytest.mark.parametrize("off", [False, True])
def test_the_trend_sale_on_the_real_rule(off, monkeypatch):
    """The best-ranked holding and a name never bought (no cash left for it) both jump 20% on Tuesday. With the trend
    sale off the rule keeps the first at Wednesday's decision (big-book seed 5) and still may not buy the second."""
    stocks = book_names(BOOK_NAMES)
    daily = daily_from(minute_frames(0, SUMMER, stocks), SUMMER, stocks, history_shapes(0, stocks))
    top = list(real_plan(Real(opening=S0), daily, SUMMER)[S0])
    world = quiet_in(SUMMER, {}, book=BOOK_NAMES, rule="real", moves=((top[0], S1, 1.2), (top[-1], S1, 1.2)),
                     switches=saved({"trend_exit": False} if off else NETS_ON))
    w = World(world)
    ok(w, w.run())
    assert top[0] in fills(w, S0) and top[-1] not in fills(w, S0)
    assert (top[0] in fills(w, S2, "sell")) is not off
    wanted = w.check.ruled[-1][1]
    assert (top[0] in wanted) is off and top[-1] not in wanted
    stock_filters_ignored(monkeypatch)  # the check's teeth for the name it does not hold
    res = run_scenario(world)
    assert any(v.startswith("invariant 15e") and top[-1] in v for v in res.violations), res.report()


@pytest.mark.parametrize("seed", [6, 49])
def test_the_last_resort_stop_changes_nothing_in_the_engine(seed):
    """It is the database's own net: with it off the engine sends the same orders and gets the same fills."""
    def run(settings):
        s = quiet_in(SUMMER, {S0: ("B", "C"), S1: ("C", "D"), S2: ("D",)}, switches=saved(settings))
        w = World(bad_week(seed, s))
        ok(w, w.run())
        return [(f["symbol"], f["side"], f["qty"], f["price"], f["transaction_time"]) for f in w.sim.fills]

    off, on = run({**NETS_ON, "net_deadman": False}), run(NETS_ON)
    assert off == on and len(on) >= 4


# ---------------------------------------------------------------- 2. everything off, on a bad day


@pytest.mark.parametrize("settings", [NETS_ON, ALL_OFF], ids=["nets on", "all off"])
def test_stop_and_sell_sells_everything_whatever_is_off(settings):
    w, res = play(settings, {S0: ("B", "C", "D"), S1: ("B", "C", "D")}, moves=FALL, flatten=et(S1, "11:00"),
                  watchdog=True)
    ok(w, res, sessions=2)
    assert set(fills(w, S1, "sell")) == {"B", "C", "D"} and not {s for s, p in w.sim.pos.items() if float(p["qty"])}
    assert w.replica.tables["run"][-1]["status"] not in ("running", "scheduled", "paused")
    assert not fills(w, S2)


def test_everything_off_on_a_bad_day_buys_and_keeps_the_books():
    w, res = play(ALL_OFF, {S0: ("B", "C"), S1: ("B", "C", "D")}, moves=(*FALL, ("SPY", S0, 0.7)), pass_cap=(1, 1.5),
                  host=(("loop_error", et(S1, "15:49"), et(S1, "15:52")),), watchdog=True)
    ok(w, res)
    assert set(fills(w, S1)) == {"D"} and halts(w) == []
    assert {"daily_loss_pct", "net_auto_halts"} <= set(res.stats["switches_reached"])
    assert "7b" in res.stats["close_checks"]  # the books were compared with the venue at the closes


# ---------------------------------------------------------------- 3. what the switches can never reach


def test_the_price_collar_at_the_send_is_no_switch_and_stays():
    """B's order rests unfilled on S0 (it is halted) and is due again on S1, where it opens 30% lower: with everything
    off the engine still sends no buy that far from the close it was sized on (the pre-send gate, #441)."""
    w, res = play(ALL_OFF, {S0: ("B",), S1: ("B",)}, moves=(("B", S1, 0.7),),
                  host=(("halt", "B", et(S0, "15:50"), et(S1, "09:40")),))
    assert res.stats["profile_sessions"] == 3 and w.sim.fills == []
    held = [x[1] for e in w.replica.tables["event"] if e["type"] == "multi_day_orders"
            for x in e["payload"].get("withheld") or []]
    assert held and all("collar 10%" in x for x in held)


def test_on_a_broker_that_is_not_proven_paper_every_session_is_refused(monkeypatch):
    import kaibot.engine.profile_limits as pl

    w = World(quiet_in(SUMMER, {S0: ("B", "C"), S1: ("B", "C", "D")}, switches=saved(ALL_OFF)))
    w.profile_check = None  # invariants 17 and 18 are about a profile that runs
    monkeypatch.setattr(pl, "broker_is_paper", lambda broker: False)
    res = w.run()
    starts = [e["payload"] for e in w.replica.tables["event"] if e["type"] == "session_start"]
    assert len(starts) == 3 and all(p["profile_refused"] and p["nets_off"] == [] for p in starts)
    assert w.sim.orders == {} and halts(w) == ["config"] * 3, res.report()


def test_a_version_saved_during_the_session_waits_for_the_next_open():
    def save_later(w):
        w.profile_check = None  # it compares with one version; this run has two
        w.replica.profile_versions.append({"version": 2, "settings": {**NETS_ON, "daily_loss_pct": None},
                                           "created_at": et(S1, "09:31")})

    w, res = play(NETS_ON, {S0: ("B", "C"), S1: ("B", "C", "D")}, before=save_later, moves=FALL)
    assert res.ok, res.report()
    starts = [e["payload"] for e in w.replica.tables["event"] if e["type"] == "session_start"]
    assert [(p["profile"]["version"], p["nets_off"]) for p in starts] == [(1, []), (1, []), (2, ["daily_loss_pct"])]
    assert halts(w) == ["daily_stop"] and not fills(w, S1)  # the cap was on at S1's open, so it held all day


@pytest.mark.parametrize(("until", "sessions", "bought"), [("11:00", 3, S1), ("18:00", 2, S2)])
def test_a_profile_nobody_can_read_holds_the_buys_and_never_a_sale(until, sessions, bought):
    a, b = et(S1, "09:00"), et(S1, until)

    def no_answer(w):
        real = w.replica.rpc

        def rpc(fn, args):
            if fn == "kb_engine_run_profile" and a <= w.clock() < b:
                raise RuntimeError("planted: no answer")
            return real(fn, args)

        w.replica.rpc = rpc

    w, res = play(ALL_OFF, {S0: ("B", "C"), S1: ("C", "D"), S2: ("C", "D")}, before=no_answer)
    ok(w, res, sessions)
    assert set(fills(w, S1, "sell")) == {"B"} and set(fills(w, bought)) == {"D"}
    assert bought == S1 or not fills(w, S1)


# ---------------------------------------------------------------- 4. the teeth


def ignores_the_loss_cap(mp):
    from kaibot.engine.core import Engine

    mp.setattr(Engine, "daily_loss_cap", lambda self: self.policy().max_daily_loss_pct)


def ignores_the_engine_switches(mp):
    from kaibot.engine.core import Engine

    mp.setattr(Engine, "profile_nets_off", lambda self: frozenset())


def ignores_the_filter(mp):
    from kaibot.engine import profile_rules as pr

    real = pr._strategy
    mp.setattr(pr, "_strategy", lambda p, n: real(p, n).__class__(**{**vars(real(p, n)), "market_filter": True}))


def guard_never_asks(mp):
    import world

    mp.setattr(world, "main_run_net_off", lambda *a: False)


# C and D fall, not B: its unfilled buy is due again on S1, and the engine rightly sends no buy 30% off its sizing close
BAD = dict(moves=(("C", S1, 0.7), ("D", S1, 0.7), ("SPY", S0, 0.7)), pass_cap=(1, 1.5), watchdog=True,
           host=(("loop_error", et(S1, "15:49"), et(S1, "15:52")), ("halt", "B", et(S0, "15:50"), et(S1, "09:40"))),
           outages=(Outage(et(S0, "15:52"), 7, kill=False),))


@pytest.mark.parametrize(("plant", "words"), [
    (ignores_the_loss_cap, ["invariant 18: the daily loss cap is off"]),
    (ignores_the_engine_switches, ["invariant 17: the rule carries the switches []",
                                   "invariant 18: the order cap is off",
                                   "invariant 18: the automatic halts are off"]),
    (ignores_the_filter, ["invariant 17: the session's rule differs from the saved settings in ['market_filter']"]),
    (guard_never_asks, ["invariant 18: the backup guard is off and acted"])])
def test_a_switch_that_is_ignored_is_seen(plant, words, monkeypatch):
    plan = {S0: ("B", "C", "D"), S1: ("B", "C", "D")}
    assert play(ALL_OFF, plan, **BAD)[1].ok  # the same world without the plant
    plant(monkeypatch)
    res = play(ALL_OFF, plan, **BAD)[1]
    for word in words:
        assert any(word in v for v in res.violations), res.report()


# ---------------------------------------------------------------- 5. the seeds


if N:  # no budget, no test: an empty list would be a skipped test (KAIBOT_MAX_SKIPPED, docs/ops/skipped_tests.md)
    @pytest.mark.parametrize("seed", range(FIRST, FIRST + N))
    @pytest.mark.parametrize("name", [*SWITCHES, "all"])
    def test_the_invariants_hold_with_switches_off_under_seed(name, seed):
        res = run_seed(seed, switches=saved(by_name(name)))
        assert res.ok, res.report()

    @pytest.mark.parametrize("seed", range(FIRST, FIRST + min(N, 2)))
    def test_one_engine_sends_with_everything_off_on_two_hosts(seed):
        sc, plan = two_host_scenario(seed)
        w = TwoHostSeeds(bad_week(seed, replace(sc, switches=saved(ALL_OFF))), plan)
        res = w.run()  # its own verdict includes the one-sender check
        assert res.ok, f"two hosts {plan}\n{res.report()}"
        assert w.vm.enabled


def test_a_failing_seed_is_reported_with_its_switches():
    """The soak's "run it again" replays the seed with the switches off, or it would pass and mislead."""
    s = bad_week(6, quiet_in(SUMMER, {}, book=BOOK_NAMES, rule="real", switches=saved(ALL_OFF)))
    text = Result(s, ["x"], [], {}).report()
    assert "--switches-off all" in text and "summer book_loop nets_off  # why" in text
    one = bad_week(6, quiet_in(SUMMER, {}, switches=saved({"daily_loss_pct": None})))
    assert "--switches-off daily_loss_pct" in Result(one, ["x"], [], {}).report()
    assert by_name("all") == ALL_OFF and by_name("pass_cap") == {"pass_cap": False}


def test_the_bad_week_reaches_the_switches():
    """The seeds are worth their time only if the nets would have acted: over a few of them each one does."""
    reached: set[str] = set()
    for seed in (1, 2, 3, 4):
        reached |= set(run_seed(seed, switches=saved(ALL_OFF)).stats["switches_reached"])
    assert {"daily_loss_pct", "net_auto_halts"} <= reached
    s = bad_week(1, quiet_in(SUMMER, {}, switches=saved(ALL_OFF)))
    assert s.pass_cap[0] <= 2 and any(m[0] == "SPY" for m in s.moves)
    assert any(h[0] == "loop_error" and h[2] - h[1] >= timedelta(minutes=3) for h in s.host)
    assert run_scenario(s).ok
