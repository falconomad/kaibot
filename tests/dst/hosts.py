"""Two engine hosts on one paper account in the DST world (M20 9.6, #730; seeded mode: audit 4, T-7, #1215).

`TwoHosts` is the simulation with a Mac and a VM: each host has its own data folder (the VM's journal is a copy of the
Mac's, as docs/ops/cloud_move.md moves it), its own lease holder id, its own machine (`lease.machine_key`) and its own
order fence (`engine/fence.FencedBroker`) over the one venue. Every venue write is attributed to the host that made
it. tests/dst/test_dst_two_hosts.py runs its three scripted scenarios (the stall, the clean cut-over, the roll-back);
tests/dst/test_dst_two_host_seeds.py runs the seeded mode (`two_host_scenario`, `run_two_host_seed`).
"""

from __future__ import annotations

import contextlib
import random
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from world import World

from kaibot.engine.__main__ import EXIT_JOURNAL
from kaibot.engine.fence import FencedBroker
from kaibot.engine.journal import BootstrapError, IdentityError
from kaibot.engine.lease import EXIT_LEASE, LeaseError, LeaseLost

# what one engine process keeps of its own (World's attributes for "the" engine); the rest is the world's
SLOT = ("eng", "rep", "lease", "gaps", "beat", "_stop", "down_until", "asleep_until", "jpath", "broker", "_down_for",
        "host")
WRITES = ("submit", "replace", "cancel", "close_position")


class Wire:
    """The venue as one host reaches it: every write is recorded with the host's name, then passed on."""

    wraps_broker = "inner"  # #1907: engine/profile_limits.broker_is_paper judges the broker inside

    def __init__(self, inner, name: str, world: TwoHosts) -> None:
        self.inner, self.name, self.world = inner, name, world

    def __getattr__(self, attr: str):
        if attr.startswith("__"):
            raise AttributeError(attr)
        got = getattr(self.inner, attr)
        if attr in WRITES:
            def write(*a, **kw):
                self.world.wrote(self.name, attr, a)
                return got(*a, **kw)
            return write
        return got


class Host:
    def __init__(self, name: str, state: dict, enabled: bool = True) -> None:
        self.name, self.state, self.enabled = name, state, enabled
        self.refused: list[tuple[datetime, int, str]] = []  # (when, exit code, exception) of every refused start
        self.lost: list[datetime] = []  # when its lease was found lost (LeaseLost, exit 3)
        self.ups: list[datetime] = []  # successful starts


