"""M10 ticket 1.22 (#447): one registry of event names (engine/event_names.py); the dashboard's lists are generated
from it.

- Every name the code emits is registered: literal names by a scan of src/ and scripts/, dynamic ones through the
  known sources of tests/test_kb_health_engine_events_sql.py (a new dynamic call fails there until it is added).
- Every event any test writes through a store is registered: the stores call `event_names.note`, which
  tests/conftest.py makes strict, so the whole suite checks the names that really reach `kaibot.event`.
- The generated lists are not stale: the latest kb_health migration lists exactly HEALTH, in order, and
  apps/web/src/lib/eventNames.ts is the generator's output (`python -m kaibot.engine.event_names --ts`).
- At run time an unregistered name is written anyway and logged once: the registry never costs an event.
- Every event has one severity (info, warn, critical), generated into eventNames.ts with the names and the text.
"""

from __future__ import annotations

import logging

import pytest
from test_kb_health_engine_events_sql import _emitted, _latest_kb_health
from test_kb_health_news_events_sql import _sql, _types

from kaibot.engine import event_names as en
from kaibot.engine.config import ROOT

TS = ROOT / "apps" / "web" / "src" / "lib" / "eventNames.ts"


def test_every_name_the_code_emits_is_registered():
    missing = _emitted() - en.NAMES
    assert not missing, f"add to engine/event_names.py (HEALTH or ROUTINE): {sorted(missing)}"


# Sent by an engine that is not in this branch yet: the pages and the database know it first (0128: the engine that
# installs on 28 Dec 2026, PR 2175). Empty again once that engine is in main.
NEXT_ENGINE = {"dividend_unpaid", "reconcile_expired"}


def test_every_registered_name_is_still_emitted():
    """A name nobody sends any more is taken out (or the scan lost it: then fix the scan)."""
    assert en.NAMES - _emitted() - NEXT_ENGINE == set(), sorted(en.NAMES - _emitted())


def test_the_latest_kb_health_migration_lists_exactly_the_health_events():
    listed = _types(_sql(_latest_kb_health()))
    assert listed == list(en.HEALTH_NAMES), (
        "kb_health is stale: write the next kb_health migration with "
        "`PYTHONPATH=src python -m kaibot.engine.event_names --sql` as its type list "
        f"(missing {sorted(set(en.HEALTH_NAMES) - set(listed))}, extra {sorted(set(listed) - set(en.HEALTH_NAMES))})")


def test_the_generated_sql_list_parses_back_to_the_registry():
    sql = f"select 1 where type in (\n{en.health_sql()})\n        order by ts desc limit 80"
    assert _types(sql) == [*en.HEALTH_NAMES, *(e.name for e in en.PENDING)]


def test_a_pending_health_event_is_not_listed_yet():
    """Once the kb_health migration that lists it lands, it moves to the end of HEALTH (the test above says so)."""
    assert not {e.name for e in en.PENDING} & set(_types(_sql(_latest_kb_health())))


def test_the_dashboard_labels_are_generated_and_not_stale():
    assert TS.read_text() == en.labels_ts(), (
        "apps/web/src/lib/eventNames.ts is stale: run "
        "`PYTHONPATH=src python -m kaibot.engine.event_names --ts > apps/web/src/lib/eventNames.ts`")


def test_the_health_page_reads_the_generated_labels():
    page = (ROOT / "apps" / "web" / "src" / "pages" / "Safety.tsx").read_text()
    assert 'import { EVENT_LABELS } from "../lib/eventNames";' in page
    assert "const EV: Record<string, string> = EVENT_LABELS;" in page
    assert "engine_start: \"Engine started\"" not in page  # the hand-kept map is gone


def test_no_name_is_both_health_and_routine_and_every_routine_one_says_why():
    assert not set(en.HEALTH_NAMES) & {e.name for e in (*en.PENDING, *en.ROUTINE)}
    assert all(e.why for e in en.ROUTINE) and all(not e.why for e in (*en.HEALTH, *en.PENDING))
    assert len(en.HEALTH_NAMES) == len(set(en.HEALTH_NAMES))


def test_a_name_registered_twice_is_an_error(monkeypatch):
    monkeypatch.setattr(en, "ROUTINE", (*en.ROUTINE, en.Event("halt", "info", why="x")))
    with pytest.raises(ValueError, match="twice"):
        en._check_registry()


def test_strict_in_the_tests_an_unregistered_name_fails_the_write():
    from fakes import FakeStore

    assert en.STRICT
    with pytest.raises(en.UnregisteredEvent, match="not_a_real_event"):
        FakeStore().event("not_a_real_event", {})


