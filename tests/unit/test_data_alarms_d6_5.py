"""#1526 (audit 6, D6-5): a mass vendor revision holds the store (no fetch-complete marker until a person confirms),
and the revision, second-source and holdings checks reach an alarm (data_alarms.night_alarms -> a /fail ping)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from daily_helpers import load_script
from test_revisions_1236 import DAYS, NOW, REQS, K, Vendor, args

from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms as da

ET = ZoneInfo("America/New_York")


def _mass_revision(fd, root):
    api = Vendor()
    assert fd.download(args(), api, REQS, root, NOW) == 0
    assert db.read_complete(root)["through"] == K.isoformat()
    past = [d for d in DAYS if d <= K][-40:-10]
    api.revise = {(s, d): 1.0 for s in ("AAA", "BBB") for d in past}
    api.upto = date(2026, 12, 11)
    return api


def test_d6_5_a_mass_revision_is_held_not_marked_complete_until_confirmed(tmp_path, capsys):
    fd = load_script()
    root = tmp_path / "daily"
    api = _mass_revision(fd, root)
    nxt = NOW + timedelta(days=1)
    assert fd.download(args(), api, REQS, root, nxt) == da.HOLD_EXIT
    assert db.read_complete(root)["through"] == K.isoformat(), "the revised store must not be marked complete"
    hold = da.active_hold(root)
    assert hold is not None and hold["values"] > db.REVISION_ALARM and set(hold["keys"]) == {"AAA", "BBB"}
    out = capsys.readouterr().out
    assert "HELD" in out and "NOT MARKED COMPLETE" in out and "--confirm-revisions" in out
    # the next run sees no new revision, but the hold stays until a person confirms it
    assert fd.download(args(), api, REQS, root, nxt + timedelta(minutes=30)) == da.HOLD_EXIT
    assert db.read_complete(root)["through"] == K.isoformat()
    # a run that is not full never writes the marker anyway: it warns and exits 0
    assert fd.download(args(symbols="AAA", pit_universe=False), api, REQS, root, nxt + timedelta(minutes=40)) == 0
    assert fd.main(["--data", str(tmp_path), "--confirm-revisions"], now=nxt + timedelta(hours=1)) == 0
    assert da.active_hold(root) is None
    assert fd.download(args(), api, REQS, root, nxt + timedelta(hours=2)) == 0
    assert db.read_complete(root)["through"] == "2026-12-11"


def test_d6_5_a_few_revisions_do_not_hold(tmp_path):
    fd = load_script()
    root = tmp_path / "daily"
    api = Vendor()
    assert fd.download(args(), api, REQS, root, NOW) == 0
    api.revise = {("AAA", [d for d in DAYS if d <= K][-30]): 55.0}
    api.upto = date(2026, 12, 11)
    assert fd.download(args(), api, REQS, root, NOW + timedelta(days=1)) == 0
    assert da.active_hold(root) is None and db.read_complete(root)["through"] == "2026-12-11"


def test_d6_5_an_unreadable_hold_file_holds(tmp_path):
    root = tmp_path / "daily"
    da.hold_path(root).parent.mkdir(parents=True)
    da.hold_path(root).write_text("{not json")
    assert da.active_hold(root) is not None
    assert da.confirm_hold(root, NOW) is not None and da.active_hold(root) is None


def at(d: date, h: int = 21) -> datetime:
    """The night job's run on session `d`: h:30 ET (UTC, as the scripts pass it)."""
    return datetime(d.year, d.month, d.day, h, 30, tzinfo=ET).astimezone(UTC)


def test_d6_5_the_hold_alarm_is_sent_once_per_hold(tmp_path):
    root = tmp_path / "daily"
    da.hold_on_alarm(root, {"verdict": "ALARM", "values": 18000, "keys": ["AAA"] * 1, "alarm_above": 20}, NOW)
    first = da.night_alarms(root, NOW, "", "", revisions_only=True)
    assert len(first) == 1 and "HELD" in first[0] and "18000" in first[0]
    assert da.night_alarms(root, NOW + timedelta(minutes=30), "", "", revisions_only=True) == []