class TwoHosts(World):
    """The simulation with a Mac and a VM. `events`: [(when, fn(world))], the owner's steps, run before the pass at
    or after their time."""

    def __init__(self, scenario, events, root: Path | None = None) -> None:
        super().__init__(scenario, root)
        faulty = self.broker.inner  # World wraps the FaultyBroker in one FencedBroker
        self.writes: list[tuple[datetime, str, str, str | None]] = []  # (when, host, call, lease holder then)
        mac = {k: getattr(self, k, None) for k in SLOT}
        mac.update(broker=FencedBroker(Wire(faulty, "mac", self)), host=("kaibot-mac", "H-mac", "UUID-MAC"),
                   jpath=self.root / "mac" / "journal.sqlite")
        vm = {**dict.fromkeys(SLOT), "broker": FencedBroker(Wire(faulty, "vm", self)),
              "host": ("kaibot-engine-vm", "H-vm", "GCE-VM-ID"), "jpath": self.root / "vm" / "journal.sqlite"}
        for st in (mac, vm):
            st["jpath"].parent.mkdir(parents=True, exist_ok=True)
        self.mac, self.vm = Host("mac", mac), Host("vm", vm, enabled=False)
        self.hosts = (self.mac, self.vm)
        self.cur: Host | None = None
        self.events = sorted(events, key=lambda e: e[0])
        self.seat(self.mac)

    # ---------------------------------------------------------------- one process at a time in World's seat
    def seat(self, h: Host) -> None:
        for k in SLOT:
            setattr(self, k, h.state[k])
        self.cur = h

    def unseat(self, h: Host) -> None:
        for k in SLOT:
            h.state[k] = getattr(self, k, None)

    @contextlib.contextmanager
    def as_host(self, h: Host):
        self.seat(h)
        try:
            yield
        finally:
            self.unseat(h)

    def wrote(self, host: str, call: str, args) -> None:
        row = self.replica.lease or {}
        what = getattr(args[0], "client_order_id", None) if args else None
        self.writes.append((self.clock(), host, f"{call} {what or (args[0] if args else '')}", row.get("holder")))

    # ---------------------------------------------------------------- the loop: both machines, one after the other
    def one_pass(self) -> None:
        while self.events and self.events[0][0] <= self.clock():
            when, fn = self.events.pop(0)
            fn(self)
            self.say(f"owner: {fn.__name__}")
        self.renew_between()
        for h in self.hosts:
            if h.enabled:
                with self.as_host(h):
                    super().one_pass()

    def beat_alive(self) -> None:
        for h in self.hosts:
            if h.enabled:
                with self.as_host(h):
                    super().beat_alive()

    def renew_between(self) -> None:
        """A running engine renews its lease every 10 s (its heartbeat), also between the world's passes, which are
        minutes apart outside the send window. With one engine that gap does not matter; with two, a lease left to
        expire between passes would hand the account to the other host, which the real loop never does. So every
        live, awake engine renews first, as its heartbeat thread would have (a renewal that finds the lease gone
        marks it lost; that engine's pass then stops on it)."""
        for h in self.hosts:
            st = h.state
            if h.enabled and st["eng"] is not None and st["lease"] is not None and st["asleep_until"] is None:
                with contextlib.suppress(LeaseLost):
                    st["lease"].renew(force=True)

    def boot(self) -> None:
        h = self.cur
        try:
            super().boot()
        except (LeaseError, IdentityError, BootstrapError) as e:
            # engine/__main__ start_with_lease: no lease -> exit 3; a stale or restored journal -> exit 4
            code = EXIT_JOURNAL if isinstance(e, (IdentityError, BootstrapError)) else EXIT_LEASE
            h.refused.append((self.clock(), code, type(e).__name__))
            self.down_until = self.clock() + timedelta(minutes=1)  # launchd / systemd: again a minute later
            raise
        h.ups.append(self.clock())

    def _start_live(self, eng) -> None:
        """World's start plus what engine/__main__.start_with_lease does between the lease and the start-up: the
        journal must be the newest one Supabase has seen (`verify_identity`), else the lease is given back and the
        process exits with code 4. A journal copied to the other host and run there makes the original stale."""
        real = eng.startup

        def startup():
            try:
                eng.store.bootstrap(eng.process)
                eng.store.verify_identity(eng.process)
            except (BootstrapError, IdentityError):
                eng.lease.release()
                raise
            real()

        eng.startup = startup
        try:
            super()._start_live(eng)
        finally:
            eng.startup = real

    def die(self, why: str) -> None:
        if why.startswith(LeaseLost.__name__):
            self.cur.lost.append(self.clock())
        super().die(why)

    def run(self):
        try:
            return super().run()
        finally:
            for h in self.hosts:  # World.run closes only the engine in its seat
                eng = h.state.get("eng")
                if eng is not None:
                    with contextlib.suppress(Exception):
                        eng.journal.close()

    # ---------------------------------------------------------------- the owner's steps
    def copy_journal(self, back: bool = False) -> None:
        """The data folder moved to the VM (`back`: to the Mac, the roll-back): its journal (sqlite's online
        backup), never the holder file (`engine_holder_id` stays on its machine, docs/ops/cloud_move.md)."""
        src, dst = self.mac.state["jpath"], self.vm.state["jpath"]
        if back:
            src, dst = dst, src
        with contextlib.closing(sqlite3.connect(src)) as a, contextlib.closing(sqlite3.connect(dst)) as b:
            a.backup(b)


def start_vm(w: TwoHosts) -> None:
    if not getattr(w, "copied", False):  # the seeded mode's one cut-over may have come first (`_freeze_holder`)
        w.copy_journal()
    w.vm.enabled = True


def freeze_mac(w: TwoHosts, until: datetime) -> None:
    w.mac.state["asleep_until"] = until


def stop_mac_cleanly(w: TwoHosts, back: datetime) -> None:
    """`scripts/service.sh stop` on the Mac: the engine gives the lease back (engine/__main__.main's end) and
    stops; its launcher stays unloaded until `back` (here: the owner forgot to unload it, a reboot loads it)."""
    st = w.mac.state
    if st["lease"] is not None:
        st["lease"].release()
    with w.as_host(w.mac):
        w.die("clean stop (service.sh stop)")
        w.down_until = back


