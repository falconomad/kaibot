"""Audit 6, E36-3 (#1540): the heartbeat has its own circuit breaker. One failing Supabase read (the commands read
answering 400, say) must not starve the heartbeat: before, every remote call shared one 30 s breaker, and the loop
reads the commands before it beats, so a commands read that kept failing re-opened the breaker before every beat and
no heartbeat was sent at all: the watchdog took a healthy engine for dead."""

from __future__ import annotations

from kaibot.engine.journal import Journal, JournalStore


class Remote:
    """Supabase whose commands read always fails while its heartbeat write works (or the other way round)."""

    def __init__(self, commands_fail: bool = True, beat_fails: bool = False) -> None:
        self.commands_fail, self.beat_fails = commands_fail, beat_fails
        self.beats = self.command_reads = 0

    def quick(self, timeout: float = 5.0):
        return self

    def pending_commands(self):
        self.command_reads += 1
        if self.commands_fail:
            raise RuntimeError("GET command -> 400: column does not exist")
        return []

    def heartbeat(self, process, detail):
        if self.beat_fails:
            raise RuntimeError("POST heartbeat -> timeout")
        self.beats += 1

    def select(self, *a, **k):
        return []


def _store(remote, clock):
    return JournalStore(Journal(), remote, live=True, mono=lambda: clock[0])


def test_e36_3_a_failing_commands_read_never_starves_the_heartbeat():
    clock, r = [0.0], Remote(commands_fail=True)
    st = _store(r, clock)
    for _ in range(60):  # 60 loop passes 10 s apart: commands first, the beat last (engine/__main__.py)
        assert st.pending_commands() == []
        st.heartbeat("engine", {"state": "trading"})
        clock[0] += 10
    assert r.beats == 60, "every pass beats although the commands read keeps failing"
    assert r.command_reads < 60, "the commands read keeps its own breaker (Supabase is not hammered)"


def test_e36_3_a_failing_heartbeat_opens_only_its_own_breaker():
    clock, r = [0.0], Remote(commands_fail=False, beat_fails=True)
    st = _store(r, clock)
    st.heartbeat("engine", {"state": "trading"})
    r.beat_fails = False
    st.heartbeat("engine", {"state": "trading"})
    assert r.beats == 0, "the heartbeat's breaker is open for a while after its own failure"
    st.pending_commands()
    assert r.command_reads == 1, "the commands read is not held back by the heartbeat's failure"
    clock[0] += 31
    st.heartbeat("engine", {"state": "trading"})
    assert r.beats == 1, "the heartbeat is tried again once its breaker closes"