def test_d6_5_second_source_and_holdings_warn_raise_one_alarm_a_night(tmp_path):
    root = tmp_path / "daily"
    n1 = at(date(2026, 12, 15))
    got = da.night_alarms(root, n1, "WARN: 300 closes differ for 2026-12-14", "OK: holdings match")
    assert got == ["second_source: WARN: 300 closes differ for 2026-12-14"]
    assert da.night_alarms(root, n1 + timedelta(minutes=40), "WARN: 300 closes differ", "OK: x") == []
    got = da.night_alarms(root, at(date(2026, 12, 16)), "OK: 500 compared", "WARN: NEWCO held, not in our list")
    assert got == ["holdings: WARN: NEWCO held, not in our list"]
    assert da.night_alarms(root, at(date(2026, 12, 17)), "OK: 500 compared", "OK: holdings match") == []


def test_d6_5_a_source_unavailable_three_nights_in_a_row_is_an_alarm(tmp_path):
    root = tmp_path / "daily"
    nights = [date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 14)]  # Thu, Fri, Mon: the weekend is no gap
    got = []
    for d in nights:
        got += da.night_alarms(root, at(d, 21), "UNAVAILABLE: no bars for the session", "OK: x")
        got += da.night_alarms(root, at(d, 22), "UNAVAILABLE: no bars for the session", "OK: x")  # a re-run
    assert len(got) == 1 and got[0].startswith("second_source: UNAVAILABLE on 3 nights in a row")
    state = json.loads((root / da.STATE).read_text())
    assert state["second_source"]["missing_nights"] == 3
    # an answer resets the count; a missed night (no run) breaks the run of nights
    assert da.night_alarms(root, at(date(2026, 12, 15)), "OK: 500", "OK: x") == []
    for d in (date(2026, 12, 16), date(2026, 12, 18), date(2026, 12, 21)):
        assert da.night_alarms(root, at(d), "UNAVAILABLE: x", "OK: x") == []


def test_d6_5_a_check_that_printed_nothing_counts_as_not_run(tmp_path):
    root = tmp_path / "daily"
    got = []
    for d in (date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)):
        got += da.night_alarms(root, at(d), "OK: 1", "")
    assert len(got) == 1 and got[0].startswith("holdings: UNREADABLE on 3 nights")


def _sessions(first: date, last: date) -> list[date]:
    from kaibot.ingest import nyse_sessions as ns

    return ns.sessions(first, last)


def night(root, t: datetime, second: str, holdings: str = "OK: x", delivered: bool = True) -> list[str]:
    """One run as fetch_daily.sh does it: the alarm lines, then `delivered`: their ping arrived."""
    got = da.night_alarms(root, t, second, holdings)
    if got and delivered:
        da.outages_delivered(root)
    return got


def test_d8_9_a_source_that_stays_away_is_said_once_in_four_weeks(tmp_path):
    """#2051: four weeks of nights without the second source: said on the third, and not again. An answer ends the
    outage; the next one is said again on its third night."""
    root = tmp_path / "daily"
    nights = _sessions(date(2026, 11, 23), date(2026, 12, 18))
    said = [i for i, d in enumerate(nights, 1) if night(root, at(d), "UNAVAILABLE: HTTP 429")]
    assert said == [3]
    got = da.night_alarms(root, at(date(2026, 12, 21)), "WARN: 2 close(s) differ", "OK: x")
    assert got == ["second_source: WARN: 2 close(s) differ"]
    said = [d.day for d in _sessions(date(2026, 12, 22), date(2026, 12, 31))
            if night(root, at(d), "UNAVAILABLE: HTTP 429")]
    assert said == [24]


def test_2051_a_long_outage_is_said_again_every_28_days(tmp_path):
    """The alarm is not lost for good after the first message: from Mon 23 Nov the source never answers."""
    root = tmp_path / "daily"
    said = [d for d in _sessions(date(2026, 11, 23), date(2027, 3, 31))
            if [t for t in night_runs(d) if night(root, t, "UNAVAILABLE: HTTP 429")]]
    assert said == [date(2026, 11, 25), date(2026, 12, 23), date(2027, 1, 20), date(2027, 2, 17), date(2027, 3, 17)]


def test_2051_an_outage_is_not_said_until_its_ping_was_delivered(tmp_path):
    """QA on #2109: no ping address on night 3, or the send failed: it is tried every night until one arrives."""
    root = tmp_path / "daily"
    nights = _sessions(date(2026, 12, 1), date(2026, 12, 18))
    tried = [i for i, d in enumerate(nights, 1)
             if night(root, at(d), "UNAVAILABLE: HTTP 429", delivered=i >= 6)]
    assert tried == [3, 4, 5, 6]


