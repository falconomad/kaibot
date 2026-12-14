"""M20 9.6 (#730): two hosts, one lease. The Mac and the cloud VM both run an engine on one paper account, side by
side, as they will during the January cut-over (docs/ops/cloud_move.md); only the one the lease names may send.

The deterministic simulation's own world (tests/dst/world.py: the same venue, the same Supabase, the same clock),
with two engine processes instead of one (`hosts.TwoHosts`; the seeded mode: tests/dst/test_dst_two_host_seeds.py).
Each host has its own data folder (the VM's journal is a copy of the
Mac's, as the runbook moves it), its own lease holder id, its own machine (`lease.machine_key`) and its own order
fence (`engine/fence.FencedBroker`) over the one venue. Every venue write is attributed to the host that made it.

    two_hosts_stall   the VM is started at noon on D1 while the Mac runs: every start of it is refused (LeaseHeld,
                      exit 3) and it sends nothing. On D2 the Mac freezes at 15:45 ET, inside the minutes before the
                      send window; the owner copies its journal to the VM; the VM takes the lease once it has
                      expired and sends D2's orders in the window. The Mac wakes at 15:52 with the same orders due:
                      its fence finds the lease gone, nothing reaches the venue, it stops (LeaseLost, exit 3) and
                      every later start is refused (LeaseHeld, exit 3).
    two_hosts_clean   the runbook's cut-over: the Mac stops cleanly after D2's close (the lease is given back), the
                      journal is copied, the VM starts and takes the lease; the Mac's launcher comes back the next
                      morning (the owner forgot to unload it): every start is refused and it sends nothing.
    the roll-back     the VM is stopped cleanly; the Mac's launcher is still loaded with its old journal: the lease
                      is free, but its journal is stale (engine/__main__.start_with_lease: `verify_identity`), so every
                      start gives the lease back and exits 4, until the VM's journal is copied back.

Two planted bugs show the scenario reaches the fence: with the loop's renewal before the tick taken away, the woken
Mac goes to its due sale and the fence alone refuses it; with the fence taken away too, the sale reaches the venue
on the VM's lease and the one-sender check fails.

The world's passes are minutes apart outside the send window; a running engine renews every 10 s. With two hosts that
gap would let a live lease expire between passes, so every live, awake engine renews first at each pass
(`TwoHosts.renew_between`), as its heartbeat would have.

What must hold, besides every invariant of the simulation (checked on the engine that holds the lease):
    - every venue write is made by the host the lease row names at that moment (one sender at any time);
    - the VM writes nothing before it took the lease, the Mac nothing after it lost it;
    - every refused start is the lease's (exit 3), and none of them writes to the venue;
    - no decision is sent twice (one working order per decision; the client order ids of the venue are unique).
"""

from __future__ import annotations

from datetime import timedelta

from hosts import TwoHosts, _check_one_sender, _codes, _writes_by, freeze_mac, start_vm, stop_mac_cleanly
from scenarios import quiet_in, tick_beats_do_not_renew
from world import MARCH_GAP, et

from kaibot.engine.__main__ import EXIT_JOURNAL
from kaibot.engine.lease import EXIT_LEASE

D0, D1, D2, D3 = MARCH_GAP.evenings
# D2 sells B: a sale is an order the engine sends with its lease unverified (a reduction goes out in a Supabase
# outage, docs/ops/failsafe.md), so the woken Mac of two_hosts_stall reaches the venue's door with it; only the fence
# (a renewal with its tenure's epoch) can stop it there
PLAN = {D1: ("B", "C"), D2: ("C",), D3: ("C", "D")}


FREEZE, WAKE = et(D2, "15:45"), et(D2, "15:52")


def stall(tmp_path) -> tuple[TwoHosts, object]:
    """two_hosts_stall (the module's docstring)."""
    freeze, wake = FREEZE, WAKE

    def mac_freezes(w):
        freeze_mac(w, wake)

    def owner_copies_the_journal(w):  # the Mac writes nothing while it is frozen
        w.copy_journal()

    events = [(et(D1, "12:00"), start_vm), (freeze, mac_freezes),
              (freeze + timedelta(seconds=1), owner_copies_the_journal)]
    w = TwoHosts(quiet_in(MARCH_GAP, PLAN, lease=True, heal=D3), events, tmp_path)
    return w, w.run()


