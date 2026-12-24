"""#1526 (audit 6, D6-5): the night's data alarms reach someone who acts, instead of a JSON file nothing reads.

Audit 4 asked for three outside checks of the daily store, and all three ended in a report file and a log line:

- revisions (#1236, `daily_bars.write_revisions_report`, check/revisions.json): the vendor changed stored bars. Above
  `daily_bars.REVISION_ALARM` changed values (verdict ALARM; since #2024 without the vendor's nightly settling of
  recent volumes, `daily_bars.routine_revision`) the revised store was still marked complete and the
  engine decided on it that evening.
- the second source (#1237, `price_crosscheck`, check/second_source.json): Massive's closes against ours.
- the index holdings (#1238, `index_holdings`, universe/holdings_check.json): a fund's holdings against the committed
  S&P 500 membership.

What happens now:

- A revision ALARM puts a HOLD on the store (`hold_on_alarm`, <daily>/check/revisions_hold.json). While a hold is
  open, `scripts/fetch_daily.py` does not write the "fetch complete" marker and exits `HOLD_EXIT`: the live loader
  does not decide on a session the marker does not name (#848), so no multi-day decision is made on the revised
  store, the engine's `multi_day_data_late` fires at the deadline, an engine-run fetch ends in `daily_fetch_failed`,
  and `scripts/fetch_daily.sh` sends one Healthchecks `/fail` ping. The hold stays open across nights (the next
  night's download sees no new revision, so the ALARM alone would not stop it) until a person has looked at
  <daily>/revisions.csv (every changed value, with its old and new value) and runs
  `./scripts/fetch_daily.sh --confirm-revisions` (`confirm_hold`). An unreadable hold file counts as open.
- `night_alarms` (run by `scripts/fetch_alarms.py` at the end of the night job) turns the three verdicts into alarm
  lines, which fetch_daily.sh sends as one `/fail` ping: an open revision hold (once per hold), a second-source
  WARN, a holdings WARN, and either source UNAVAILABLE / UNREADABLE on `UNAVAILABLE_NIGHTS` nights in a row (a
  check that never runs is no check), said once and then every `REMIND_DAYS` days while it lasts (#2051, D8-9: nightly,
  it would hide the alarms that need someone the same day). An outage counts as said only when its ping was
  delivered (`outages_delivered`, called by fetch_daily.sh after the ping); until then it is tried again every night.
  It ends when the source answers, not when the Mac misses a night.
  A night is the session its prices are for (`night_of`), so the
  job's runs at 21:15 and 01:45 ET are one night (D9-3). The consecutive count is kept per night in
  <daily>/check/alarms_state.json, so a second run on the same night (the engine's own fetch) neither counts twice nor
  pings twice.

Report only for the two outside comparisons: they never change the store, the marker or an exit code of the fetch.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

HOLD = Path("check") / "revisions_hold.json"  # under the daily store root
STATE = Path("check") / "alarms_state.json"
HOLD_EXIT = 4  # scripts/fetch_daily.py's exit code while a revision hold is open (1: failed, 3: integrity)
UNAVAILABLE_NIGHTS = 3  # a source that has not answered this many nights in a row is an alarm
REMIND_DAYS = 28  # an outage whose alarm was delivered is said again after this many days, while it lasts
KEYS_SHOWN = 50
HELD = "the daily prices are held for a person's check"  # D8-2: every text about an open hold begins with this


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds")


def _read(p: Path) -> dict | None:
    """The JSON document at `p`; None when there is none; {"unreadable": True} when it cannot be read."""
    if not p.exists():
        return None
    try:
        doc = json.loads(p.read_text())
    except (OSError, ValueError):
        return {"unreadable": True}
    return doc if isinstance(doc, dict) else {"unreadable": True}


def _write(p: Path, doc: Mapping) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    tmp.replace(p)


# ---------------------------------------------------------------- the revision hold


def hold_path(root: Path) -> Path:
    return Path(root) / HOLD


def hold_on_alarm(root: Path, report: Mapping, now: datetime) -> dict | None:
    """After a download: a revisions report with verdict ALARM opens a hold (a new one, also when one is open: the
    newest revision is the one to confirm). Returns the hold, or None when the report is not an alarm."""
    if report.get("verdict") != "ALARM":
        return None
    p = hold_path(root)
    before = _read(p) or {}
    history = list(before.get("history") or [])[-19:]
    if before and not before.get("unreadable"):
        history.append({k: before.get(k) for k in ("at", "values", "confirmed_at")})
    # #2024: what counted for the alarm; a report without that split: everything
    split = "counted" in report
    keys = list(report.get("counted_keys" if split else "keys") or [])
    doc = {"at": _iso(now), "report_at": report.get("at"),
           "values": int(report.get("counted" if split else "values") or 0), "routine": report.get("routine"),
           "keys": keys[:KEYS_SHOWN], "key_count": len(keys), "alarm_above": report.get("alarm_above"),
           "confirmed_at": None, "confirmed_note": None, "alarm_sent_at": None, "history": history}
    _write(p, doc)
    return doc


def active_hold(root: Path) -> dict | None:
    """The open hold (not yet confirmed), or None. An unreadable hold file is open: fail closed."""
    doc = _read(hold_path(root))
    if doc is None:
        return None
    if doc.get("unreadable"):
        return {"unreadable": True, "values": None, "keys": [], "at": None}
    return None if doc.get("confirmed_at") else doc


def confirm_hold(root: Path, now: datetime, note: str = "") -> dict | None:
    """A person has looked at revisions.csv and accepts the revised store: the hold is closed, and the next full
    download writes the marker again. Returns the closed hold, or None when none was open."""
    p = hold_path(root)
    doc = _read(p)
    if doc is None or (doc.get("confirmed_at") and not doc.get("unreadable")):
        return None
    if doc.get("unreadable"):
        doc = {"at": None, "values": None, "keys": [], "history": [{"unreadable": True}]}
    doc = {**doc, "confirmed_at": _iso(now), "confirmed_note": note[:200] or None}
    _write(p, doc)
    return doc


def held_reason(hold: Mapping) -> str:
    """D8-2 (audit 8): why nothing is decided while the store is held, and the cure, short enough for an event and the
    heartbeat (200 characters). The prices are in: another fetch changes nothing."""
    n = hold.get("values")
    what = "the record of the check cannot be read" if hold.get("unreadable") else (
        f"Alpaca changed {n} past values" if n is not None else "Alpaca changed past values")
    return (f"{HELD}: {what} (data/daily/revisions.csv). "
            "Then run ./scripts/fetch_daily.sh --confirm-revisions")


def hold_line(hold: Mapping) -> str:
    if hold.get("unreadable"):
        return f"the revision hold file {HOLD} cannot be read: the store is held until it is confirmed"
    keys = hold.get("keys") or []
    more = (hold.get("key_count") or len(keys)) - len(keys[:10])
    routine = f", besides {hold['routine']} routine volume change(s)" if hold.get("routine") else ""
    return (f"Alpaca revised {hold.get('values')} stored value(s) of past bars in {hold.get('key_count', len(keys))} "
            f"key(s) ({', '.join(keys[:10])}{f' +{more}' if more > 0 else ''}) on {hold.get('at')}{routine}: the "
            "store is HELD (no fetch-complete marker, no multi-day decision). Check revisions.csv, then "
            "./scripts/fetch_daily.sh --confirm-revisions")


# ---------------------------------------------------------------- the night's alarms


def verdict_of(line: str) -> str:
    """The verdict word of a check's last printed line ("WARN: ..." -> "WARN"); "" when there is none."""
    head = (line or "").strip().split(":", 1)[0].strip().upper()
    return head if head.isalpha() else ""


