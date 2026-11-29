"""#833 (third engine audit, ticket 10A.9, first half of finding O-18): every event the registry marks `critical`
is a failure ping on the alarm path, from the registry alone.

The two ends are held together here:
- the engine's end: every store's `event` calls `event_names.note(kind, detail)` first, which logs the alarm line
  `critical event <name>: <text> | <detail>` for a critical event and nothing for any other;
- the pinger's end: `scripts/healthcheck.py` turns every such line into a `/fail` ping named after the event, with
  one rule (`CRITICAL`) and no list of events.

`test_every_critical_event_is_a_failure_ping` is the test that fails when a critical event has no alert: it takes
the critical events from the registry (so a new one is tested the day it is added), writes each through the real
stores, and hands what they logged, in the engine's and the watchdog's log formats, to the pinger's monitor. On main
it fails for all nine, because no store logged anything: six had no line the pinger knew (the refused sale, the
multi-day book's stop line, a failed multi-day step, the two "books differ" events, and the watchdog's flatten, whose
hand-kept pattern no longer matched its log line); the other three (a halt, an unclean account, a degraded start)
were found only through a pattern for a line their caller logs. The drill (tests/drills, "refused sale alarm")
plays the ticket's own case end to end.
"""

from __future__ import annotations

import importlib.util
import logging
import re
import sys

import pytest

from kaibot.engine import event_names as en
from kaibot.engine.config import ROOT
from kaibot.engine.journal import Journal, JournalStore
from kaibot.engine.store import Store

ENGINE_FORMAT = "%(asctime)s %(levelname)s %(message)s"  # engine/__main__.py
WATCHDOG_FORMAT = "%(asctime)s %(levelname)s watchdog %(message)s"  # engine/watchdog.py
DETAIL = {"session": "2026-12-01", "sales": [["trend_momentum", "XYZ", "kb1-trend_momentum-XYZ-20261201-sell-7",
                                             "the venue refused the order: 403 trading halted"]],
          "action": "check the reason at the broker"}


