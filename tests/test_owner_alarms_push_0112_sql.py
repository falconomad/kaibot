"""Migration 0112 (audit 8 O9-1, #2090): what stops a decision, and what fails on the Mac at night, reaches her phone.

Until now a store held for a person, a decision never taken, a failed fetch, a failed nightly job and the Mac's alarms
being off showed on the dashboard only. One notification per cause and day; what needs nobody at night waits for the end
of the quiet hours. The payloads are the ones the engine writes (live_daily._late, _decision_lost, fetch.py,
mac_report.py). On the scratch Postgres (KAIBOT_TEST_PG), never Supabase."""

# ruff: noqa: E501
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_push_notifications_sql import _ev, needs_pg, owner, psql, run  # noqa: F401  (owner: an autouse fixture)

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "migrations" / "0112_owner_alarms_push.sql"
QUIET = "update kaibot.notify_device set quiet_from = '22:00', quiet_until = '07:00', tz = 'Europe/Berlin';"
LATE = {"session": "2026-12-23", "deadline": "2026-12-24T08:30:00+00:00", "strategy": "trend_momentum", "why": "the marker is missing"}
HELD = {**LATE, "why": "the daily prices are held for a person's check", "held": True}
LOST = {"run_id": 1, "strategy": "trend_momentum", "session": "2026-12-29", "fill_session": "2026-12-30", "why": "no daily prices within 5 sessions", "noted_at": "2026-12-30T21:00:00+00:00"}
JOB = {"at": "2026-12-24T02:20:00Z", "failed": ["backup", "fetch_daily"], "why": ["offbox_permission", "prices_held"]}


def _said(steps, ticks, extra=""):
    return [(m["key"].split(":")[1], m["title"], f"{datetime.fromisoformat(m['not_before']).astimezone(UTC):%Y-%m-%dT%H:%M}") for m in run(steps, ticks, extra)]


