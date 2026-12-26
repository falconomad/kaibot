"""Round 16 of the audit loop, engine part. Reports only: no order, hold, size or timing changes.

R15-APP-4 (rest): the `multi_day_plan` event names the buys a Custom rule's "orders at most" limit left out
(`over_orders_max`, the plan's own list, only when not empty).
R16-APP-1: the beats written inside a tick (during a send, and between the sales of a sell-everything) carry what the
tick's own beat carries (`halted`, `account_clean`, `reconcile`, `experiments`, `multi_day`), from one function
(`Engine._beat_status`). It asks the broker nothing, and a failure in it costs neither the beat nor the send or sale.

Each change is run against the same scripted days without it: the orders, the journal, the rows sent to the store,
the holds and the times are the same."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta

import pytest
from test_failsafe_drills import DAY2, MD, daily_account
from test_live_daily_engine import SEND, DailyAccount

from kaibot.engine import live_daily as ld
from kaibot.engine.core import Engine

CARRIED = ("halted", "account_clean", "reconcile", "experiments", "multi_day")
LABEL = [{"strategy": MD, "experiment": True, "label": "Experiment: failed the ten-year test"}]
MEASURED = ("cost_ms", "generated_at")  # wall-clock measurements of a run: never the same twice


def _account(tmp_path, monkeypatch, name, make=DailyAccount):
    (tmp_path / name).mkdir()
    a = make(tmp_path / name, monkeypatch)
    a.beats = []
    a.eng.on_progress = lambda st: a.beats.append(dict(st))
    return a


def _wrote(a) -> dict:
    """All the engine did: the venue's orders and positions, every journal line in its order (its body carries the
    engine's times; the row's own stamp is the wall clock's), every row sent to the store (the heartbeat aside), and
    what holds a buy now."""

    def scrub(x):
        if isinstance(x, dict):
            return {k: scrub(v) for k, v in x.items() if k not in MEASURED}
        return [scrub(v) for v in x] if isinstance(x, list | tuple) else x

    out = {"orders": a.broker.orders, "positions": a.broker.pos,
           "journal": [[kind, body] for _, _, kind, body in a.eng.journal.entries()],
           "store": {k: v for k, v in a.store.tables.items() if k != "heartbeat"},
           "holds": [a.eng.kill, a.eng.entry_block(), a.eng.account_clean, bool(a.eng.day and a.eng.day.halted)]}
    return json.loads(json.dumps(scrub(out), default=str, sort_keys=True))


def _plans(a) -> list[dict]:
    return [e["payload"] for e in a.store.tables["event"] if e["type"] == "multi_day_plan"]


# ------------------------------------------------------------------ R15-APP-4: the plan event names the limit's buys


def _limit_days(a, most):
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    if most is not None:  # a Custom rule's "orders at most"
        a.rule = ld.Rule(replace(a.rule.strategy, orders=most), a.rule.builder)
        a.eng.daily._rules = lambda: [a.rule]
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)


def test_the_plan_event_names_the_buys_the_orders_limit_left_out(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "limit")
    _limit_days(a, 0)
    plan = _plans(a)[-1]
    assert plan["session"] == DAY2 and plan["targets"] == [] and plan["over_orders_max"] == ["B"]
    sent = [b for *_, b in a.eng.journal.entries(kinds=("md_send",))][-1]
    assert sent["over_orders_max"] == ["B"]  # the plan's own list
    assert a.md_orders() == []


def test_a_plan_the_limit_left_whole_has_no_such_key(tmp_path, monkeypatch):
    a, b = _account(tmp_path, monkeypatch, "none"), _account(tmp_path, monkeypatch, "room")
    _limit_days(a, None)
    _limit_days(b, 5)
    for x in (a, b):
        assert [o["side"] for o in x.md_orders()] == ["buy"]
        assert all("over_orders_max" not in p for p in _plans(x))


def test_naming_them_changes_no_order_no_journal_line_and_no_other_row(tmp_path, monkeypatch):
    a, b = _account(tmp_path, monkeypatch, "with"), _account(tmp_path, monkeypatch, "without")
    event = b.eng.daily.event
    b.eng.daily.event = lambda kind, payload, *x: event(  # the event as it was written before
        kind, {k: v for k, v in payload.items() if (kind, k) != ("multi_day_plan", "over_orders_max")}, *x)
    _limit_days(a, 0)
    _limit_days(b, 0)
    with_, without = _wrote(a), _wrote(b)
    assert with_["journal"] == without["journal"] and with_["orders"] == without["orders"] == {}
    assert with_["holds"] == without["holds"]
    for row in with_["store"]["event"]:
        if row["type"] == "multi_day_plan":
            row["payload"].pop("over_orders_max", None)
    assert with_ == without


# ------------------------------------------------------------------ R16-APP-1: the beats inside a tick


def _send_days(a):
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    a.eng.experiments = LABEL  # the session start set the label (none here): as a rule with a verdict has it
    a.ticks(a.open2, SEND, 390)
    a.after_close(a.open2)


def _sell_everything(a, kind):
    a.day1()
    a.ticks(a.open2, 0, 10)
    a.eng.experiments = LABEL
    a.before = a.eng._status(9)
    payload = {"amount_usd": 8000, "level": "balanced"} if kind == "new_run" else {}
    a.store.insert("command", {"kind": kind, "payload": payload, "idempotency_key": "k9", "applied_at": None})
    a.eng.apply_commands()
    a.ticks(a.open2, 10, 13)
    a.eng.apply_commands()
    a.ticks(a.open2, 13, 20)


def _as_before(monkeypatch):
    """The two beats as they were: the send's through `_daily_status` alone, the sale's bare."""
    monkeypatch.setattr(Engine, "_beat_status",
                        lambda self, st, light=False: st if light else self._daily_status(dict(st)))


def test_the_send_beat_carries_what_the_ticks_beat_carries(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "send")
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    a.eng.experiments = LABEL
    tick = a.eng._status(SEND - 1)
    assert set(CARRIED) <= set(tick)
    a.ticks(a.open2, SEND, SEND + 1)
    (beat,) = [b for b in a.beats if b.get("state") == "sending"]
    assert [o["side"] for o in a.md_orders()] == ["buy"]
    assert beat["sending"] == {"strategy": MD, "session": DAY2, "done": 0, "planned": 1}
    assert beat["halted"] is False and beat["account_clean"] is True
    assert beat["reconcile"]["ok"] is True and beat["experiments"] == LABEL
    assert beat["multi_day"]["rules"].keys() == tick["multi_day"]["rules"].keys()
    assert {k: tick[k] for k in ("halted", "account_clean", "reconcile", "experiments")} \
        == {k: beat[k] for k in ("halted", "account_clean", "reconcile", "experiments")}


@pytest.mark.parametrize("kind", ["flatten_and_stop", "new_run"])
def test_the_beat_between_the_sales_of_a_sell_everything_carries_it_too(tmp_path, monkeypatch, kind):
    a = _account(tmp_path, monkeypatch, "sale", daily_account)
    _sell_everything(a, kind)
    beats = [b for b in a.beats if b.get("state") == "flattening"]
    assert beats and "B" not in a.broker.pos
    first = beats[0]
    assert (first["closing"], first["left"]) == ("B", 1) and first["reason"]
    assert {k: first[k] for k in CARRIED if k != "multi_day"} == {k: a.before[k] for k in CARRIED if k != "multi_day"}
    assert first["multi_day"]["book"] == "open" and first["multi_day"]["rules"].keys() == {MD}
    assert first["multi_day"]["book_line"] == a.before["multi_day"]["book_line"]  # the line the last tick computed


def test_a_halted_day_and_an_unclean_account_are_said_as_the_ticks_beat_says_them(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "halted", daily_account)
    a.day1()
    a.ticks(a.open2, 0, 5)
    a.eng.day.halted, a.eng.account_clean = True, False
    for light in (False, True):
        st = a.eng._beat_status({"state": "x"}, light=light)
        assert (st["state"], st["halted"], st["account_clean"]) == ("x", True, False)
    a.eng.day = None  # no session started in this process: not known, so not said (second person, fault 2)
    for light in (False, True):
        st = a.eng._beat_status({"state": "x"}, light=light)
        assert "halted" not in st and st["account_clean"] is False


@pytest.mark.parametrize("light", [False, True])
def test_a_beats_status_asks_the_broker_nothing_and_writes_nothing(tmp_path, monkeypatch, light):
    a = _account(tmp_path, monkeypatch, "quiet", daily_account)
    a.day1()
    a.ticks(a.open2, 0, 5)
    a.eng.experiments = LABEL

    def never(*x, **k):
        raise AssertionError("a beat must not ask the broker")

    for name in [n for n in dir(a.broker) if not n.startswith("_") and callable(getattr(a.broker, n))]:
        monkeypatch.setattr(a.broker, name, never)
    lines, rows = len(a.eng.journal.entries()), json.dumps(a.store.tables, default=str, sort_keys=True)
    st = a.eng._beat_status({"state": "flattening" if light else "sending"}, light=light)
    assert set(CARRIED) <= set(st)
    assert len(a.eng.journal.entries()) == lines
    assert json.dumps(a.store.tables, default=str, sort_keys=True) == rows


def test_the_beat_between_two_sales_reads_no_store_and_marks_no_book_line(tmp_path, monkeypatch):
    """A sell-everything has a time budget and its beat comes before every sale: it reports from what the engine holds
    in memory. Nothing is read from the store, no label is built, and the book line is not computed (that journals a
    peak): the tick's own beat does those."""
    a = _account(tmp_path, monkeypatch, "light", daily_account)
    a.day1()
    a.ticks(a.open2, 0, 5)

    def never(*x, **k):
        raise AssertionError("not from the beat between two sales")

    a.eng.official_closes = object()  # as live: a booked close may still wait for its daily bars
    a.eng.experiments, a.eng.book_line = [], None
    for name in ("closes_provisional", "_experiments", "_book_line_marked"):
        monkeypatch.setattr(a.eng, name, never)
    monkeypatch.setattr(a.store, "select", never)
    lines = len(a.eng.journal.entries())
    st = a.eng._beat_status({"state": "flattening"}, light=True)
    assert st["halted"] is False and st["account_clean"] is True and st["reconcile"]["ok"] is True
    assert "book_line" not in st["multi_day"] and "experiments" not in st and "closes_provisional" not in st
    assert a.eng.experiments == [] and a.eng.book_line is None and len(a.eng.journal.entries()) == lines