def test_2051_a_later_ping_without_the_outage_does_not_record_it(tmp_path):
    """The first run's ping with the outage failed; the second run's ping is only about the holdings."""
    root = tmp_path / "daily"
    for d in (date(2026, 12, 1), date(2026, 12, 2)):
        assert night(root, at(d), "UNAVAILABLE: x") == []
    first, second = night_runs(date(2026, 12, 3))
    assert len(night(root, first, "UNAVAILABLE: x", delivered=False)) == 1
    assert night(root, second, "UNAVAILABLE: x", "WARN: NEWCO held") == ["holdings: WARN: NEWCO held"]
    assert len(night(root, at(date(2026, 12, 4)), "UNAVAILABLE: x")) == 1  # still to be said
    assert night(root, at(date(2026, 12, 7)), "UNAVAILABLE: x") == []


def test_d8_9_nights_the_mac_was_off_do_not_make_it_a_new_outage(tmp_path):
    """The source never answered in between, so nothing new is to be said."""
    root = tmp_path / "daily"
    said = []
    for d in (*_sessions(date(2026, 12, 1), date(2026, 12, 4)), *_sessions(date(2026, 12, 14), date(2026, 12, 22))):
        if night(root, at(d), "OK: x", "UNREADABLE: download failed"):
            said.append(d.day)
    assert said == [3]


def test_2051_an_outage_of_the_older_release_is_said_once_more(tmp_path):
    """Its state file does not tell whether a ping arrived (by #2042 the Mac had no address on 22 Dec)."""
    root = tmp_path / "daily"
    p = root / da.STATE
    p.parent.mkdir(parents=True)
    old = {"night": "2026-12-21", "verdict": "UNAVAILABLE", "alarmed": False, "missing_nights": 4}
    p.write_text(json.dumps({"at": at(date(2026, 12, 21)).isoformat(), "second_source": old}))
    said = [d.day for d in _sessions(date(2026, 12, 22), date(2026, 12, 31))
            if night(root, at(d), "UNAVAILABLE: HTTP 429")]
    assert said == [22]


def night_runs(session: date) -> list[datetime]:
    """The night job's two runs of a session: 21:15 and, in the next New York day, 01:45 ET."""
    first = datetime(session.year, session.month, session.day, 21, 15, tzinfo=ET)
    return [first.astimezone(UTC), (first + timedelta(hours=4, minutes=30)).astimezone(UTC)]


def test_d9_3_the_two_runs_of_a_night_are_one_night(tmp_path):
    """Christmas weeks, the source away from Mon 21 Dec: said on the third evening (it was the second), once."""
    from kaibot.ingest import nyse_sessions as ns

    root = tmp_path / "daily"
    said = []
    for d in ns.sessions(date(2026, 12, 21), date(2027, 1, 5)):
        for i, t in enumerate(night_runs(d)):
            if night(root, t, "UNAVAILABLE: HTTP 429"):
                said.append((d.isoformat(), i))
    assert said == [("2026-12-23", 0)]  # night 3


def test_d9_3_a_warning_is_said_at_the_first_run_of_every_night(tmp_path):
    root = tmp_path / "daily"
    for d in (date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)):
        got = [len(da.night_alarms(root, t, "WARN: 2 close(s) differ", "OK: x")) for t in night_runs(d)]
        assert got == [1, 0]  # was [1, 1], then [0, 1]: 4.5 hours late


def test_d9_3_the_holiday_night_is_not_a_new_night(tmp_path):
    root = tmp_path / "daily"
    said = [len(da.night_alarms(root, t, "WARN: 2 close(s) differ", "OK: x"))
            for d in (date(2026, 12, 24), date(2026, 12, 25)) for t in night_runs(d)]
    assert said == [1, 0, 0, 0]  # Fri 25 Dec asks for Thursday's session again


def test_d9_3_a_state_file_of_the_older_release_hides_nothing(tmp_path):
    """Written at 01:45 ET on 23 Dec under that New York date, with the alarm sent: the evening of the 23rd is new."""
    root = tmp_path / "daily"
    p = root / da.STATE
    p.parent.mkdir(parents=True)
    old = {"night": "2026-12-23", "verdict": "WARN", "alarmed": True, "missing_nights": 0}
    p.write_text(json.dumps({"at": night_runs(date(2026, 12, 22))[1].isoformat(), "second_source": old}))
    got = da.night_alarms(root, night_runs(date(2026, 12, 23))[0], "WARN: 2 close(s) differ", "OK: x")
    assert got == ["second_source: WARN: 2 close(s) differ"]