def no_renewal_before_the_tick(mp) -> None:
    """Planted: the loop no longer proves the lease before a tick (engine/__main__.before_tick's renewal), so the
    woken Mac goes straight to its due orders: only the order fence stands between it and the venue."""
    from kaibot.engine import __main__ as main

    real = main.before_tick

    def before_tick(eng, lease, *a, **kw):
        renew = lease.renew
        lease.renew = lambda force=False: lease.ok
        try:
            return real(eng, lease, *a, **kw)
        finally:
            lease.renew = renew

    mp.setattr(main, "before_tick", before_tick)


def no_fence(mp) -> None:
    """Planted: the order fence trusts the engine's own view of its lease (no renewal with the epoch per order)."""
    from kaibot.engine.lease import EngineLease

    mp.setattr(EngineLease, "fence", lambda self, reducing: None)


def test_two_hosts_one_lease_the_mac_stalls_and_the_vm_takes_over(tmp_path):
    freeze, wake = FREEZE, WAKE
    w, res = stall(tmp_path)
    assert not res.violations, res.violations
    assert not _check_one_sender(w), _check_one_sender(w)
    took = w.vm.ups[0]  # the VM's first successful start: it took the lease
    assert freeze < took < wake
    # side by side from D1 noon: the VM was refused (LeaseHeld, exit 3) at every try before the freeze, sent nothing
    before = [r for r in w.vm.refused if r[0] < freeze]
    assert len(before) > 10 and _codes(w.vm, et(D1, "12:00"), freeze) == {(EXIT_LEASE, "LeaseHeld")}
    assert all(t >= took for t, *_ in _writes_by(w, "vm"))
    assert any(t < freeze for t, *_ in _writes_by(w, "mac")), "the Mac traded D1 itself"
    # the Mac woke with D2's orders due and sent none of them: its fence found the lease gone; it stopped (exit 3)
    assert not [x for x in _writes_by(w, "mac") if x[0] >= freeze]
    assert w.mac.lost and w.mac.lost[0] >= wake
    assert len([r for r in w.mac.refused if r[0] > w.mac.lost[0]]) > 10
    assert _codes(w.mac, w.mac.lost[0]) == {(EXIT_LEASE, "LeaseHeld")}
    assert not [u for u in w.mac.ups if u > freeze], "the Mac started again while the VM held the lease"
    # D2's decision went out once, from the VM, in its window
    d2 = D2.replace("-", "")
    sent = [x for x in _writes_by(w, "vm") if x[2].startswith("submit kb") and f"-{d2}-" in x[2]]
    assert sent and all(et(D2, "15:50") <= t < et(D2, "16:00") for t, *_ in sent)
    assert (w.replica.lease or {}).get("holder") == "H-vm"


def test_two_hosts_the_fence_alone_stops_the_woken_mac(tmp_path, monkeypatch):
    """Without the loop's renewal before the tick (and the beats' inside the tick, #1196), the woken Mac reaches its due
    orders of D2: the fence renews with its tenure's epoch, finds the lease gone and sends nothing (the order is
    refused locally, the Mac stops)."""
    no_renewal_before_the_tick(monkeypatch)
    tick_beats_do_not_renew(monkeypatch)  # #1196: the tick's beats renew too; the fence must be alone
    w, res = stall(tmp_path)
    assert not _check_one_sender(w), _check_one_sender(w)
    assert w.mac.state["broker"].refused >= 1  # its due sale of B, refused at the fence
    assert not [x for x in _writes_by(w, "mac") if x[0] >= FREEZE]
    assert w.mac.lost and w.mac.lost[0] >= WAKE