def night_of(now: datetime) -> date:
    """D9-3 (audit 8): the night a run belongs to: the last session complete at `now`. The job's 01:45 ET run and the
    engine's morning repeats belong to the evening before, not to a new New York date."""
    from kaibot.ingest import daily_bars as db

    return db.last_session(db.complete_through(now))


def night_alarms(root: Path, now: datetime, second_source: str, holdings: str,
                 revisions_only: bool = False) -> list[str]:
    """The alarm lines of tonight's checks (empty: nothing to send), updating <daily>/check/alarms_state.json.
    `second_source` and `holdings` are the last lines the two checks printed (their verdict first);
    An outage's line is only marked as being sent: `outages_delivered` records it once the ping has arrived.
    `revisions_only`: the download stopped on a hold, the two checks did not run (nothing is counted for them)."""
    night = night_of(now)
    p = Path(root) / STATE
    state = _read(p) or {}
    if state.get("unreadable"):
        state = {}
    # the night of the last run, from its time: a state file written before D9-3 names New York dates
    before = night_of(datetime.fromisoformat(state["at"])) if state.get("at") else None
    out: list[str] = []

    hold = active_hold(root)
    if hold is not None and (hold.get("unreadable") or not hold.get("alarm_sent_at")):
        out.append("revisions: " + hold_line(hold))
        if not hold.get("unreadable"):
            _write(hold_path(root), {**hold, "alarm_sent_at": _iso(now)})
    if revisions_only:
        return out

    for name, line, bad, missing in (("second_source", second_source, "WARN", "UNAVAILABLE"),
                                     ("holdings", holdings, "WARN", "UNREADABLE")):
        v = verdict_of(line) or missing  # no line at all: the check did not run
        s = dict(state.get(name) or {})
        # #2051: a mark of an earlier run is void: its ping did not arrive, and this run's ping may not carry the line
        s.pop("outage_sending", None)
        if v != missing:
            s.pop("outage_said", None)  # the source answered: the outage is over
        said = s.get("outage_said")  # the night whose ping was delivered (the older release did not record it)
        due = not said or (night - date.fromisoformat(said)).days >= REMIND_DAYS
        if before != night or not s:  # first run of this night: count it
            consecutive = before is not None and _next_night(before) >= night
            s["missing_nights"] = (int(s.get("missing_nights") or 0) + 1 if consecutive else 1) if v == missing \
                else 0
            s["night"], s["verdict"], s["alarmed"] = night.isoformat(), v, False
        else:
            s["verdict"] = v
            if v != missing:
                s["missing_nights"] = 0
        alarm = None
        if v == bad:
            alarm = f"{name}: {line.strip()[:300]}"
        elif v == missing and due and int(s.get("missing_nights") or 0) >= UNAVAILABLE_NIGHTS:
            alarm = (f"{name}: {v} on {s['missing_nights']} nights in a row, the check is not running: "
                     f"{(line or 'no verdict printed').strip()[:200]}")
        if alarm and not s.get("alarmed"):
            out.append(alarm)
            s["alarmed"] = True
            if v == missing:
                s["outage_sending"] = night.isoformat()
        state[name] = s
    state["at"] = _iso(now)
    _write(p, state)
    return out


def outages_delivered(root: Path) -> list[str]:
    """The ping with the last run's alarm lines has arrived: the outages in it count as said. Returns their names."""
    p = Path(root) / STATE
    state = _read(p) or {}
    names = [n for n, s in state.items() if isinstance(s, dict) and s.get("outage_sending")]
    for n in names:
        state[n]["outage_said"] = state[n].pop("outage_sending")
    if names:
        _write(p, state)
    return names


def _next_night(d: date) -> date:
    """The ET night after `d` that the night job runs on: the next NYSE session (a weekend is not a missed night)."""
    from kaibot.ingest import nyse_sessions as ns

    for s in ns.sessions(d, date(d.year + 1, 12, 31)):
        if s > d:
            return s
    return d
