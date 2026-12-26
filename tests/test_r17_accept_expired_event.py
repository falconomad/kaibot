"""R17-APP-1 (audit loop, round 17): the engine ends the owner's accept of a difference at the next start or session
start once the difference healed or changed (#179), and only its journal said so: the pages and the push had to guess
it from the closes. It is an event now, `reconcile_expired`, with the journal's own body. Reporting only: the hold, the
check and the journal are what they were."""

from __future__ import annotations

from test_accept_reconcile_command import REASON, blocked, drift, queue, screen, stored
from test_engine import synth_frames
from test_ledger_engine import D2, build, calm, carried, rows, session

from kaibot.engine import event_names
from kaibot.engine.journal import Journal, JournalStore

TOOK = [{"kind": "cash", "symbol": None, "offset": -500.0}, {"kind": "quantity", "symbol": "B", "offset": -2.0}]


def accepted(tmp_path, **kw):
    """The engine after the owner accepted 2 shares of B and $500 missing at the broker."""
    eng, broker, clock, store = carried(tmp_path, **kw)
    drift(eng)
    eng.startup()
    queue(store, stored(REASON, screen(eng)))
    eng.apply_commands()
    assert not blocked(eng) and not said(store)
    return eng, broker, clock, store


def said(store):
    return [e for e in rows(store, "event") if e["type"] == "reconcile_expired"]


def in_journal(eng):
    return [b for *_, b in eng.journal.entries(kinds=("reconcile_expired",))]


def test_a_healed_difference_is_said_once_with_what_was_accepted(tmp_path):
    eng, _, _, store = accepted(tmp_path)
    drift(eng, cash=0.0, broker_b=10.0)
    eng._startup_reconcile("recheck")
    assert not said(store), "an accept stands until the next session start"
    eng._startup_reconcile("session_start")
    (e,) = said(store)
    assert e["run_id"] == eng._rid() is not None
    assert e["payload"] == {"when": "session_start", "offsets": TOOK, "why": "healed or changed at the session start"}
    assert in_journal(eng) == [e["payload"]] and not blocked(eng)
    for when in ("recheck", "session_start", "startup"):
        eng._startup_reconcile(when)
    assert len(said(store)) == 1


def test_a_changed_one_is_said_before_the_new_difference_and_what_still_stands_is_not_named(tmp_path):
    eng, _, _, store = accepted(tmp_path)
    drift(eng, cash=-900.0)
    eng._startup_reconcile("session_start")
    assert said(store)[0]["payload"]["offsets"] == TOOK[:1] and blocked(eng)
    assert [e["type"] for e in rows(store, "event")][-2:] == ["reconcile_expired", "reconcile_blocked"]


def test_an_accept_that_stands_and_a_check_that_could_not_be_made_say_nothing(tmp_path):
    eng, _, _, store = accepted(tmp_path)
    eng._startup_reconcile("session_start")
    assert not said(store) and not blocked(eng)

    def down():
        raise RuntimeError("broker unreachable")

    eng._recon_inputs = down
    eng._startup_reconcile("session_start")
    assert not said(store) and not in_journal(eng) and blocked(eng)


def test_a_store_that_fails_stops_nothing_and_the_event_follows_at_the_next_check(tmp_path, monkeypatch):
    eng, _, _, store = accepted(tmp_path)
    drift(eng, cash=-900.0, broker_b=10.0)
    write = eng.store.event

    def refuse(kind, *a, **kw):
        if kind == "reconcile_expired":
            raise RuntimeError("disk full")
        return write(kind, *a, **kw)

    monkeypatch.setattr(eng.store, "event", refuse)
    eng._startup_reconcile("session_start")
    assert not said(store) and blocked(eng) and rows(store, "event")[-1]["type"] == "reconcile_blocked"
    monkeypatch.setattr(eng.store, "event", write)
    for _ in range(2):
        eng._startup_reconcile("recheck")
    assert [e["payload"]["offsets"] for e in said(store)] == [TOOK]


def test_a_session_start_in_the_tick_says_it_and_a_restart_does_not_say_it_again(tmp_path):
    """On the engine's own journal: the accept, the night, the open tick that ends it, then a second engine."""
    journal = Journal(tmp_path / "j.sqlite")
    store = JournalStore(journal, None)
    eng, broker, clock, _ = accepted(tmp_path, store=store, journal=journal)
    drift(eng, cash=0.0, broker_b=10.0)
    session(eng, broker, clock, D2, until=5)
    assert [e["payload"]["offsets"] for e in said(store)] == [TOOK]
    again = JournalStore(journal, None)
    eng2, *_ = build(tmp_path, calm(synth_frames()), D2, store=again, clock=clock, broker=broker, new_run=False,
                     journal=journal)
    drift(eng2, cash=0.0, broker_b=10.0)
    eng2._startup_reconcile("startup")
    eng2._startup_reconcile("session_start")
    assert len(said(again)) == 1 == len(in_journal(eng2))


def test_the_event_is_a_calm_note():
    assert event_names.severity("reconcile_expired") == "info"
    label = {e.name: e.label for e in (*event_names.HEALTH, *event_names.PENDING)}["reconcile_expired"]
    assert label == "A difference you accepted is gone or has changed: what you accepted no longer counts"