def _send_with_a_broken_status(tmp_path, monkeypatch, name, before):
    a = _account(tmp_path, monkeypatch, name)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    status = Engine._daily_status

    def broken(self, st, **k):
        if st.get("state") == "sending":
            raise RuntimeError("the status is unreadable")
        return status(self, st, **k)

    monkeypatch.setattr(Engine, "_daily_status", broken)
    if before:
        _as_before(monkeypatch)
    a.ticks(a.open2, SEND, SEND + 1)
    return a


def test_a_status_that_fails_in_the_send_does_what_it_did_before(tmp_path, monkeypatch):
    """Second review of R16-APP-1: a report must change no order, in a fault either. When `_daily_status` itself
    fails inside the send's beat, the pass ends exactly as it did before the fuller beat (same orders, same rows)."""
    a = _send_with_a_broken_status(tmp_path, monkeypatch, "now", before=False)
    b = _send_with_a_broken_status(tmp_path, monkeypatch, "then", before=True)
    assert [o["side"] for o in a.md_orders()] == [o["side"] for o in b.md_orders()]
    assert [x.get("state") for x in a.beats] == [x.get("state") for x in b.beats]
    assert _wrote(a) == _wrote(b)


def test_halted_is_left_out_while_the_day_is_not_started(tmp_path, monkeypatch):
    """Second review: a day whose restore failed part-way (#1532) has `started` False and has not read its halt
    row: "not halted" could be untrue, so the key is left out until the start is complete."""
    a = _account(tmp_path, monkeypatch, "notstarted")
    a.ticks(a.open1, 0, 5)
    assert "halted" in a.eng._beat_status({"state": "sending"})
    a.eng.day.started = False
    assert "halted" not in a.eng._beat_status({"state": "sending"})
    assert "halted" not in a.eng._beat_status({"state": "flattening"}, light=True)
    assert "halted" not in a.eng._status(9)  # round 17: the tick's own beat says it no more than the others
    a.eng.day.halted = True  # stopped since: that is known
    assert a.eng._status(9)["halted"] is True
    a.eng.day.halted, a.eng.day.started = False, True
    assert a.eng._status(9)["halted"] is False


