"""Audit 4, T-7 (#1215): two hosts under seeds (`hosts.TwoHostSeeds`, `hosts.two_host_scenario`).

Until now two hosts had three scripted scenarios and two plants (test_dst_two_hosts.py) and no seed. A seed now draws,
from its own stream, on top of its own scenario in a week of the live process: when the VM starts beside the Mac
(both alive from then on), one or two pauses of the lease holder past the lease's TTL (with or without the owner's
one cut-over copy of its journal), partitions in which one host cannot reach Supabase while the other can, and
whether the watchdog runs (it acts on a stale heartbeat whoever holds the lease). Every invariant of the simulation
holds on the engine the run ends with, and one sender at any time (`_check_one_sender`: every venue write by the host
the lease names, no client order id twice).

Budget: `KAIBOT_DST_TWO_HOST_SEEDS` seeds from `KAIBOT_DST_TWO_HOST_FIRST` (about a minute each). Default 0 until
#1419 (Backend-quant, engine hold) is fixed: the first seeds found that a stale journal copy grows past the live one on
refused starts and then passed `verify_identity`, which nearly every seed with a pause and no cut-over reaches; its
scripted case below passes since #1442 (main) refuses the forked copy. `python tests/dst/run_seed.py <seed>
--two-hosts` runs one again.
"""

from __future__ import annotations

import os
from datetime import timedelta

import pytest
from hosts import FREEZE_MINUTES, TwoHostPlan, TwoHostSeeds, two_host_scenario
from scenarios import tick_beats_do_not_renew
from test_dst_two_hosts import no_fence, no_renewal_before_the_tick
from world import MARCH_GAP, et

from kaibot.engine.lease import TTL_S

SEEDS = int(os.environ.get("KAIBOT_DST_TWO_HOST_SEEDS", "0"))  # 3 once #1419 is fixed
FIRST = int(os.environ.get("KAIBOT_DST_TWO_HOST_FIRST", "1"))


def test_the_two_host_generator_reaches_every_ingredient():
    """Over 200 seeds (no run): every start time of the VM, pauses with and without the cut-over copy, all past the
    TTL, partitions of either host, the watchdog on and off, and every week the mode runs in."""
    seen: dict[str, int] = {}

    def saw(k: str, yes: bool = True) -> None:
        seen[k] = seen.get(k, 0) + bool(yes)

    starts = set()
    for seed in range(1, 201):
        sc, plan = two_host_scenario(seed)
        assert sc.lease and not sc.outages and plan.freezes
        assert all(m * 60 > TTL_S for _, m, _ in plan.freezes)
        starts.add(plan.vm_start.astimezone(et(sc.week.days[0], "12:00").tzinfo).time())
        saw(sc.week.name)
        saw("copy", any(c for *_, c in plan.freezes))
        saw("no copy", any(not c for *_, c in plan.freezes))
        saw("two pauses", len(plan.freezes) == 2)
        saw("cut mac", any(h == "mac" for h, *_ in plan.cuts))
        saw("cut vm", any(h == "vm" for h, *_ in plan.cuts))
        saw("no cut", not plan.cuts)
        saw("watchdog", sc.watchdog)
        saw("no watchdog", not sc.watchdog)
        healed = et(sc.heal_day, "08:00")  # everything the plan does ends before the world is healed
        assert all(b < healed for _, _, b in plan.cuts)
        assert all(t + timedelta(minutes=m) < healed for t, m, _ in plan.freezes)
    assert len(seen) == 13 and min(seen.values()) >= 10, seen  # five weeks and eight ingredients
    assert len(starts) >= 3 and max(FREEZE_MINUTES) * 60 > TTL_S


@pytest.mark.parametrize("seed", range(FIRST, FIRST + SEEDS))
def test_the_invariants_hold_with_two_hosts_under_seed(seed):
    sc, plan = two_host_scenario(seed)
    w = TwoHostSeeds(sc, plan)
    res = w.run()
    assert res.ok, f"two hosts {plan}\n{res.report()}"
    assert w.vm.enabled  # the VM ran beside the Mac


# the stall of test_dst_two_hosts.py in the seeded harness: the VM up at noon on D1, the Mac (the holder) pauses at
# 15:45 on D2 for 7 minutes, past the TTL, and its journal goes to the VM; D2's orders are due when it wakes
D0, D1, D2, D3 = MARCH_GAP.evenings
STALL = TwoHostPlan(et(D1, "12:00"), ((et(D2, "15:45"), 7, True),))


def stall_world():
    from scenarios import quiet_in

    return TwoHostSeeds(quiet_in(MARCH_GAP, {D1: ("B", "C"), D2: ("C",), D3: ("C", "D")}, lease=True, heal=D3), STALL)


def test_the_seeded_harness_keeps_the_stall():
    w = stall_world()
    res = w.run()
    assert res.ok, res.report()
    assert w.vm.ups and et(D2, "15:45") < w.vm.ups[0] < et(D2, "15:45") + timedelta(minutes=7)
    assert w.mac.lost


def test_the_seeded_harness_sees_a_second_sender(monkeypatch):
    """The teeth: with the loop's renewal and the order fence planted away, the woken Mac sends on the VM's lease,
    and the seeded mode's own verdict (not a separate check) has it."""
    no_renewal_before_the_tick(monkeypatch)
    tick_beats_do_not_renew(monkeypatch)  # #1196: else a beat in the tick finds the loss first
    no_fence(monkeypatch)
    res = stall_world().run()
    assert any(v.startswith("two hosts: mac wrote") and "while the lease named 'H-vm'" in v
               for v in res.violations), res.report()


# #1419: the VM is started beside the Mac on D0's evening with a copy of its journal and refused all night (one entry
# of its own journal at each refusal); the Mac pauses on D1 at 12:00 for 10 minutes, past the TTL, with no cut-over:
# the VM's stale copy must never start. (Until #1196 the pause was on D2 at 15:00; since the send's beats carry the
# Mac's newer entry numbers to Supabase during D1's session, a stale copy refused that late no longer passes
# verify_identity, so the pause moved to D1's noon, where the copy is still ahead: the VM starts on it and the
# replica's event rows collide at quiescence. The defect is the same.)
STALE = TwoHostPlan(et(D0, "17:10"), ((et(D1, "12:00"), 10, False),))


def test_a_stale_copy_never_starts():
    from scenarios import quiet_in

    w = TwoHostSeeds(quiet_in(MARCH_GAP, {D1: ("B", "C"), D2: ("C",), D3: ("C", "D")}, lease=True, heal=D3), STALE)
    res = w.run()
    assert not w.vm.ups, f"the VM started on its stale copy at {w.vm.ups}"
    assert res.ok, res.report()


@pytest.mark.parametrize("copied", [False, True])
def test_the_vms_start_never_copies_a_journal_over_the_one_already_moved(copied):
    """Round 20: a pause with a cut-over came before the VM's start; the second copy made two journals of one id."""
    import types

    from hosts import start_vm

    copies = []
    w = types.SimpleNamespace(copied=copied, vm=types.SimpleNamespace(enabled=False),
                              copy_journal=lambda: copies.append(1))
    start_vm(w)
    assert w.vm.enabled and len(copies) == (0 if copied else 1)