def _writes_by(w: TwoHosts, host: str) -> list:
    return [x for x in w.writes if x[1] == host]


def _check_one_sender(w: TwoHosts) -> list[str]:
    bad = []
    holder = {"mac": "H-mac", "vm": "H-vm"}
    for t, host, what, named in w.writes:
        if named != holder[host]:
            bad.append(f"{host} wrote {what} at {t} while the lease named {named!r}")
    coids = [str(o.get("client_order_id") or "") for o in w.sim.orders.values()]
    dup = sorted({c for c in coids if c and coids.count(c) > 1})
    if dup:
        bad.append(f"client order ids at the venue twice: {dup}")
    return bad


def _codes(h: Host, since: datetime, until: datetime | None = None) -> set[tuple[int, str]]:
    return {(c, e) for t, c, e in h.refused if t >= since and (until is None or t < until)}


# ---------------------------------------------------------------- the seeded mode (audit 4, T-7, #1215)
# Until now three scripted scenarios and two plants were all the search behind two hosts. A seed now draws: when the
# VM is started beside the Mac (both alive from then on: the one without the lease is refused at every start), pauses
# of the lease holder past the lease's TTL (with or without the owner copying its journal to the other host meanwhile:
# a cut-over, or a takeover that finds a stale journal and gives the lease back), partitions in which one host cannot
# reach Supabase and the other can, and the watchdog (one, on the Mac), which acts on a stale heartbeat whoever holds
# the lease. Everything else is the seed's own scenario in a week of the live process (lease and all), without its
# kills and Mac sleeps (the hosts' own pauses stand in for them). Its own stream: the seed's other draws do not move.
TWO_HOST_WEEKS = ("thanksgiving", "march_gap", "october_gap", "christmas", "new_year")
FREEZE_MINUTES = (2, 4, 10, 30, 120)  # each past the lease's TTL (90 s)
CUT_MINUTES = (1, 3, 10, 40)


@dataclass(frozen=True)
class TwoHostPlan:
    vm_start: datetime
    freezes: tuple = ()  # (when, minutes, copy): the lease holder sleeps; `copy`: its journal goes to the other host
    cuts: tuple = ()  # (host, from, until): that host's calls to Supabase fail (the other host's do not)


def two_host_scenario(seed: int):
    """The seed's scenario for two hosts and the owner's plan (`TwoHostPlan`), from their own stream."""
    from world import WEEKS, Scenario, et, session_open

    r = random.Random(f"kaibot-dst-two-hosts-{seed}")
    name = r.choice(TWO_HOST_WEEKS)
    week = next(w for w in WEEKS if w.name == name)
    base = Scenario.from_seed(seed, week=week)
    d0, d1, d2, _ = week.evenings

    def moment(day: str) -> datetime:
        if r.random() < 0.6:  # in the session, the send window included
            k = r.randrange(10, week.minutes(day) - 2)
            return session_open(day) + timedelta(minutes=k, seconds=r.randrange(60))
        return et(day, week.close(day)) + timedelta(minutes=r.randrange(5, 300))

    vm_start = r.choice((et(d0, week.close(d0)) + timedelta(minutes=70), session_open(d1) + timedelta(minutes=30),
                         et(d1, week.close(d1)) - timedelta(minutes=25), session_open(d2) + timedelta(minutes=15)))
    freezes = tuple(sorted((moment(r.choice((d1, d2))), r.choice(FREEZE_MINUTES), r.random() < 0.5)
                           for _ in range(r.choice((1, 1, 2)))))
    cuts = []
    for _ in range(r.choice((0, 1, 1, 2))):
        a = moment(r.choice((d1, d2)))
        cuts.append((r.choice(("mac", "vm")), a, a + timedelta(minutes=r.choice(CUT_MINUTES))))
    scenario = replace(base, outages=(), lease=True, watchdog=r.random() < 0.6)
    return scenario, TwoHostPlan(vm_start, freezes, tuple(sorted(cuts, key=lambda c: c[1])))


class Cut:
    """One host's road to Supabase: every call fails while that host is cut off (the other host's road is open). The
    failure is noted in the shared store's log as the host's network being down (`network_down`), so the checks that
    excuse an unreachable Supabase excuse it."""

    def __init__(self, inner, name: str, world: TwoHostSeeds) -> None:
        self.inner, self.name, self.world = inner, name, world

    def __getattr__(self, attr: str):
        if attr.startswith("__"):
            raise AttributeError(attr)
        got = getattr(self.inner, attr)
        if not callable(got):
            return got

        def call(*a, **kw):
            if self.world.cut_off(self.name):
                from kaibot.broker.faulty import _minute
                from kaibot.engine.store import StoreError

                self.inner.log.append((_minute(self.world.clock()), "network_down", f"partition {self.name} {attr}"))
                raise StoreError(f"faulty: {self.name} cannot reach Supabase (a partition the other host does not see)")
            return got(*a, **kw)
        return call