@pytest.mark.parametrize("fails", ["_daily_status", "_beat_status"])
def test_a_status_that_fails_costs_neither_the_beat_nor_the_sale(tmp_path, monkeypatch, fails):
    a = _account(tmp_path, monkeypatch, "sale", daily_account)
    a.day1()
    a.ticks(a.open2, 0, 10)

    def broken(self, st, **k):
        raise RuntimeError("the status is unreadable")

    monkeypatch.setattr(Engine, fails, broken)
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9",
                               "applied_at": None})
    a.eng.apply_commands()
    assert a.sells("B")  # the sale went out
    beats = [b for b in a.beats if b.get("state") == "flattening"]
    if fails == "_daily_status":  # the beat is written all the same, as it was before
        assert beats and beats[0].keys() == {"state", "reason", "closing", "left"}


def test_the_send_is_the_same_with_and_without_the_fuller_beat(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "with")
    _send_days(a)
    _as_before(monkeypatch)
    b = _account(tmp_path, monkeypatch, "without")
    _send_days(b)
    assert [x["state"] for x in a.beats] == [x["state"] for x in b.beats]
    new, old = ([x for x in s.beats if x["state"] == "sending"] for s in (a, b))
    assert new and all("account_clean" in x for x in new) and not any("account_clean" in x for x in old)
    assert [{k: v for k, v in x.items() if k not in ("halted", "account_clean")} for x in new] == old
    assert [o["side"] for o in a.md_orders()] == ["buy"]
    assert _wrote(a) == _wrote(b)