def test_the_file_replaces_only_what_it_says():
    s = "\n".join(ln for ln in M.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()
    assert not re.search(r"\b(drop|truncate|delete from|alter table|cron\.schedule|cron\.unschedule)\b", s)
    assert re.findall(r"create or replace function ([\w.]+)", s) == [
        "kaibot.notify_owner_alarm", "kaibot.notify_date", "kaibot.notify_handle", "kaibot.notify_safety_text", "public.kb_health"]


@needs_pg
def test_a_held_store_is_said_once_a_day_whoever_tells_it():
    steps = [_ev("2026-12-24 02:20:00+00", "daily_job_failed", {**JOB, "failed": ["fetch_daily"]}),
             _ev("2026-12-24 03:00:00+00", "daily_fetch_failed", {"rc": 4, "held": "Alpaca changed 24 past values"}),
             _ev("2026-12-24 08:31:00+00", "multi_day_data_late", HELD), _ev("2026-12-24 08:32:00+00", "multi_day_data_late", HELD)]
    got = _said(steps, ["2026-12-24 02:21:00+00", "2026-12-24 08:33:00+00"], QUIET)
    assert got == [("held", "Daily prices are on hold: a person has to look", "2026-12-24T06:00")]  # met at 03:21 in Berlin: at 07:00, well before the send window
    assert _said(steps[2:], ["2026-12-24 08:33:00+00"], QUIET)[0][2] == "2026-12-24T08:33"  # the engine's own word: at once
    two = _said([_ev("2026-12-24 08:31:00+00", "multi_day_data_late", HELD)], ["2026-12-24 08:32:00+00"]) \
        + _said([_ev("2026-12-28 08:31:00+00", "multi_day_data_late", HELD)], ["2026-12-28 08:32:00+00"])
    assert len(two) == 2  # still held on another day: said again


@needs_pg
def test_late_prices_and_a_lost_decision():
    msgs = run([_ev("2026-12-24 08:31:00+00", "multi_day_data_late", LATE), _ev("2026-12-30 21:00:00+00", "multi_day_decision_lost", LOST)],
               ["2026-12-30 21:01:00+00"], QUIET)
    assert [(m["title"], m["body"], m["category"], m["url"]) for m in msgs] == [
        ("No daily prices yet: kaibo cannot decide", "kaibo tries again by itself. Without them it makes no new decision.", "safety", "/safety"),
        ("A decision was never taken", "Its orders for Wed 30 Dec were never sent. It was not taken within 5 sessions.", "safety", "/safety")]


def _whys() -> list[str]:
    """Every reason the engine can give, from its source: a new one fails the test below until 0112's words know it."""
    src = (ROOT / "src/kaibot/engine/live_daily.py").read_text()
    calls = re.findall(r"self\._decision_lost\((.*?)\)\n", src, re.S)
    assert len(calls) == 1
    return [w.replace("{DECISION_LOOKBACK}", "5") for w in re.findall(r'f?"([^"]+)"', calls[0])]


SAYS = {"a newer decision day replaced it": "A newer decision day has taken its place.",
        "no daily prices within 5 sessions": "It was not taken within 5 sessions."}


def test_every_reason_of_the_engine_has_its_sentence():
    assert sorted(_whys()) == sorted(SAYS)


@needs_pg
@pytest.mark.parametrize("why", [*SAYS, "something new", None])
@pytest.mark.parametrize("now, first", [
    ("2026-12-30 14:36:00+00", "Its orders for Wed 23 Dec were never sent."),  # the Mac was off for a week
    ("2026-12-23 21:01:00+00", "Its orders for Wed 23 Dec were never sent."),  # a minute after that day's close
    ("2026-12-23 14:36:00+00", "It sends no orders on Wed 23 Dec.")])
def test_a_lost_decision_says_its_own_reason_and_never_a_past_day_as_to_come(why, now, first):
    p = {**LOST, "session": "2026-12-22", "fill_session": "2026-12-23", "why": why}
    (m,) = run([_ev(now, "multi_day_decision_lost", p)], [now])
    assert m["body"] == f"{first} {SAYS.get(why, 'Safety has the entry in its log.')}"


@needs_pg
@pytest.mark.parametrize("fill, now, first", [
    ("2026-12-24", "2026-12-24 18:01:00+00", "Its orders for Thu 24 Dec were never sent."),  # the early close, 13:00 New York
    ("2026-12-24", "2026-12-24 17:59:00+00", "It sends no orders on Thu 24 Dec."),
    ("not a date", "2026-12-24 18:01:00+00", ""), (None, "2026-12-24 18:01:00+00", "")])
def test_a_lost_decisions_day_on_a_half_day_and_unread(fill, now, first):
    (m,) = run([_ev(now, "multi_day_decision_lost", {**LOST, "fill_session": fill})], [now])
    assert m["body"] == f"{first} It was not taken within 5 sessions.".strip()


@needs_pg
@pytest.mark.parametrize("closed, failed, body", [
    ([], {"AAPL": "403 refused"}, "Not sold: AAPL."), (["KO"], {"AAPL": "x", "MSFT": "y"}, "Not sold: AAPL, MSFT."),
    ([], {"positions": "timeout"}, "The holdings could not be read.")])
def test_a_sale_the_watchdog_could_not_make_is_said(closed, failed, body):
    (m,) = run([_ev("2026-12-23 20:55:30+00", "watchdog_flatten", {"closed": closed, "failed": failed})], ["2026-12-23 20:56:00+00"])
    assert (m["title"], m["body"]) == ("The watchdog could not finish at the close", body)


@needs_pg
def test_what_the_mac_finds_at_night_waits_for_the_morning():
    got = _said([_ev("2026-12-24 02:20:00+00", "daily_job_failed", JOB), _ev("2026-12-24 02:20:00+00", "mac_alarms_off", {"checks": ["engine", "daily", "release"]}),
                 _ev("2026-12-24 02:20:00+00", "daily_job_failed", {"failed": ["av_earnings"], "why": []})], ["2026-12-24 02:21:00+00"], QUIET)
    assert got == [("held", "Daily prices are on hold: a person has to look", "2026-12-24T06:00"),
                   ("backup", "Last night's backup failed", "2026-12-24T06:00"),  # 07:00 in Berlin
                   ("alarms", "The Mac's alarms are off", "2026-12-24T06:00"),
                   ("job", "A nightly job on the Mac failed", "2026-12-24T06:00")]
    late = _said([_ev("2026-12-24 21:30:00+00", "mac_alarms_off", {})], ["2026-12-24 21:31:00+00"], QUIET)
    assert late == [("alarms", "The Mac's alarms are off", "2026-12-25T06:00")]  # 22:31 in Berlin: the next morning
    assert _said([_ev("2026-12-24 12:00:00+00", "mac_alarms_off", {})], ["2026-12-24 12:01:00+00"], QUIET)[0][2] == "2026-12-24T12:01"
    assert _said([_ev("2026-12-24 02:20:00+00", "mac_alarms_off", {})], ["2026-12-24 02:21:00+00"])[0][2] == "2026-12-24T02:21"  # no quiet hours set


@needs_pg
@pytest.mark.parametrize("checks, title, body", [
    (["engine", "daily", "release"], "The Mac's alarms are off", "If something fails there, no alarm of its own goes out. Safety says how to switch them on."),
    (["release", "engine"], "Some of the Mac's alarms are off", "No alarm goes out when these fail: kaibo itself, updates of kaibo. Safety says how to switch them on."),
    (["daily"], "Some of the Mac's alarms are off", "No alarm goes out when these fail: the nightly job. Safety says how to switch them on."),
    (["new"], "The Mac's alarms are off", "Safety says which ones and how to switch them on."), (None, "The Mac's alarms are off", "Safety says which ones and how to switch them on.")])
def test_the_macs_alarms_say_which_are_off_once_a_day(checks, title, body):
    msgs = run([_ev(f"2026-12-24 {h}:00:00+00", "mac_alarms_off", {"checks": checks}) for h in ("12", "13")], ["2026-12-24 12:01:00+00", "2026-12-24 13:01:00+00"])
    assert [(m["title"], m["body"]) for m in msgs] == [(title, body)]


@needs_pg
@pytest.mark.parametrize("payload", [{}, {"checks": 3}, {"failed": "backup"}, {"failed": None, "why": 3}, {"fill_session": "not a date"}, {"held": None}])
@pytest.mark.parametrize("kind", ["daily_job_failed", "multi_day_decision_lost", "multi_day_data_late", "daily_fetch_failed", "mac_alarms_off"])
def test_an_odd_payload_never_costs_the_notification(kind, payload):
    msgs = run([_ev("2026-12-24 12:00:00+00", kind, payload)], ["2026-12-24 12:01:00+00"])
    assert len(msgs) == 1 and msgs[0]["title"] and msgs[0]["body"] and msgs[0]["status"] == "pending"


@needs_pg
def test_a_normal_night_says_nothing():
    """The 03:15 and 07:45 runs of an ordinary night write no such event; the engine's own fetch that works does not either."""
    assert run([_ev("2026-12-24 02:20:00+00", "daily_fetch", {"state": "finished"}), _ev("2026-12-24 02:21:00+00", "engine_start", {})],
               ["2026-12-24 02:22:00+00", "2026-12-24 08:35:00+00"]) == []


@needs_pg
@pytest.mark.parametrize("closed, title, body", [
    ([], "kaibo was silent at the close", "The watchdog sold nothing. The holdings stay as they are until kaibo is back."),
    (["AAPL", "KO"], "The watchdog sold day-trade shares", "AAPL, KO"),
    (None, "The watchdog acted at the close", "Safety has what is known of it.")])  # 0128 (R17-APP-4): never an empty body
def test_the_watchdog_says_sold_only_when_it_sold(closed, title, body):
    p = {"failed": {}, "kept": {"MSFT": 5}, **({} if closed is None else {"closed": closed})}
    (m,) = run([_ev("2026-12-23 20:55:30+00", "watchdog_flatten", p)], ["2026-12-23 20:56:00+00"])
    assert (m["title"], m["body"]) == (title, body)


@needs_pg
def test_rights():
    for role in ("anon", "authenticated", "service_role"):
        for f in ("kaibot.notify_owner_alarm(bigint, text, jsonb, timestamptz, text)", "kaibot.notify_date(text)"):
            assert psql(f"select has_function_privilege('{role}', '{f}', 'execute')").splitlines()[-1] == "f", (role, f)
    assert psql("select has_function_privilege('anon', 'public.kb_health()', 'execute'), "
                "has_function_privilege('authenticated', 'public.kb_health()', 'execute')").splitlines()[-1] == "f|t"
