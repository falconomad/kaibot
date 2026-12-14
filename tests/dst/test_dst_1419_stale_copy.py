"""#1419 in the DST world's two hosts (tests/dst/test_dst_two_hosts.py): the VM is started beside the running Mac
with a COPY of its journal (the runbook's copy of the data folder: same journal id, same epoch). Every start of the
VM is refused (LeaseHeld, exit 3) and journals a lease record, so overnight its copy grows past the Mac's journal.
On D2 the Mac freezes before the open, past the lease's TTL, with nobody copying its journal again: the VM finds the
lease free. Before #1419 its grown copy passed `verify_identity` (entry numbers of one journal id) and it started on
the Mac's old state; now the heartbeat's checksum shows the copy forked: refused (exit 4), the lease given back, and
it never trades. The owner then unloads the VM's launcher; the Mac trades on."""

from __future__ import annotations

from scenarios import quiet_in
from test_dst_two_hosts import D1, D2, D3, PLAN, TwoHosts, _check_one_sender, _codes, _writes_by, freeze_mac, start_vm
from world import MARCH_GAP, et

from kaibot.engine.__main__ import EXIT_JOURNAL

VM_AT = "17:10"
FREEZE, WAKE, UNLOAD = et(D2, "05:00"), et(D2, "06:30"), et(D2, "08:00")


def test_a_grown_stale_copy_never_starts(tmp_path):
    def mac_freezes(w):  # no copy of the journal this time: the VM's is the copy of D1 noon
        freeze_mac(w, WAKE)

    def owner_unloads_the_vm(w):  # the owner sees the refusals and unloads the VM's launcher
        w.vm.enabled = False

    events = [(et(D1, VM_AT), start_vm), (FREEZE, mac_freezes), (UNLOAD, owner_unloads_the_vm)]
    w = TwoHosts(quiet_in(MARCH_GAP, PLAN, lease=True, heal=D3), events, tmp_path)
    res = w.run()

    assert not res.violations, res.violations
    assert not _check_one_sender(w), _check_one_sender(w)
    vm_seq = w.vm.state["eng"].journal.last_seq() if w.vm.state["eng"] is not None else None
    assert not w.vm.ups, f"the VM started on its stale copy at {w.vm.ups[:1]} (journal at entry {vm_seq})"
    assert not _writes_by(w, "vm")
    # the lease was free while the Mac slept: the VM took it and was refused by the journal check (exit 4)
    assert (EXIT_JOURNAL, "IdentityError") in _codes(w.vm, FREEZE, UNLOAD)
    assert any(t > WAKE for t, *_ in _writes_by(w, "mac")), "the Mac traded on after it woke"