@pytest.mark.parametrize("kind", ["flatten_and_stop", "new_run"])
def test_a_sell_everything_is_the_same_with_and_without_the_fuller_beat(tmp_path, monkeypatch, kind):
    a = _account(tmp_path, monkeypatch, "with", daily_account)
    _sell_everything(a, kind)
    _as_before(monkeypatch)
    b = _account(tmp_path, monkeypatch, "without", daily_account)
    _sell_everything(b, kind)
    assert [x["state"] for x in a.beats] == [x["state"] for x in b.beats]
    new, old = ([x for x in s.beats if x["state"] == "flattening"] for s in (a, b))
    assert new and all(set(CARRIED) <= set(x) for x in new) and not any(set(CARRIED) & set(x) for x in old)
    assert [{k: v for k, v in x.items() if k not in CARRIED} for x in new] == old
    assert a.sells("B") and "B" not in a.broker.pos
    assert _wrote(a) == _wrote(b)


# ------------------------------------------------------------------ the second person's two faults in a63975cf


class Checked(DailyAccount):
    """The daily account with the daily-data checks as the live engine builds them (`daily_entry_checks`, the switch
    unset: the default), over a daily store of its own (empty) and a change log the test can age."""

    def __init__(self, tmp_path, monkeypatch, **kw):
        from kaibot.ingest.sp500_pit import CHANGES

        self.log = tmp_path / "changes.csv"
        self.log.write_text(CHANGES.read_text())  # the committed change log: fresh on the test's days
        super().__init__(tmp_path, monkeypatch, view=False, **kw)

    def engine(self, journal=None) -> Engine:
        from kaibot.engine.__main__ import daily_entry_checks

        eng = super().engine(journal)
        self.checks = daily_entry_checks(self.tmp / "data", env={})
        self.checks.changes = self.log
        eng.daily = ld.for_engine(eng, self.load, rules=[self.rule], entry_checks=self.checks)
        return eng


SLOW = 28  # seconds one write of a data-check event takes (a slow store), on the engine's clock


def _watched(a):
    """Every call of the broker with the clock time it was made at, and a store whose data-check event is slow."""
    a.calls = []

    def timed(name, call):
        def f(*x, **k):
            a.calls.append([name, str(a.clock())])
            return call(*x, **k)
        return f

    for name in [n for n in dir(a.broker) if not n.startswith("_") and callable(getattr(a.broker, n))
                 and n not in ("advance", "clk")]:
        setattr(a.broker, name, timed(name, getattr(a.broker, name)))
    event = a.store.event

    def slow(kind, detail, run_id=None):
        if kind.startswith("data_entry_"):
            a.clock.t += timedelta(seconds=SLOW)
        return event(kind, detail, run_id)

    a.store.event = slow
    return a


def _sale_as_the_checks_change(a, kind):
    """A sell-everything right after the daily store changed under the checks: the next ask of them finds a new block
    (the change log is too old now), journals it and writes its event."""
    a.day1()
    a.ticks(a.open2, 0, 10)
    a.seen = a.eng._status(9)["multi_day"]["data_checks"]
    a.log.write_text("".join(x for x in a.log.read_text().splitlines(True) if not "2026-03" <= x[:10] < "2100"))
    payload = {"amount_usd": 8000, "level": "balanced"} if kind == "new_run" else {}
    a.store.insert("command", {"kind": kind, "payload": payload, "idempotency_key": "k9", "applied_at": None})
    a.eng.apply_commands()
    a.ticks(a.open2, 10, 13)
    a.eng.apply_commands()
    a.ticks(a.open2, 13, 20)


def _stale(rows) -> list:
    return [r for r in rows if "universe_stale" in json.dumps(r, default=str)]


