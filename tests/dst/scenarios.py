"""Hand-written scenarios of the deterministic simulation (M12 ticket 3.2, #464), and the planted bugs.

A hand-written scenario answers one "what happens if" question: a fixed plan, no random faults, one or two named
ones (`Forced`), one outage. Each of the engine-safety findings of milestone M9 that were fixed has one here
(`FINDINGS`), with the planted bug that takes the fix away again (`PLANTED`: a patch of one method, applied by the
test and undone after it). The engine as it is passes each scenario; with the fix taken away the scenario breaks an
invariant. That is the proof that the simulation would have found the finding, and that it will notice the day a
refactoring loses the fix.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import numpy as np
from world import D0, D1, D2, D3, SUMMER, THANKSGIVING, THANKSGIVING_NO_CALENDAR, WEEKS, Outage, Scenario, Week, et

from kaibot.broker.faulty import NO_FAULTS, Forced
from kaibot.broker.sim import NY
from kaibot.engine import live_daily as ld
from kaibot.engine import order_path
from kaibot.engine.core import Engine
from kaibot.engine.orders import OrderManager
from kaibot.strategies import momentum as mom

ON_TIME = {D0: et(D0, "16:10"), D1: et(D1, "16:10"), D2: et(D2, "16:10"), D3: et(D3, "16:10")}


def quiet(plan: dict, **kw) -> Scenario:
    """A scenario without random faults: every daily view on time, no outage, no watchdog, unless `kw` says so."""
    kw.setdefault("ready", ON_TIME)
    kw.setdefault("profile", NO_FAULTS)
    return Scenario(0, {D1: None, D2: None, D3: None, **plan}, **kw)


def quiet_in(week: Week, plan: dict, **kw) -> Scenario:
    """`quiet` in another week (audit 2, 5.16), on the live process's engine (the book loop) unless `kw` says so:
    every evening's view ten minutes after that session's close."""
    kw.setdefault("ready", {d: et(d, week.close(d)) + timedelta(minutes=10) for d in week.evenings})
    kw.setdefault("profile", NO_FAULTS)
    kw.setdefault("book_loop", True)
    return Scenario(0, {**dict.fromkeys(week.sessions), **plan}, week=week, **kw)


# ---------------------------------------------------------------- the 24-25 Nov 2026 Mac sleep (audit 2, 5.17)
# The week around the incident: the run is up on Mon 23 Nov, buys on Tue 24 Nov, the Mac sleeps that evening.
NOV_24 = Week("nov_24", ("2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30"),
              closes=(("2026-11-27", "13:00"),), holidays=("2026-11-26",))
HEARTBEAT_STOPS = datetime(2026, 11, 24, 22, 45, 50, tzinfo=UTC)  # 17:45 New York, after the close
MAC_WAKES = datetime(2026, 11, 25, 15, 47, 55, tzinfo=UTC)  # the watchdog's halt: "engine heartbeat 61325 s old"
STORE_COMPLETE = datetime(2026, 11, 25, 16, 0, tzinfo=UTC)  # both night fetches missed; the store is in at about 16:00


def mac_sleep_24_25_nov(**kw) -> Scenario:
    """Product's timeline of the incident (second audit, "The 24-25 Nov sleep"), replayed: heartbeat stops 22:45 UTC
    on 24 Nov; the Mac (engine and watchdog) sleeps until 15:47:55 UTC on 25 Nov, when the watchdog acts on a heartbeat
    61325 s old; the engine is started again at 15:48; the daily store has the view of 24 Nov only from about 16:00;
    the late decision (sell B, the stand-in for XOM, "on trend") follows within LATE_EVERY. The live process's loop
    (book loop, lease, gap watch), every minute run as the live loop runs it."""
    kw.setdefault("ready", {"2026-11-23": et("2026-11-23", "16:10"), "2026-11-24": STORE_COMPLETE,
                            "2026-11-25": et("2026-11-25", "16:10"), "2026-11-27": et("2026-11-27", "13:10")})
    kw.setdefault("outages", (Outage(HEARTBEAT_STOPS, 0, kill=False, mac=True, until=MAC_WAKES, restart=True),))
    kw.setdefault("watchdog", True)
    kw.setdefault("lease", True)
    kw.setdefault("sparse", False)
    return quiet_in(NOV_24, {"2026-11-24": ("B",), "2026-11-25": ()}, **kw)


# ---------------------------------------------------------------- the planted bugs
def no_late_decision(mp) -> None:
    """M9 1.3 taken away: a session that opens without its decision record goes without one."""
    mp.setattr(ld.LiveDaily, "catch_up", lambda self, session, force=False: [])


def no_late_send(mp) -> None:
    """M9 1.4 taken away: a decision whose window was missed is never sent."""
    mp.setattr(ld.LiveDaily, "_unsent", lambda self, rule, session, rid: None)


def one_clock_per_pass(mp) -> None:
    """E-2 (#1193) taken away: the target loop builds every order with the pass's one `now` and no end (as before)."""
    real = ld.reconcile_targets

    def once(*a, **k):
        k.pop("clock", None)
        k.pop("until", None)
        return real(*a, **k)

    mp.setattr(ld, "reconcile_targets", once)


def silent_send(mp) -> None:
    """E-1 (#1196) taken away: the send loop does not beat (the engine beats only after the tick, as before)."""
    mp.setattr(ld.LiveDaily, "_send_beat", lambda self, rule, session, planned: (lambda: None))


def silent_tick(mp) -> None:
    """The world before E-1 (#1196): nothing beats from inside a tick. Since E-1 the world wires `Engine.on_progress`
    to the engine's beat (as engine/__main__ does), so the send's beats (`LiveDaily._send_beat`) and the history
    load's write the heartbeat the watchdog reads; a seed found before that, in a test that rebuilds the world it
    was found in, plants this."""
    from kaibot.engine.core import Engine

    real = Engine.tick

    def tick(self, *a, **kw):
        hook = self.__dict__.get("on_progress")
        self.on_progress = lambda st: None
        try:
            return real(self, *a, **kw)
        finally:
            if hook is not None:
                self.on_progress = hook

    mp.setattr(Engine, "tick", tick)


def tick_beats_do_not_renew(mp) -> None:
    """E-1's renewal taken away, its beats kept (#1196): a beat from inside the tick (the send's, E-1; the history
    load's and the flatten's, through the same `Engine.on_progress`, which the world wires to the beat since E-1 as
    engine/__main__ does) writes the heartbeat row but leaves the lease to the order fence, as before E-1. Not a fix
    taken away: a retargeting for the scenarios whose planted bug sits behind the fence. Since E-1 the send's first
    beat renews the lease a moment before the fence's own renewal, in the same minute of the world's clock, so a
    lease fault meets the beat first: a renewal spell leaves the buy waiting as "lease unverified" (sent at the next
    pass, never refused at the fence), a lease another engine took stops the loop before the first order. The
    guarantee is the same (tests/test_send_beat_fence_1196.py); to find #735's bug, or to show the fence alone
    stopping a woken Mac, the fence must be the first to meet the fault. The loop's beat after the tick still renews."""
    from kaibot.engine import __main__ as main
    from kaibot.engine.core import Engine

    inside = [0]
    real_tick, real_make = Engine.tick, main.make_beat

    def tick(self, *a, **kw):
        inside[0] += 1
        try:
            return real_tick(self, *a, **kw)
        finally:
            inside[0] -= 1

    def make_beat(eng, lease, host, stop):
        beat = real_make(eng, lease, host, stop)

        def planted(st):
            if not inside[0]:
                return beat(st)
            renew = lease.renew
            lease.renew = lambda force=False: lease.ok  # (lost stays lost: `ok` is False then)
            try:
                return beat(st)
            finally:
                lease.renew = renew

        return planted

    mp.setattr(Engine, "tick", tick)
    mp.setattr(main, "make_beat", make_beat)


def cancel_never_sent_again(mp) -> None:
    """#491 taken away: a cancel request is made once; one the venue never got is not repeated."""
    cancel, ask = OrderManager.cancel, OrderManager._ask_cancel

    def cancel_once(self, coid):
        self._first_request = True
        try:
            return cancel(self, coid)
        finally:
            self._first_request = False

    def ask_once(self, r):
        if getattr(self, "_first_request", False):
            ask(self, r)

    mp.setattr(OrderManager, "cancel", cancel_once)
    mp.setattr(OrderManager, "_ask_cancel", ask_once)


def lost_without_evidence(mp) -> None:
    """M9 1.11 taken away: an order two lookups did not find is called lost, and the decision is sent again. Since
    #535 a fill of an order called lost is adopted, a second guard against the same hole, and since #944 the next
    attempt reuses the lost order's client id, a third: one guard gone is not visible from outside (the point of
    having more than one), so the plant takes those away too."""
    mp.setattr(OrderManager, "_lost_evidence", lambda self, r, over=False: (None, None))
    mp.setattr(OrderManager, "_claim", lambda self, a: None)
    # #944: a third guard, the next attempt under the lost order's own client id (the venue refuses a duplicate)
    mp.setattr(OrderManager, "lost_attempt", lambda self, base: None)


def unbooked_fill_of_today_only(mp) -> None:
    """#507 taken away: the target loop waits only for an unbooked fill of today's own orders. The live path has a
    second guard against the same double buy (the reconciliation's "unbooked" difference refuses every buy: the
    simulation shows that it holds, see test_dst.py), so the planted bug takes that away too: one guard gone is not
    visible from outside, which is the point of having two."""
    unbooked = OrderManager.unbooked

    def today_only(self, symbol, strategy=None, session=None):
        return unbooked(self, symbol, strategy, session or str(self.now().astimezone(NY).date()))

    mp.setattr(OrderManager, "unbooked", today_only)
    mp.setattr(ld._Gate, "allows", lambda self, symbol, side, purpose="target", qty=None: None)
    # #446 step 3: the order seam's trading-state gate is a third guard (the same reconciliation block, asked at
    # the send itself): it refuses the second buy too, so it is taken away with the other two
    mp.setattr(order_path, "_gate", lambda gate, action, side, what: None)


def watchdog_cancel_not_carried(mp) -> None:
    """M9 1.6 taken away: a buy the watchdog cancelled counts as cancelled by the venue and is never sent again."""
    mp.setattr(ld.LiveDaily, "_watchdog_cancels", lambda self: set())


def calendar_fallback_regular_close(mp) -> None:
    """#733 taken away (audit 2, 5.3): a calendar read that fails gives the regular 16:00 close, so on an early close
    the window is taken to be 15:50-15:57 ET, after the venue has closed at 13:00. (Before #733 `_close` gave None
    and `policy_for` made 16:00 of it, as here; the read was tried again at the next call.)"""
    def old_close(self, day):
        if day in self._closes:
            return self._closes[day]
        try:
            close = self.session_close(day)
        except Exception:
            return time(16, 0)  # "unreadable: 15:45", the comment said; the code gave 16:00
        self._closes = {day: close or time(16, 0)}
        return self._closes[day]

    mp.setattr(ld.LiveDaily, "_close", old_close)


def lease_blip_drops_the_buy(mp) -> None:
    """#735 taken away (audit 2, 5.8): a failed lease renewal is not tried again before an entry, and a buy the fence
    refused for it counts as refused by the venue: not sent again that day."""
    from kaibot.engine import lease

    mp.setattr(lease, "FENCE_RETRY_WITHIN_S", -1.0)
    mp.setattr(ld, "unproved", lambda reason: False)


def refused_sale_not_sent_again(mp) -> None:
    """#736 taken away (audit 2, 5.9): a sale the venue refused is not sent again that session (the target loop leaves
    out every name with a refused sale of the session, as the send's "refused" set did for sales before #736)."""
    from kaibot.engine.fence import unproved
    from kaibot.engine.orders import St

    real = ld.reconcile_targets

    def planted(om, policy, targets, held, **kw):
        refused = {r.symbol for r in om.orders.values() if r.session == kw.get("session") and r.side == "sell"
                   and r.state is St.REJECTED and not str(r.reason or "").startswith("lost") and not unproved(r.reason)}
        return real(om, policy, [t for t in targets if t.symbol not in refused], held, **kw)

    mp.setattr(ld, "reconcile_targets", planted)


def positions_read_fails_the_minute(mp) -> None:
    """#737 taken away (audit 2, 5.10): on the book loop a failed positions read of the drift check fails the whole
    minute again, so the send waits behind it (the retired intraday path's behaviour, `CONTAIN_DRIFT_READ`)."""
    mp.setattr(Engine, "CONTAIN_DRIFT_READ", False)


def flatten_outside_the_order_manager(mp) -> None:
    """M9 1.8 taken away: a flatten sale goes straight to the broker and is booked only when it fills whole. Since
    M10 1.20 step 4 (#445) the engine has no such sale any more, so the planted bug puts back the deleted one: the
    older direct sale (`kbfl-` client id, `md_exit_intent`, booked by `_sync_md_exits` on a whole fill)."""
    from kaibot.broker.protocol import OrderRequest
    from kaibot.engine.failsafe import clean

    def direct(self, sym, keys, reason, rid):
        coid = f"kbfl-{clean(keys[0][0][0])[:40]}-{clean(sym)[:12]}-{self.now():%Y%m%d%H%M%S}"
        qty = sum(q for _, q in keys)
        self.journal.append("md_exit_intent", {"coid": coid, "run_id": rid, "symbol": sym, "reason": reason,
                                               "keys": [[list(k), q] for k, q in keys], "ts": self.now().isoformat()})
        o = self._order("sell",
                        lambda: order_path.submit(self.broker, OrderRequest(sym, "sell", qty, "market", "day", coid),
                                                  gate=self.trading_state),
                        coid=coid, symbol=sym, strategy=",".join(k[0] for k, _ in keys), qty=qty, reason=reason)
        self._md_exit_sent(o, rid, keys, reason)

    mp.setattr(Engine, "_md_exit_submit", direct)


def held_names_looked_up_in_the_view(mp) -> None:
    """Audit 3, E-2's fix taken away: the rule is given every held name again, also one the evening's view has no
    column for, and its look-up raises (the frozen rule's own, and the scripted rule's since E-2: world.Scripted)."""
    mp.setattr(ld.LiveDaily, "_outside_view", lambda self, rule, held, data: {})


def official_close_never_booked(mp) -> None:
    """Third audit, W-1 / W-5 taken away: the session's close stays what its last minute bars gave (the bar of 15:58,
    of 12:58 on a 13:00 close), as before `Engine._official_closes`."""
    mp.setattr(Engine, "_official_closes", lambda self, now: None)


def official_close_rows_left_behind(mp) -> None:
    """The official close is journalled and its rows never follow (`Engine._official_rows` does nothing): the ledger
    is right, and the replica the dashboard reads still shows the minute bar's figures."""
    mp.setattr(Engine, "_official_rows", lambda self, rid, events=False: 0)


def buys_withheld_to_the_last_session(mp) -> None:
    """Audit 3, T-5's planted bug: a buy is silently not sent on any session but a week's last one (the healed one).
    `md_send` is journalled, nothing is refused or withheld, no error: the buy just does not leave, and the healed
    last session's carry buys the names, so the end state is what the decision wanted. Before invariant 12d no seed
    of 40 noticed (the audit's run)."""
    last = {w.days[3] for w in WEEKS}
    real = ld.reconcile_targets

    def planted(om, policy, targets, held, **kw):
        if str(kw.get("session")) not in last:
            targets = [t for t in targets if not t.shares > held.get(t.key, 0.0)]
        return real(om, policy, targets, held, **kw)

    mp.setattr(ld, "reconcile_targets", planted)


def whole_send_behind_one_stop(mp) -> None:
    """#822 class 1's fix taken away (#910): while any fail-safe stop is still open, every name of the send waits."""
    real = ld.LiveDaily._drop_failsafe_stops

    def planted(self, rule, session):
        stuck = real(self, rule, session)
        return set(self.account.held(rule)) | {"B", "C", "D"} if stuck else stuck

    mp.setattr(ld.LiveDaily, "_drop_failsafe_stops", planted)


def _scale_buys(mp, k: float) -> None:
    """Audit 3, T-7's planted sizing bugs: every buy (and carried buy) of the plan at `k` times the builder's shares,
    at least one share. The plan is journalled with the wrong shares: invariant 5 (no buy beyond the journalled
    target) cannot see it."""
    real = ld.LiveDaily._plan

    def planted(self, r, session, rid):
        p = real(self, r, session, rid)
        if p and p.get("targets"):
            p["targets"] = [[s, max(1, int(q * k)) if purpose in ("buy", "carry") and int(q) > 0 else q, purpose, w]
                            for s, q, purpose, w in p["targets"]]
        return p

    mp.setattr(ld.LiveDaily, "_plan", planted)


def buys_halved(mp) -> None:
    _scale_buys(mp, 0.5)


def buys_tripled(mp) -> None:
    _scale_buys(mp, 3.0)


def one_share_buys(mp) -> None:
    _scale_buys(mp, 1e-9)


# #862 (audit 3, T-11, the real rule): bugs planted in trend_momentum itself (strategies/momentum.py), which decides
# the real-rule big book; invariants 15d-15f judge its decisions from the bars with their own arithmetic
def decides_every_day(mp) -> None:
    """The weekly rhythm lost: the rule decides after every close."""
    mp.setattr(mom.TrendMomentum, "decision_day", lambda self, prev, fill: True)


def resizes_every_week(mp) -> None:
    """The resize rhythm lost: every decision resizes (the pre-registration resizes on even weeks only)."""
    mp.setattr(mom.TrendMomentum, "resize_week", lambda self, fill: True)


def never_resizes(mp) -> None:
    """No resize week at all: a held name keeps its shares whatever its size has become."""
    mp.setattr(mom.TrendMomentum, "resize_week", lambda self, fill: False)


def stock_filters_ignored(mp) -> None:
    """The trend and gap filters lost: a name below its 100-day average or after a >15% day is kept and bought."""
    mp.setattr(mom, "below_average", lambda c, *_: np.zeros(c.shape[1], dtype=bool))
    mp.setattr(mom, "big_move", lambda c, *_: np.zeros(c.shape[1], dtype=bool))


def market_filter_ignored(mp) -> None:
    """The market filter lost: new names are bought while SPY is below its 200-day average."""
    mp.setattr(mom, "market_on", lambda spy, n=200: True)


def carry_top_up_doubled(mp) -> None:
    """Final tests audit, finding 3: a carried buy that tops up a part-filled holding sends twice the missing shares.
    The plan is journalled right (the send's target is the decision's), only the order is too big: before the end
    state compared share counts, a top-up within the largest target ever journalled passed."""
    from dataclasses import replace

    real = ld.reconcile_targets

    def planted(om, policy, targets, held, **kw):
        out = []
        for t in targets:
            have = float(held.get(t.key, 0.0))
            if t.purpose == ld.CARRY and 0.0 < have < t.shares:
                t = replace(t, shares=int(have + 2 * (t.shares - have)))
            out.append(t)
        return real(om, policy, out, held, **kw)

    mp.setattr(ld, "reconcile_targets", planted)


# ---------------------------------------------------------------- one scenario per finding
def unanswered_sale_dropped_at_restart(mp) -> None:
    """Audit 4, T-6 plant 1 (#1214): after the journal fold, a sale's intent that never got the venue's answer (the
    process died between the venue call and the answer) is dropped from the live orders, so the restarted engine
    never looks it up by its client order id: its execution is nobody's, and the next pass may send the sale again
    under a new one. Random kills rarely land between a sale's intent and its answer; this scenario puts one there."""
    from kaibot.engine.orders import St

    init = OrderManager.__init__

    def fold_and_drop(self, *a, **kw):
        init(self, *a, **kw)
        for coid, r in list(self.live.items()):
            if r.state is St.INTENT and r.side == "sell":
                self.live.pop(coid)

    mp.setattr(OrderManager, "__init__", fold_and_drop)


def flatten_one_share_short(mp) -> None:
    """Audit 4, T-6 plant 2 (#1214): each flatten sale is for one share less than the sleeve holds. The engine sells
    the last share itself on a later pass (seed 6: 14 of 15 at 11:27, the last at 12:01), so the end state and 14 (by
    the close plus 30 minutes) are kept; only 14b (one sale per sleeve, flat within minutes) sees it."""
    real = Engine._md_exit_submit

    def short(self, sym, keys, reason, rid):
        return real(self, sym, [(k, q - 1 if q > 1 else q) for k, q in keys], reason, rid)

    mp.setattr(Engine, "_md_exit_submit", short)


FINDINGS: dict[str, tuple] = {
    "slow venue starves the heartbeat": (
        # fourth audit, E-1 (#1196): 4 Dec, 25 orders took 122 s and the watchdog acted against the healthy engine.
        # Here each answer takes 30 s (the adapter's 20 s deadline and a slow lease renewal): the first pass of D1's
        # window sends three buys in 90 s, a minute after the loop's last beat; the watchdog polls every 15 s
        quiet({D1: ("B", "C", "D")}, slow_venue=(30.0,), watchdog=True),
        silent_send, "the send does not beat"),
    "slow venue at the window's end": (
        # fourth audit, E-2 (#1193): the engine is paused until 15:56, its first pass of the window sends the three
        # buys of D1 and each answer takes 30 s (a slow venue): the third would leave at 15:57:07, after the window
        quiet({D1: ("B", "C", "D")}, slow_venue=(30.0,), outages=(Outage(et(D1, "15:45"), 11, kill=False),)),
        one_clock_per_pass, "left outside its window"),
    # name: (the scenario, the planted bug, a word the violation must contain)
    "late start": (
        # the run starts after D0's close: D1 opens without its decision record
        quiet({D1: ("B",)}),
        no_late_decision, "the latest decision wanted ('B',)"),
    "missed window": (
        # the engine dies at 15:40 on the decision's fill session and is back after the close
        quiet({D1: ("B",)}, outages=(Outage(et(D1, "15:40"), 40),)),
        no_late_send, "the latest decision wanted ('B',)"),
    "lost cancel": (
        # the engine is paused at 10:00 on D2 and the watchdog puts an emergency stop on B; D2's decision wants
        # nothing, so the send cancels that stop before it sells B, and the first cancel request is lost. (Until
        # #533 this was a flatten whose buy cancel was lost; "Flatten and stop" now waits for that buy itself:
        # test_flatten_and_stop_waits_for_a_buy_whose_cancel_was_lost.)
        quiet({D1: ("B",), D2: ()}, watchdog=True, outages=(Outage(et(D2, "10:00"), 5, kill=False),),
              forced=(Forced("cancel_lost", "", 1),)),
        cancel_never_sent_again, "the book holds ('B',)"),
    "lost order sent again": (
        # the order is in, its answer is lost, and for a while the venue cannot find it by its client order id
        # (the open-orders list has it: the read M9 1.11 added)
        quiet({D1: ("B",)}, heal=D2,
              forced=(Forced("submit_timeout_accepted", "|B|buy"), Forced("lookup_lag", "|B|buy", 12),
                      Forced("hold", "|B|buy", 4))),
        lost_without_evidence, "are not the venue's"),
    "double buy": (
        # yesterday's buy filled, its activity arrives a day late, and today's decision wants the name again
        quiet({D1: ("B",), D2: ("B", "C")}, forced=(Forced("fill_dropped", "|B|buy", 1500),)),
        unbooked_fill_of_today_only, "beyond the target"),
    "watchdog cancel carry": (
        # the engine sleeps through the window right after the send; the watchdog cancels the slow buy
        quiet({D1: ("B",)}, watchdog=True, heal=D2, forced=(Forced("hold", "|B|buy", "never"),),
              outages=(Outage(et(D1, "15:51"), 12, kill=False),)),
        watchdog_cancel_not_carried, "the latest decision wanted ('B',)"),
    "calendar unreadable on an early close": (
        # audit 2, 5.16 / 5.3: Fri 27 Nov 2026 closes at 13:00; the broker's calendar goes down right after the
        # session's start has read it (09:31 ET) until 16:30, so the daily path's read of the day's close fails and
        # the close comes from the engine's local table (#733). The decision of 25 Nov wants C as well
        quiet_in(THANKSGIVING_NO_CALENDAR, {"2026-11-25": ("B",), "2026-11-27": ("B", "C")}),
        calendar_fallback_regular_close, "was not sent in its window"),
    "renamed holding on a decision evening": (
        # audit 3, E-2: B is bought on D1 and Alpaca renames it to BN before D2's open (`ca_rename`; the ledger adopts
        # the change, the daily store keeps the old ticker). D2 is no decision's fill session, so nothing sells BN
        # there, and D2's evening decides for D3 with BN in the book: the decision used to raise KeyError('BN')
        quiet_in(SUMMER, {D1: ("B",), D3: ("C",)}, forced=(Forced("ca_rename", f"B|{D2}", "BN"),)),
        held_names_looked_up_in_the_view, "the latest decision wanted ('C',)"),
    "close booked at the last minute bar": (
        # third audit, W-1 / W-5: Thanksgiving week on the live process's engine (25 Nov, the 13:00 close of 27 Nov,
        # 30 Nov), B held from the first session on. Every close must end official (invariant 13)
        quiet_in(THANKSGIVING, {"2026-11-25": ("B",), "2026-11-27": ("B",), "2026-11-30": ("B",)}),
        official_close_never_booked, "are still provisional"),
    "official close not in the replica's rows": (
        quiet_in(THANKSGIVING, {"2026-11-25": ("B",), "2026-11-27": ("B",), "2026-11-30": ("B",)}),
        official_close_rows_left_behind, "the replica's SPY return of"),
    "buy withheld to the last session": (
        # audit 3, T-5 (#860): a quiet buy of B decided for D1; the plant keeps it from the venue until the last session
        quiet({D1: ("B",)}),
        buys_withheld_to_the_last_session, "invariant 12d: the due buy of"),
    "carry top-up doubled": (
        # final tests audit, finding 3: D1's buy of B fills half (the rest expires at the close); D2 carries the
        # missing half, and the plant sends twice that
        quiet({D1: ("B",)}, forced=(Forced("partial_fill", f"-B-{D1.replace('-', '')}-buy-", 0.5),)),
        carry_top_up_doubled, "shares of B; the latest journalled targets want"),
    "flatten partial fill": (
        # the owner flattens on D2; half of the sale fills, the rest never does that day
        quiet({D1: ("B",)}, flatten=et(D2, "11:00"), forced=(Forced("partial_fill", "|B|sell", 0.5),)),
        flatten_outside_the_order_manager, "the ledger's shares"),
    "sale unanswered at a kill": (
        # audit 4, T-6 plant 1 (#1214): D2's decision sells B; the engine is killed right after the venue took the
        # sale and before its answer is journalled (the effects counted from 15:49: md_send, om_intent, the venue's
        # submit), back 5 minutes later. The restarted engine must find the sale by its client order id and book it
        quiet({D1: ("B",), D2: ()}, outages=(Outage(et(D2, "15:49"), 5, effects=3, orders_only=True, after=True),)),
        unanswered_sale_dropped_at_restart, "executions are not booked"),
    "flatten one share short": (
        # audit 4, T-6 plant 2 (#1214): B (23 shares) bought on D1; the owner presses Flatten and stop at 11:00 on D2,
        # a quiet session: one sale of all 23 must go out and fill within minutes
        quiet({D1: ("B",)}, flatten=et(D2, "11:00")),
        flatten_one_share_short, "invariant 14b"),
}