def load_hc():
    spec = importlib.util.spec_from_file_location("kaibot_healthcheck_833", ROOT / "scripts" / "healthcheck.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


hc = load_hc()


class Pings:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def __call__(self, kind, body=""):
        self.calls.append((kind, body))


class Lines(logging.Handler):
    """What the process writes to its log file: every kaibot line, formatted as the engine or the watchdog does."""

    def __init__(self, fmt: str):
        super().__init__(logging.DEBUG)
        self.setFormatter(logging.Formatter(fmt))
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(self.format(record))


@pytest.fixture
def logged(request):
    h = Lines(getattr(request, "param", ENGINE_FORMAT))
    lg = logging.getLogger("kaibot")
    was = lg.level
    lg.setLevel(logging.DEBUG)
    lg.addHandler(h)
    yield h
    lg.removeHandler(h)
    lg.setLevel(was)


def journal_store():
    """The live engine's store (engine/__main__.py `live_store`), on a journal in memory."""
    return JournalStore(Journal(), None, live=True)


def remote_store(monkeypatch):
    """The store the watchdog and the scripts use (engine/store.Store); its rows go nowhere."""
    s = Store("http://localhost", "k")
    s._chain_loaded = True
    s.rows = []
    monkeypatch.setattr(s, "insert", lambda table, row, returning=True: s.rows.append(row))
    return s


def pings_for(lines: list[str]) -> list[tuple[str, str]]:
    p = Pings()
    m = hc.Monitor(p, now=lambda: 1000.0)
    for ln in lines:
        m.line(ln + "\n")
    return p.calls


CRITICAL = sorted(e.name for e in (*en.HEALTH, *en.PENDING, *en.ROUTINE) if e.severity == "critical")
OTHERS = sorted(e.name for e in (*en.HEALTH, *en.PENDING, *en.ROUTINE) if e.severity != "critical")


# ---------------------------------------------------------------- fails when a critical event has no alert
@pytest.mark.parametrize("store, logged", [("the engine's journal store", ENGINE_FORMAT),
                                           ("the watchdog's store", WATCHDOG_FORMAT)], indirect=["logged"])
@pytest.mark.parametrize("name", CRITICAL)
def test_every_critical_event_is_a_failure_ping(name, store, logged, monkeypatch):
    """From the registry to the ping: the event is written through the store that process uses, and the lines the
    process logged are all the pinger gets. No pattern list is consulted (`ALERTS` is emptied)."""
    monkeypatch.setattr(hc, "ALERTS", [])
    s = journal_store() if store.startswith("the engine") else remote_store(monkeypatch)
    s.event(name, DETAIL, 7)
    calls = pings_for(logged.lines)
    assert len(calls) == 1, f"critical event {name!r} has no alert: the pinger sent {calls} for {logged.lines}"
    kind, body = calls[0]
    assert kind == "fail" and body.startswith(f"kaibot {name}: "), body
    assert f"critical event {name}: " in body and '"XYZ"' in body  # the registry's text, then the event's detail
    label = en._LABEL.get(name)
    assert label and label in body  # what the Health page says, in the ping


def test_the_registry_names_the_critical_events_this_test_covers():
    assert tuple(CRITICAL) == tuple(sorted(en.CRITICAL_NAMES)) and len(CRITICAL) >= 9
    assert "multi_day_sale_refused" in CRITICAL  # the ticket's own: a sale refused to the end of the send window


def test_a_new_critical_event_pages_without_a_line_anywhere_else(monkeypatch, logged):
    """An event added to the registry as critical (or raised to it) is an alarm from that one line."""
    new = en.Event("brand_new_critical_event_2", "critical", "Something new the owner must see")
    monkeypatch.setattr(en, "NAMES", en.NAMES | {new.name})
    monkeypatch.setitem(en._SEVERITY, new.name, new.severity)
    monkeypatch.setitem(en._LABEL, new.name, new.label)
    monkeypatch.setattr(hc, "ALERTS", [])
    journal_store().event(new.name, {"why": "x"}, 1)
    assert [(k, b.split(": ")[0]) for k, b in pings_for(logged.lines)] == [("fail", f"kaibot {new.name}")]
    monkeypatch.setitem(en._SEVERITY, new.name, "warn")  # lowered again: no alarm line, no ping
    before = len(logged.lines)
    journal_store().event(new.name, {"why": "x"}, 1)
    assert not [ln for ln in logged.lines[before:] if en.ALERT_MARK in ln]


@pytest.mark.parametrize("name", OTHERS)
def test_an_event_that_is_not_critical_is_no_alarm_line(name, logged):
    journal_store().event(name, DETAIL, 7)
    assert not [ln for ln in logged.lines if en.ALERT_MARK in ln], name


def test_the_same_event_pings_once_per_30_minutes_and_another_event_at_once():
    t = [1000.0]
    p = Pings()
    m = hc.Monitor(p, now=lambda: t[0])
    a = "2026-12-01 15:57:00,001 ERROR " + en.alert_line("multi_day_sale_refused", DETAIL)
    b = "2026-12-01 15:57:00,002 ERROR " + en.alert_line("ledger_mismatch", {"cash_diff": 12.5})
    for ln in (a, a, b):
        m.line(ln)
    t[0] += 1799
    m.line(a)
    assert [body.split(": ")[0] for _, body in p.calls] == ["kaibot multi_day_sale_refused", "kaibot ledger_mismatch"]
    t[0] += 2
    m.line(a)
    assert len(p.calls) == 3


def test_a_halt_is_one_ping_not_two(logged, monkeypatch):
    """The engine logs `entries halted: ...` and then writes the `halt` event (core._halt_entries): the old pattern
    and the registry's rule name the same kind, so the two lines of one halt are one ping."""
    logging.getLogger("kaibot.engine").error("entries halted: %s (%s)", "drift", "positions differ from the broker")
    journal_store().event("halt", {"kind": "drift", "reason": "positions differ from the broker"}, 7)
    calls = pings_for(logged.lines)
    assert len(calls) == 1 and calls[0][1].startswith("kaibot halt: ") and "entries halted: drift" in calls[0][1]


# ---------------------------------------------------------------- the alarm line itself
def test_the_two_ends_agree_on_the_line():
    for name in CRITICAL:
        m = hc.CRITICAL.search("2026-12-01 15:57:00,123 ERROR " + en.alert_line(name, DETAIL))
        assert m and m.group(1) == name
    assert hc.CRITICAL.pattern.startswith(re.escape(en.ALERT_MARK).replace("\\ ", " "))
    for name in en.NAMES:  # every registered name fits the pinger's pattern, should it ever become critical
        assert re.fullmatch(r"[a-z0-9_]+", name), name


@pytest.mark.parametrize("detail", [
    None, {}, {"reason": "line one\nline two\r\n\tline three"}, {"when": object()}, {1: "a", "b": 2},
    {"big": "x" * 5000}, ["a", "list"], "a plain string", {"nested": {"deep": [1, 2, {"x": None}]}},
])
def test_the_alarm_line_is_one_short_line_whatever_the_detail(detail):
    line = en.alert_line("halt", detail)
    assert line.startswith("critical event halt: Halt") and len(line) <= en.ALERT_MAX
    assert "\n" not in line and "\r" not in line and "\t" not in line
    assert hc.CRITICAL.search(line).group(1) == "halt"


def test_the_detail_keeps_the_events_own_order_so_what_it_names_first_survives_the_cut():
    line = en.alert_line("multi_day_sale_refused", {"session": "2026-12-01", "sales": [["r", "XYZ"]],
                                                    "action": "y" * 2000})
    assert len(line) == en.ALERT_MAX and line.index('"session"') < line.index('"sales"') < line.index('"action"')


def test_the_alarm_line_never_costs_the_event(monkeypatch):
    """Logging only: a logger that raises, or a detail that cannot be printed, and the event is written as before."""
    class Bad:
        def __str__(self):
            raise RuntimeError("cannot be printed")

        __repr__ = __str__

    def boom(*a, **k):
        raise RuntimeError("the log is broken")

    s = journal_store()
    monkeypatch.setattr(en.log, "error", boom)
    s.event("halt", {"kind": "drift", "reason": "x"}, 7)
    assert en.note("halt", {"bad": Bad()}) is False
    rows = [r for r in s.tables["event"] if r["type"] == "halt"]
    assert len(rows) == 1 and rows[0]["payload"] == {"kind": "drift", "reason": "x"}


def test_the_event_that_is_written_is_what_it_was(logged):
    """The alarm line changes nothing that is stored: same row, same payload, same chain."""
    s = journal_store()
    detail = {"session": "2026-12-01", "sales": [["r", "XYZ", "c", "why"]], "action": "a"}
    kept = {**detail, "sales": [list(detail["sales"][0])]}
    s.event("multi_day_sale_refused", detail, 7)
    s.event("session_start", {"n": 1}, 7)
    assert detail == kept  # not changed in place
    a, b = s.tables["event"][-2:]
    assert (a["type"], a["payload"], a["run_id"]) == ("multi_day_sale_refused", kept, 7)
    assert b["prev_hash"] == a["hash"]
    assert len([ln for ln in logged.lines if en.ALERT_MARK in ln]) == 1


def test_the_stores_pass_the_detail_and_nothing_else_writes_events():
    for f in ("src/kaibot/engine/store.py", "src/kaibot/engine/journal.py"):
        assert (ROOT / f).read_text().count("event_names.note(kind, detail)") == 1, f
    # an event row is written by a store's `event` only (the alarm line is logged there): no other insert of one
    for path in sorted((ROOT / "src" / "kaibot").rglob("*.py")):
        text = path.read_text()
        n = len(re.findall(r"""insert\(\s*["']event["']""", text))
        want = 1 if path.name in ("store.py", "journal.py") and path.parent.name == "engine" else 0
        assert n == want, f"{path.relative_to(ROOT)} inserts an event row outside a store's event()"


# ---------------------------------------------------------------- the pinger
def test_the_pinger_has_no_list_of_critical_events():
    """Driven from the registry: the pinger's file names no critical event for the generic rule; the registry does."""
    text = (ROOT / "scripts" / "healthcheck.py").read_text()
    assert 'CRITICAL = re.compile(r"critical event ([a-z0-9_]+)")' in text
    assert not re.search(r"^\s*(from|import)\s+kaibot", text, re.M)  # still stdlib only: it never imports the engine
    for name in ("multi_day_sale_refused", "ledger_mismatch", "reconcile_blocked", "multi_day_error",
                 "multi_day_book_ended", "engine_degraded_start"):
        assert name not in text, f"{name} needs no pattern in scripts/healthcheck.py"


def test_every_hand_kept_pattern_still_matches_a_line_of_the_engines_source():
    """The patterns that remain are for log lines that are not critical events. Each must still match the source it
    was written for: the watchdog's flatten line changed in #154 and its pattern matched nothing from then on."""
    lines = [ln for p in (ROOT / "src" / "kaibot").rglob("*.py") for ln in p.read_text().splitlines()]
    dead = [kind for kind, pat in hc.ALERTS if not any(pat.search(ln) for ln in lines)]
    assert dead == [], f"scripts/healthcheck.py ALERTS patterns that match no line of src/kaibot: {dead}"


def test_the_service_watches_the_engines_and_the_watchdogs_log():
    """Where the alarm lines land: engine.log (the engine's store) and watchdog.log (the watchdog's)."""
    sh = (ROOT / "scripts" / "service_run.sh").read_text()
    assert '--log "$LOG_DIR/engine.log" --log "$LOG_DIR/watchdog.log"' in sh
    assert 'scripts/healthcheck.py --env-file "$ENV_FILE" watch --pid "$child"' in sh


def test_the_pinger_still_runs_on_the_macs_own_python():
    """Docker mode runs it with /usr/bin/python3 (3.9): the file must stay within that grammar."""
    import ast

    ast.parse((ROOT / "scripts" / "healthcheck.py").read_text(), feature_version=(3, 9))