@pytest.mark.parametrize("kind", ["flatten_and_stop", "new_run"])
def test_the_beat_between_two_sales_does_not_ask_the_daily_data_checks(tmp_path, monkeypatch, kind):
    """Second person, fault 1. With the checks on (the live default) the beat between two sales asked them: a read of
    the daily store, a journal line and an event for a new block, inside the sale's time budget. It reports the
    checks as the last full beat saw them; the run is the one without the fuller beat (c224f23a), to the second of
    every broker call."""
    a = _watched(_account(tmp_path, monkeypatch, "with", Checked))
    _sale_as_the_checks_change(a, kind)
    _as_before(monkeypatch)
    b = _watched(_account(tmp_path, monkeypatch, "without", Checked))
    _sale_as_the_checks_change(b, kind)
    assert a.sells("B") and "B" not in a.broker.pos
    for s in (a, b):  # the new block is real: the next tick's own beat says it, in both runs
        assert _stale(s.store.tables["event"]) and _stale(s.eng.journal.entries(kinds=("md_data_block",)))
    assert a.calls == b.calls
    assert _wrote(a) == _wrote(b)
    new = [x for x in a.beats if x["state"] == "flattening"]
    assert new and all(x["multi_day"]["data_checks"] == a.seen for x in new)  # as the last full beat saw them
    assert not _stale(a.seen) and all(x["multi_day"]["as_of"] for x in new)


def test_the_beat_between_two_sales_asks_nothing_of_the_checks_or_the_journal(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "light", Checked)
    a.day1()
    a.ticks(a.open2, 0, 5)
    seen = a.eng._status(4)["multi_day"]

    def never(*x, **k):
        raise AssertionError("not from the beat between two sales")

    for name in ("data_block", "status", "_entries", "standing", "event"):
        monkeypatch.setattr(a.eng.daily, name, never)
    for name in ("market_blocks", "market_findings", "stock_blocks", "status", "_bars"):
        monkeypatch.setattr(a.checks, name, never)
    for name in ("append", "entries"):
        monkeypatch.setattr(a.eng.journal, name, never)
    for name in [n for n in dir(a.store) if not n.startswith("_") and callable(getattr(a.store, n))]:
        monkeypatch.setattr(a.store, name, never)
    st = a.eng._beat_status({"state": "flattening"}, light=True)
    assert st["multi_day"].pop("as_of") and st["multi_day"] == seen and st["multi_day"] is not seen
    assert st["reconcile"]["ok"] is True and st["halted"] is False


def test_a_beat_between_two_sales_before_any_full_beat_has_no_multi_day_block(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "first", Checked)
    a.day1()
    a.ticks(a.open2, 0, 5)
    a.restart()
    st = a.eng._beat_status({"state": "flattening"}, light=True)
    assert "multi_day" not in st and st["account_clean"] is True


def test_halted_is_left_out_until_todays_session_is_started_here(tmp_path, monkeypatch):
    """Second person, fault 2. A daily stop of today, a restart, then a sell-everything before the first tick: the
    beat said `halted: false`, since the day is not restored yet. It says nothing; likewise before today's start in a
    process that still holds yesterday's day."""
    a = _account(tmp_path, monkeypatch, "halt", daily_account)
    a.day1()
    a.ticks(a.open2, 0, 10)
    a.eng.day.halted = True
    a.store.insert("halt", {"run_id": a.rid, "kind": "daily_stop", "reason": "day P&L reached -2%",
                            "session": DAY2}, returning=False)
    assert a.eng._beat_status({"state": "x"}, light=True)["halted"] is True  # today's session: said
    a.restart()
    a.eng.on_progress = lambda st: a.beats.append(dict(st))
    assert a.eng.day is None
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9",
                               "applied_at": None})
    a.eng.apply_commands()
    beats = [b for b in a.beats if b.get("state") == "flattening"]
    assert a.sells("B") and beats and not any("halted" in b for b in beats)
    assert all(b["account_clean"] is a.eng.account_clean for b in beats)


def test_halted_is_left_out_before_todays_session_start(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "early", daily_account)
    a.day1()
    a.eng.day.halted = True  # yesterday's daily stop, in a process that ran through the night
    assert a.eng._beat_status({"state": "x"}, light=True)["halted"] is True  # still that session's day
    a.clock.t = a.open2 - timedelta(minutes=20)
    for light in (False, True):
        assert "halted" not in a.eng._beat_status({"state": "x"}, light=light)
    a.ticks(a.open2, 0, 2)  # today's session is started: said again, and a stop of yesterday is not today's
    assert a.eng._beat_status({"state": "x"}, light=True)["halted"] is False
