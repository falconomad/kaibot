"""Migration 0130 (audit loop, round 19, R19-APP-1): every outage of the engine is said, once.

The check-ins are moved by hand (only their time and state count here), minute by minute, as pg_cron runs the notifier. Times are
New York's; the day of the finding is a full session."""

# ruff: noqa: E501  (the SQL and the expected values read best whole)
from __future__ import annotations

import json
from pathlib import Path

from test_push_notifications_sql import DEC_1209, DEVICE, SEED, _ev, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0130_every_outage_is_said.sql"
DAY = "2026-12-09"
OFF, DUE = "kaibo is not running", "Orders are due and kaibo is not running"


def et(hm: str, day: str = DAY) -> str:
    return f"('{day} {hm}'::timestamp at time zone 'America/New_York')"


def play(story: list[tuple[str, str, str]], *before: str, day: str = DAY) -> list[tuple[str, str]]:
    """`story`: (from, to, what the check-in says in these minutes: a state, or "-" for none). Each minute as in production: the
    check-in, the dead-man's look at it (it keeps since when the engine fails), the notifier. What was sent: (minute, title)."""
    steps = []
    for a, b, state in story:
        d, m, end = (a[:10], a[11:], b) if len(a) > 5 else (day, a, b)
        beat = "" if state == "-" else f"update kaibot.heartbeat set ts = m, detail = '{{\"state\": \"{state}\"}}' where process = 'engine';"
        steps.append(f"""do $$ declare m timestamptz; begin
          for m in select generate_series({et(m, d)}, {et(end, d)} - interval '1 minute', '1 minute') loop
            {beat} perform kaibot.deadman_watch(m); perform kaibot.notify_tick(m); end loop; end $$;""")
    out = psql("begin;\n" + SEED + DEVICE + "\n".join([*before, *steps]) + """
      select coalesce(jsonb_agg(jsonb_build_array(to_char(m.created_at at time zone 'America/New_York', 'HH24:MI'), m.title) order by m.id), '[]')
        from kaibot.notify_message m where m.key like 'silent%' and m.key not like '%:old';
      rollback;""")
    return [tuple(x) for x in json.loads(out.splitlines()[-1])]


@needs_pg
def test_a_second_outage_on_the_same_day_is_said():
    """The finding's day (15:30, 16:00 and 20:30 there are the owner's time): off, back, off again."""
    assert play([("09:30", "09:31", "trading"), ("09:31", "10:00", "-"), ("10:00", "14:30", "trading"), ("14:30", "16:00", "-")]) == [("09:34", OFF), ("14:33", OFF)]


@needs_pg
def test_one_outage_is_said_once():
    # down until the close, and up to the end of the day
    assert play([("09:30", "10:00", "trading"), ("10:00", "16:30", "-")]) == [("10:03", OFF)]
    # stale, started again but failing at every pass, stale again, starting and stopped: kaibo never ran in between
    down = [("09:30", "10:00", "trading"), ("10:00", "11:00", "-"), ("11:00", "12:00", "error"), ("12:00", "13:00", "-"), ("13:00", "13:01", "starting"),
            ("13:01", "13:02", "preparing"), ("13:02", "13:03", "stopped"), ("13:03", "14:00", "-")]
    assert play(down) == [("10:03", OFF)]
    # it ran again, and then failed; the check-in moves on each minute
    assert play([*down[:2], ("11:00", "12:00", "trading"), ("12:00", "15:00", "error")]) == [("10:03", OFF), ("12:03", OFF)]
    # an outage that goes on is said again on the next trading day only
    assert play([("09:30", "10:00", "trading"), ("10:00", "16:30", "-"), ("2026-12-10 09:00", "16:30", "-")]) == [("10:03", OFF), ("09:30", OFF)]
    # stopped as planned: nothing, before and after
    stop = f"insert into kaibot.planned_stop (ts, until) values ({et('09:59')}, null);"
    assert play([("09:30", "10:00", "trading"), ("10:00", "12:00", "-")], stop) == []


@needs_pg
def test_an_engine_that_comes_and_goes_is_said_every_half_hour_at_most():
    flap = [x for h in ("10", "11") for q in range(0, 60, 6) for x in ((f"{h}:{q:02d}", f"{h}:{q + 1:02d}", "trading"), (f"{h}:{q + 1:02d}", f"{h}:{q + 5:02d}", "-"), (f"{h}:{q + 5:02d}", f"{int(h) + (q == 54)}:{(q + 6) % 60:02d}", "trading"))]
    got = [m for m, _ in play(flap)]
    mins = [int(m[:2]) * 60 + int(m[3:]) for m in got]
    assert 3 <= len(got) <= 4 and all(b - a >= 30 for a, b in zip(mins, mins[1:], strict=False))
    # the second one began within the half hour and goes on: it is said when that is over
    assert play([("10:00", "10:01", "trading"), ("10:01", "10:06", "-"), ("10:06", "10:15", "trading"), ("10:15", "12:00", "-")]) == [("10:04", OFF), ("10:34", OFF)]


@needs_pg
def test_orders_are_due_is_said_for_each_outage_in_the_window():
    dec = _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209)
    assert play([("15:30", "15:47", "trading"), ("15:47", "15:52", "-"), ("15:52", "15:55", "trading"), ("15:55", "16:10", "-")], dec) == [("15:50", OFF), ("15:50", DUE), ("15:58", DUE)]
    assert play([("15:30", "15:40", "trading"), ("15:40", "15:52", "-"), ("15:52", "16:00", "error")], dec) == [("15:43", OFF), ("15:50", DUE)]


@needs_pg
def test_what_was_said_under_the_old_key_counts_on_the_day_it_is_applied():
    old = "".join(f"insert into kaibot.notify_message (key, category, title, body, url, created_at) values ('{k}:{DAY}', 'safety', 'before', '', '/safety', {et('10:03')});" for k in ("silent", "silent-send"))
    dec = _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209)
    beat = f"update kaibot.heartbeat set ts = {et('10:00')} where process = 'engine';"
    # still the same outage: nothing more; and another one, once kaibo has been seen running, is said
    assert play([("11:00", "16:00", "-")], dec, beat, old) == [("10:03", "before")] * 2
    assert play([("11:00", "12:00", "-"), ("12:00", "13:00", "trading"), ("13:00", "15:00", "-")], beat, old)[2:] == [("13:03", OFF)]


@needs_pg
def test_each_outage_has_its_own_tag_and_nobody_may_call_it():
    """With the first one's tag a phone puts it in that one's place without a sound (pwa/sw.ts has no `renotify`); at most 32 signs (Topic)."""
    beat = "update kaibot.heartbeat set ts = {}, detail = '{{\"state\": \"trading\"}}' where process = 'engine'; select kaibot.notify_tick({});"
    out = psql("begin;\n" + SEED + DEVICE + beat.format(et("10:00"), et("10:00")) + f"select kaibot.notify_tick({et('10:05')});" + beat.format(et("12:00"), et("12:00")) + f"select kaibot.notify_tick({et('12:05')});"
               + "select count(distinct tag) || ' ' || (max(length(tag)) + length('send-') <= 32) from kaibot.notify_message where key like 'silent:%';\nrollback;")
    assert out.splitlines()[-1] == "2 true"
    assert psql("select has_function_privilege(r, 'kaibot.notify_due(timestamptz)', 'execute') from unnest(array['anon', 'authenticated']) r;").split() == ["f"] * 2


def test_the_file():
    s = FILE.read_text().lower()
    assert not [w for w in ("delete from", "drop ", "truncate") if w in s]
    assert "lock_timeout = '5s'" in s and "0130 needs 0129" in s