class TwoHostSeeds(TwoHosts):
    """The seeded mode: `TwoHosts` with the plan's events, pauses and partitions. After the run, the one-sender check
    (`_check_one_sender`) is part of the violations."""

    def __init__(self, scenario, plan: TwoHostPlan, root: Path | None = None) -> None:
        events = [(plan.vm_start, start_vm)]
        for when, minutes, copy in plan.freezes:
            def holder_freezes(w, minutes=minutes, copy=copy):
                _freeze_holder(w, minutes, copy)
            events.append((when, holder_freezes))
        super().__init__(scenario, events, root)
        self.plan = plan
        self.copied = False
        judge = self.check.at_quiescence

        def at_quiescence():  # judged on the engine the checker follows (the last one started), in its own seat
            h = next((h for h in self.hosts if h.state["eng"] is not None and h.state["eng"] is self.check.eng), None)
            if h is None:
                return judge()
            with self.as_host(h):
                return judge()

        self.check.at_quiescence = at_quiescence
        self.cuts = {"mac": Cut(self.remote, "mac", self), "vm": Cut(self.remote, "vm", self)}

    def cut_off(self, host: str) -> bool:
        now = self.clock()
        return any(h == host and a <= now < b for h, a, b in self.plan.cuts)

    def holder(self) -> Host | None:
        named = (self.replica.lease or {}).get("holder")
        return next((h for h in self.hosts if h.state["host"][1] == named), None)

    def boot(self) -> None:
        shared, self.remote = self.remote, self.cuts[self.cur.name]  # the process's store, lease and replicator
        try:
            super().boot()
        finally:
            self.remote = shared

    def beat_alive(self) -> None:
        for h in self.hosts:
            if h.enabled and not self.cut_off(h.name):  # a partitioned host's beat does not reach Supabase
                with self.as_host(h):
                    World.beat_alive(self)

    def renew_between(self) -> None:
        for h in self.hosts:
            st = h.state
            if h.enabled and st["eng"] is not None and st["lease"] is not None and st["asleep_until"] is None \
                    and not self.cut_off(h.name):
                with contextlib.suppress(Exception):
                    st["lease"].renew(force=True)

    def copy_from(self, src: Host, dst: Host) -> None:
        with contextlib.closing(sqlite3.connect(src.state["jpath"])) as a, \
                contextlib.closing(sqlite3.connect(dst.state["jpath"])) as b:
            a.backup(b)

    def run(self):
        res = super().run()
        for v in _check_one_sender(self):
            self.violations.append(f"two hosts: {v}")
        return res


def _freeze_holder(w: TwoHostSeeds, minutes: int, copy: bool) -> None:
    """The lease holder's process stops for `minutes` (past the TTL); with `copy`, the owner copies its journal to the
    other host a second later (the stall's cut-over), else the other host's journal is the one it had."""
    h = w.holder()
    if h is None or h.state["eng"] is None or h.state["asleep_until"] is not None:
        w.say("owner: nothing to freeze (no live lease holder)")
        return
    now = w.clock()
    until = now + timedelta(minutes=minutes)
    h.state["asleep_until"] = until
    w.disturbed.append((now, until))
    w.say(f"{h.name} freezes for {minutes} min" + (", its journal copied to the other host" if copy and not w.copied
                                                  else ""))
    if copy and not w.copied:  # one cut-over, as the runbook moves the data folder once (a second copy the other
        # way while the first host still runs would make two journals of one id and epoch, which no start can tell
        # apart: that is the roll-back's own scenario, with the VM stopped first, test_dst_two_hosts.py)
        other = w.vm if h is w.mac else w.mac
        w.copy_from(h, other)
        w.copied = True
        other.enabled = True


def run_two_host_seed(seed: int, root: Path | None = None) -> tuple[TwoHostSeeds, object]:
    scenario, plan = two_host_scenario(seed)
    w = TwoHostSeeds(scenario, plan, root)
    return w, w.run()