def test_two_hosts_without_the_fence_the_mac_sends_and_the_scenario_sees_it(tmp_path, monkeypatch):
    """The scenario's power: with the loop's renewals (before the tick, and the beats' inside it since #1196) and
    the fence planted away, the woken Mac sends D2's
    orders on a lease the VM holds, and the one-sender check finds it."""
    no_renewal_before_the_tick(monkeypatch)
    tick_beats_do_not_renew(monkeypatch)  # #1196: else a beat in the tick finds the loss first
    no_fence(monkeypatch)
    w, _ = stall(tmp_path)
    late = [x for x in _writes_by(w, "mac") if x[0] >= FREEZE]
    assert late, "the planted Mac sent nothing: the scenario does not reach the fence"
    assert any("while the lease named 'H-vm'" in b for b in _check_one_sender(w))


def test_two_hosts_one_lease_the_runbooks_clean_cutover(tmp_path):
    stop = et(D2, "18:00")
    back = et(D3, "09:00")

    def stop_mac(w):
        stop_mac_cleanly(w, back)

    events = [(stop, stop_mac), (stop + timedelta(minutes=2), start_vm)]
    w = TwoHosts(quiet_in(MARCH_GAP, PLAN, lease=True, heal=D3), events, tmp_path)
    res = w.run()

    assert not res.violations, res.violations
    assert not _check_one_sender(w), _check_one_sender(w)
    assert w.vm.ups and w.vm.ups[0] < back and not w.vm.refused  # the lease was free: taken at once
    assert all(t < stop for t, *_ in _writes_by(w, "mac"))
    assert all(t >= w.vm.ups[0] for t, *_ in _writes_by(w, "vm"))
    # the Mac's launcher came back at 09:00 on D3: every start refused (exit 3), nothing sent, never up again
    later = [r for r in w.mac.refused if r[0] >= back]
    assert len(later) > 10 and _codes(w.mac, back) == {(EXIT_LEASE, "LeaseHeld")}
    assert not [u for u in w.mac.ups if u >= stop]
    d3 = D3.replace("-", "")
    assert [x for x in _writes_by(w, "vm") if x[2].startswith("submit kb") and f"-{d3}-" in x[2]]


def test_two_hosts_one_lease_the_rollback_needs_the_vms_journal(tmp_path):
    """The roll-back of the runbook: the VM traded D2 and is stopped after the close (lease given back). The Mac's
    launcher is still loaded: the lease is free, but the Mac's journal is stale (the VM's copy ran on after it), so
    every start takes the lease, finds the journal is not the newest (exit 4), gives the lease back and sends
    nothing. Once the owner copies the VM's journal back, the Mac starts and trades D3."""
    vm_up = et(D1, "18:00")
    vm_stop = et(D2, "18:00")
    copy_back = et(D3, "08:00")

    def mac_hands_over(w):  # the clean cut-over the evening before
        stop_mac_cleanly(w, back=vm_stop + timedelta(minutes=5))  # the Mac's launcher comes back after the VM stops

    def stop_vm(w):
        st = w.vm.state
        st["lease"].release()
        with w.as_host(w.vm):
            w.die("clean stop (systemctl stop kaibot-engine)")
        w.vm.enabled = False

    def owner_copies_back(w):
        w.copy_journal(back=True)

    events = [(vm_up, mac_hands_over), (vm_up + timedelta(minutes=2), start_vm), (vm_stop, stop_vm),
              (copy_back, owner_copies_back)]
    w = TwoHosts(quiet_in(MARCH_GAP, PLAN, lease=True, heal=D3), events, tmp_path)
    res = w.run()

    assert not res.violations, res.violations
    assert not _check_one_sender(w), _check_one_sender(w)
    d2 = D2.replace("-", "")
    assert [x for x in _writes_by(w, "vm") if x[2].startswith("submit kb") and f"-{d2}-" in x[2]]
    stale = _codes(w.mac, vm_stop, copy_back)
    assert stale == {(EXIT_JOURNAL, "IdentityError")}, stale
    assert len([r for r in w.mac.refused if vm_stop <= r[0] < copy_back]) > 10
    assert not [x for x in _writes_by(w, "mac") if vm_up <= x[0] < copy_back]
    assert w.mac.ups[-1] >= copy_back  # the Mac runs again on the VM's journal
    d3 = D3.replace("-", "")
    assert [x for x in _writes_by(w, "mac") if x[2].startswith("submit kb") and f"-{d3}-" in x[2]]
    assert (w.replica.lease or {}).get("holder") == "H-mac"