def test_at_run_time_an_unregistered_name_is_written_and_logged_once(monkeypatch, caplog, tmp_path):
    from fakes import FakeStore

    from kaibot.engine.journal import Journal, JournalStore

    monkeypatch.setattr(en, "STRICT", False)
    monkeypatch.setattr(en, "_said", set())
    store = JournalStore(Journal(tmp_path / "j.sqlite"), FakeStore(), live=True)
    before = store.journal.last_seq()
    with caplog.at_level(logging.WARNING, logger="kaibot.engine"):
        store.event("brand_new_event", {"a": 1})
        store.event("brand_new_event", {"a": 2})
    assert caplog.text.count("not registered") == 1
    assert store.journal.last_seq() >= before + 2  # both written
    # audit 2, 5.13 (#693): and one visible warning event naming it, after the first (not after the second)
    rows = [(r["type"], r["payload"]) for r in store.tables["event"]]
    assert [t for t, _ in rows] == ["brand_new_event", "unregistered_event", "brand_new_event"]
    assert rows[1][1]["name"] == "brand_new_event" and en.severity("unregistered_event") == "warn"


def test_at_run_time_the_plain_store_writes_one_warning_event_per_unregistered_name(monkeypatch):
    """Audit 2, 5.13 (#693), on the store the watchdog and the scripts use (engine/store.Store)."""
    from kaibot.engine.store import Store

    monkeypatch.setattr(en, "STRICT", False)
    monkeypatch.setattr(en, "_said", set())
    rows = []
    s = Store("http://localhost", "k")
    s._chain_loaded = True
    monkeypatch.setattr(s, "insert", lambda table, row, returning=True: rows.append(row))
    for kind in ("brand_new_event", "brand_new_event", "other_new_event", "halt", "other_new_event"):
        s.event(kind, {})
    assert [r["type"] for r in rows] == ["brand_new_event", "unregistered_event", "brand_new_event",
                                         "other_new_event", "unregistered_event", "halt", "other_new_event"]
    assert [r["payload"]["name"] for r in rows if r["type"] == "unregistered_event"] == [
        "brand_new_event", "other_new_event"]
    assert rows[1]["prev_hash"] == rows[0]["hash"]  # the warning is a link of the same chain


def test_the_registered_store_paths_call_note():
    for f in ("src/kaibot/engine/store.py", "src/kaibot/engine/journal.py", "tests/fakes.py"):
        assert "event_names.note(kind, detail)" in (ROOT / f).read_text(), f  # #833: with the detail (the alarm line)


# ---------------------------------------------------------------- severity (name, severity, plain-English text)
def test_every_event_has_a_known_severity():
    for e in (*en.HEALTH, *en.PENDING, *en.ROUTINE):
        assert e.severity in en.SEVERITIES, e.name
        assert en.severity(e.name) == e.severity
    assert en.severity("not_a_real_event") is None


def test_an_event_without_a_valid_severity_is_an_error(monkeypatch):
    monkeypatch.setattr(en, "PENDING", (*en.PENDING, en.Event("brand_new_event", "loud", "x")))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="severity"):
        en._check_registry()


def test_the_critical_events_are_the_ones_that_stop_trading_or_need_the_owner():
    """Pinned so that raising or lowering an event to or from critical is a reviewed change, not a side effect."""
    crit = {e.name for e in (*en.HEALTH, *en.PENDING, *en.ROUTINE) if e.severity == "critical"}
    assert crit == {"halt", "account_not_clean", "watchdog_flatten", "multi_day_book_ended", "multi_day_error",
                    "ledger_mismatch", "reconcile_blocked", "engine_degraded_start",
                    "multi_day_sale_refused",  # audit 2 5.9: a due sale the venue refused all window: owner looks
                    "daily_bars_off_session",  # #1069: daily bars outside the regular session (the night job's /fail)
                    "run_ended_unchecked",  # #2148: a run ended with a merger or spin-off maybe not in its books
                    "stop_not_judged",  # a holding's own stop could not be judged two evenings in a row: owner looks
                    "account_restricted"}  # #1146 (audit G3): the paper account is not ACTIVE or is blocked
    assert all(e.severity != "critical" for e in en.ROUTINE)  # routine flow is never critical


def test_the_dashboard_gets_every_severity():
    ts = TS.read_text()
    for e in (*en.HEALTH, *en.PENDING, *en.ROUTINE):
        assert f'  {e.name}: "{e.severity}",' in ts, e.name


def test_a_failing_warning_write_never_fails_the_event_that_was_written(monkeypatch):
    """Second-key review: the unregistered_event write raising (Supabase down) is logged; the caller goes on."""
    from kaibot.engine.store import Store

    monkeypatch.setattr(en, "STRICT", False)
    monkeypatch.setattr(en, "_said", set())
    rows = []
    s = Store("http://localhost", "k")
    s._chain_loaded = True

    def insert(table, row, returning=True):
        if row["type"] == "unregistered_event":
            raise RuntimeError("supabase down")
        rows.append(row)

    monkeypatch.setattr(s, "insert", insert)
    s.event("brand_new_event", {})
    assert [r["type"] for r in rows] == ["brand_new_event"]
