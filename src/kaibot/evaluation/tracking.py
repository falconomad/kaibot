"""Gate C tracking of the paper experiment (M26 ticket 12.5, #874; third engine audit S-2, D-19): the live paper
record against the `SimBroker` replay of the same sessions, week by week.

Decision 15 section 11 runs `trend_momentum` on paper to measure "how the live engine, the broker and the ledger
behave with a multi-day book (tracking, fills, stops, fail-safes)", with a stop rule: the live daily returns track
the replay outside 10 bp (rolling 20 sessions) for 10 sessions in a row. Nothing measured it. This module is the
arithmetic; `scripts/tracking_report.py` reads the inputs and writes `docs/research/results/tracking/<rule>.md`.

- The live record is the paper account's own (`kaibot.ledger_day`): no hold-out opening is needed to read it. The
  replay of the same sessions reads market data from inside the hold-out, so it runs under ONE committed opening of
  purpose `gate_c_tracking` (`config/holdout.yaml`), each weekly run a logged read.
- The tracking measure is gate C's own (`gate_v2.gate_c_tracking`, config/gate_v2.yaml `gate_c.tracking`): the
  mean |live - replay| daily return in bp over a rolling 20 sessions, 10 bp, 10 sessions in a row.
- D-19: the universe changed during the record (the 288 plain keys until the #817 code reached the engine, about
  500 names after). The replay uses the universe each session had, and the page is split where it changed.
- The journalled target lists are compared, name by name, with the replay's on the same decision sessions: a
  replay that does not reproduce them measures something else than tracking.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from kaibot.evaluation import execution_quality

# decision 15 s.11 stop rule 2, as config/gate_v2.yaml `gate_c` settles it (decision 15 s.10); a test holds them equal
STOP_BP = 10.0          # gate_c.tracking.tolerance_bp_per_session
ROLLING = 20            # gate_c.tracking.rolling_sessions
BREACH_SESSIONS = 10    # gate_c.retirement.tracking_breach_sessions (breach_rule: consecutive)
BREAK_JUMP = 0.10       # a change of more than 10% in the decision's universe size starts a new segment


def _nyse(start: date, end: date) -> list[date]:
    from kaibot.ingest.nyse_sessions import sessions

    return sessions(start, end)


def ledger_gaps(ledger_days: Iterable[Mapping], calendar=_nyse) -> list[dict]:
    """#1250 (audit 4 R-11): the sessions inside the record that have no ledger row (2 Dec 2026: the engine was
    down), each with the session whose close-over-close return then spans it: [{"missing": [...], "carried_by"}]."""
    have = sorted({date.fromisoformat(str(r["session"])[:10]) for r in ledger_days})
    if len(have) < 2:
        return []
    out, held, missing = [], set(have), []
    for d in calendar(have[0], have[-1]):
        if d in held:
            if missing:
                out.append({"missing": [m.isoformat() for m in missing], "carried_by": d.isoformat()})
            missing = []
        else:
            missing.append(d)
    return out


def live_returns(ledger_days: Iterable[Mapping], calendar=_nyse) -> pd.Series:
    """Daily returns of the paper record from `kaibot.ledger_day` rows (session, start_equity, close_equity): each
    close over the previous close, the first over its start equity (the pot).

    #1250 (audit 4 R-11): a session whose previous trading session (`calendar`, NYSE by default) has no ledger row
    gets NaN, not a two-session return: it is never differenced against one replay session. `ledger_gaps` names
    the missing session; `tracking` lists the NaN session as a gap. `calendar=None` keeps the old reading."""
    days = list(ledger_days)
    rows = sorted(({"session": str(r["session"])[:10], "start": float(r["start_equity"]),
                    "close": float(r["close_equity"])} for r in days), key=lambda r: r["session"])
    carried = {g["carried_by"] for g in ledger_gaps(days, calendar)} if calendar is not None else set()
    out, prev = {}, None
    for r in rows:
        base = prev if prev is not None else r["start"]
        out[pd.Timestamp(r["session"])] = (math.nan if r["session"] in carried else
                                           r["close"] / base - 1.0 if base > 0 else math.nan)
        prev = r["close"]
    return pd.Series(out, dtype=float).sort_index()


def universe_breaks(sizes: Mapping[str, int | None], known: Sequence[str] = ()) -> list[pd.Timestamp]:
    """The sessions where the decision's universe changed: a recorded size that moved by more than BREAK_JUMP from
    the previous recorded one, plus the `known` breaks (D-19's, for decisions made before sizes were recorded)."""
    out = {pd.Timestamp(d) for d in known}
    last = None
    for d, n in sorted(sizes.items()):
        if n is None:
            continue
        if last is not None and last > 0 and abs(n - last) / last > BREAK_JUMP:
            out.add(pd.Timestamp(d))
        last = n
    return sorted(out)


def segments(index: pd.DatetimeIndex, breaks: Sequence[pd.Timestamp]) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """[first, last] session of each stretch between universe breaks (a break session opens a new stretch)."""
    if not len(index):
        return []
    cuts = [b for b in breaks if index[0] < b <= index[-1]]
    out, start = [], index[0]
    for b in cuts:
        before = index[index < b]
        if len(before):
            out.append((start, before[-1]))
        start = index[index >= b][0]
    out.append((start, index[-1]))
    return out


def tracking(live: pd.Series, replay: pd.Series) -> dict:
    """Gate C's tracking numbers on the common sessions: daily difference in bp, its rolling-20 mean absolute value,
    the longest run of sessions above the tolerance and whether decision 15's stop rule 2 has fired."""
    gap = live.index[live.isna()]  # #1250: no ledger row before it, so its return spans two sessions: not compared
    live = live.dropna()
    both = live.index.intersection(replay.index)
    d = (live.reindex(both) - replay.reindex(both)) * 1e4
    roll = d.abs().rolling(ROLLING, min_periods=ROLLING).mean()
    above = (roll > STOP_BP).fillna(False).to_numpy()
    run = best = 0
    for x in above:
        run = run + 1 if x else 0
        best = max(best, run)
    return {"sessions": int(both.size), "missing_in_replay": [x.date().isoformat() for x in
                                                               live.index.difference(replay.index)],
            "gap_sessions": [x.date().isoformat() for x in gap],
            "daily_bp": [round(float(x), 2) for x in d], "dates": [x.date().isoformat() for x in both],
            "rolling_bp": [None if pd.isna(x) else round(float(x), 2) for x in roll],
            "mean_abs_bp": float(d.abs().mean()) if both.size else None,
            "cumulative_bp": float(d.sum()) if both.size else None,
            "longest_breach": int(best), "stop_rule_2_fired": bool(best >= BREACH_SESSIONS),
            "judged": bool(roll.notna().any()),
            # #1363: each compared session's two returns, so kb_tracking (migration 0078) shows the page's own figures
            "live_daily": [float(x) for x in live.reindex(both)],
            "replay_daily": [float(x) for x in replay.reindex(both)],
            "live_return": float((1 + live.reindex(both)).prod() - 1) if both.size else None,
            "replay_return": float((1 + replay.reindex(both)).prod() - 1) if both.size else None}


def target_names(target: Mapping | None) -> set[str]:
    """The names a journalled target list (`live_daily.target_to_json`) or a replay one holds."""
    if not target:
        return set()
    w = target.get("weights") or []
    return {s for s, _ in w} if isinstance(w, list) else set(w)


def target_ranked(target: Mapping | None) -> int | None:
    """How many stocks the decision ranked (`features.ranked`, written by the momentum rules), or None."""
    n = ((target or {}).get("features") or {}).get("ranked")
    return n if isinstance(n, int) and not isinstance(n, bool) else None


def target_held(target: Mapping | None) -> set[str]:
    """The names the deciding book held: the ones it keeps (`features.keep`) and the ones it sells (`sell`)."""
    if not target:
        return set()
    keep = (target.get("features") or {}).get("keep") or []
    sell = target.get("sell") or []
    return set(keep) | {p[0] for p in sell if isinstance(p, list | tuple) and p} | (
        set(sell) if isinstance(sell, Mapping) else set())


def band_edge(live: Mapping | None, replay: Mapping | None, only_replay: set[str], only_live: set[str]) -> str | None:
    """Where the names only one side buys sit in that side's buy list (best first): `band edge` when they are its
    last ones (the other side's top-20% band ended just before them: it ranked fewer stocks, or the edge names'
    scores differ by a hair), `inside the band` otherwise (a name the other side did not rank or could not buy).
    None when no buy differs."""
    def buys(t):
        return list(((t or {}).get("features") or {}).get("buy") or [])

    out = []
    for names, t in ((only_replay, replay), (only_live, live)):
        bought = buys(t)
        diff = [n for n in bought if n in names]
        if diff:
            out.append("band edge" if set(bought[-len(diff):]) == set(diff) else "inside the band")
    if not out:
        return None
    return "band edge" if all(x == "band edge" for x in out) else "inside the band"


def compare_targets(live: Mapping[str, Mapping | None], replay: Mapping[str, Mapping | None]) -> list[dict]:
    """Per decision session both have: the same names (the acceptance check: the replay reproduces the journalled
    target lists), the names only one side holds, how many stocks each side ranked (#874: the rule buys from the top
    20% of what it ranked, so a view that ranked fewer stocks has a narrower band), and the names only one side's
    book held when it decided (a fill that differed earlier, not the decision)."""
    out = []
    for s in sorted(set(live) & set(replay)):
        a, b = target_names(live[s]), target_names(replay[s])
        ha, hb = target_held(live[s]), target_held(replay[s])
        out.append({"session": s, "same": a == b, "names_live": len(a), "names_replay": len(b),
                    "only_live": sorted(a - b), "only_replay": sorted(b - a),
                    "edge": band_edge(live[s], replay[s], b - a, a - b),
                    "ranked_live": target_ranked(live[s]), "ranked_replay": target_ranked(replay[s]),
                    "held_only_live": sorted(ha - hb), "held_only_replay": sorted(hb - ha)})
    return out


# ---------------------------------------------------------------- #1241 / #1251 (audit 4 R-1, R-12)

STALE_DAYS = 8  # R-1: the page is an alarm once it is older than this many days
CAUSES = ("before the first decision", "unfilled orders", "data timing", "different target lists",
          "same targets: prices, fills and costs")


def session_causes(dates: Sequence[str], targets: Sequence[Mapping], decisions: Mapping[str, Mapping],
                   unfilled: Iterable[str] = ()) -> dict[str, str]:
    """#1241: one likely cause per compared session, from what the journal records (a label per session, not a
    decomposition of its basis points). The decision that governs session t is the newest journalled one whose fill
    session is on or before t. In order:
    - `unfilled orders`: an order of the rule expired unfilled (`md_unfilled`) from that fill session up to t, so
      the live book is not the book the replay holds;
    - `data timing`: that decision was the late catch-up, or the two sides ranked a different number of stocks
      (a decision taken while the store refresh was still running);
    - `different target lists`: the replay's decision on the journal's own holdings named other stocks (universe);
    - otherwise the same targets: what is left is prices, fills and costs (the send minute, the closing print)."""
    check = {str(t["session"]): t for t in targets}
    gov: list[tuple[str, str]] = []  # (fill session, decision session)
    for s, b in decisions.items():
        f = str(b.get("fill_session") or "")[:10]
        gov.append((f or s, s))
    gov.sort()
    miss = sorted(str(u)[:10] for u in unfilled)
    out: dict[str, str] = {}
    for d in dates:
        live = [g for g in gov if g[0] <= d]
        if not live:
            out[d] = CAUSES[0]
            continue
        fill, s = live[-1]
        t, b = check.get(s) or {}, decisions.get(s) or {}
        ra, rb = t.get("ranked_live"), t.get("ranked_replay")
        if any(fill <= u <= d for u in miss):
            out[d] = CAUSES[1]
        elif b.get("late") or (ra is not None and rb is not None and ra != rb):
            out[d] = CAUSES[2]
        elif t and not t.get("same", True):
            out[d] = CAUSES[3]
        else:
            out[d] = CAUSES[4]
    return out


def cause_split(t: Mapping, causes: Mapping[str, str]) -> list[dict]:
    """The sessions and sum of |live - replay| in bp per cause (`session_causes`), with each cause's share."""
    tot: dict[str, list] = {}
    for d, x in zip(t.get("dates") or [], t.get("daily_bp") or [], strict=True):
        c = causes.get(d, CAUSES[-1])
        e = tot.setdefault(c, [0, 0.0])
        e[0] += 1
        e[1] += abs(float(x))
    whole = sum(v[1] for v in tot.values()) or 1.0
    return [{"cause": c, "sessions": tot[c][0], "abs_bp": round(tot[c][1], 1), "share": round(tot[c][1] / whole, 3)}
            for c in CAUSES if c in tot]


def staleness(written: str | None, today: date, regenerated: date | None = None) -> str | None:
    """R-1: why the tracking page is an alarm because of its age, else None. The page is regenerated by the runner's
    weekly job (Monday, New York; `ops/runner/queue.yaml` `gate-c-tracking`), so an old page is an alarm only after
    a missed regeneration: it is older than STALE_DAYS days, `today` is a weekday (at weekends the Mac is off and no
    run is due) and the runner has not regenerated it in the last STALE_DAYS days (`regenerated`: the day of its
    newest successful run, None when unknown). A page the runner did regenerate but whose results pull request is not
    merged yet is not an alarm here: that run's comment on #874 carries the pull request. Nor is a page that stays old
    because the newest paper run cannot be compared (R3-OPS-4: Custom rules, a level change): that weekly job ends well
    with "NOT COMPARED", so its day is `regenerated`."""
    try:
        w = date.fromisoformat(str(written)[:10])
    except ValueError:
        return "the tracking page has no date"
    age = (today - w).days
    if age <= STALE_DAYS or today.weekday() >= 5:
        return None
    if regenerated is not None and (today - regenerated).days <= STALE_DAYS:
        return None
    last = f"last regenerated {regenerated}" if regenerated is not None else "no regeneration by the runner on record"
    return (f"the tracking page is {age} days old (written {w}; alarm after {STALE_DAYS}) and its weekly "
            f"regeneration was missed ({last})")


def _due_late(session: str, at: datetime) -> bool:
    """Whether session's daily prices were late at `at`: past the engine's own deadline (03:30 ET the night after)."""
    from kaibot.ingest.entry_checks import data_deadline

    return at >= data_deadline(date.fromisoformat(session[:10]))


def prices_awaited(store: Path, now: datetime) -> date | None:
    """#1972: the last closed session when its daily prices are not in the store and not late yet, else None. Read from
    the store's fetch-complete marker (no price is read, so no hold-out read)."""
    from kaibot.ingest.nyse_sessions import last_session_closed_by

    last = last_session_closed_by(now)
    try:
        through = str(json.loads((Path(store) / "fetch_complete.json").read_text()).get("through") or "")
    except (OSError, ValueError, AttributeError):
        through = ""
    return None if through >= last.isoformat() or _due_late(last.isoformat(), now) else last


def not_there_yet(t: Mapping, at: datetime) -> str | None:
    """#1972: the paper record's sessions the replay lacks only because their prices were not due yet at `at`."""
    early = sorted(str(x) for x in (t.get("missing_in_replay") or []) if not _due_late(str(x), at))
    if not early:
        return None
    return (f"the prices of {', '.join(early)} are not there yet (they come with the night's refresh): the next page "
            "compares them")


def coverage_gap(t: Mapping, at: datetime | None = None) -> str | None:
    """S6-31 (#1574): why the replay does not cover the paper record, from `tracking`'s result, else None. Stop rule 2
    is judged only on the sessions both have; a live session the replay lacks (`missing_in_replay`: the daily store
    stopped getting new days, `engine.daily.sessions_window` then ends the replay at its last session) is left out of
    the rolling window, so the rule could never fire on it. Gap sessions (no ledger row before them, #1250) are not
    live sessions to compare and do not count. Any missing session is a reason; a page written before S6-31 (no
    `missing_in_replay` key) has none. #1972: `at`, when the page was made: a session whose prices were not due yet
    then is no reason (`not_there_yet` says it)."""
    missing = sorted(str(x) for x in (t.get("missing_in_replay") or []) if at is None or _due_late(str(x), at))
    if not missing:
        return None
    n = len(missing)
    return (f"the replay covers {t.get('sessions', 0)} sessions but misses {n} of the paper record's "
            f"({missing[0]}" + (f" to {missing[-1]}" if n > 1 else "") + "): stop rule 2 is not judged on "
            f"{'them' if n > 1 else 'it'}; the runner's daily store has probably stopped getting new days")


def _made_at(page: Mapping) -> datetime | None:
    """When the page was made (`written_at`; a page from before #1972 has only its UTC date: the start of that day)."""
    try:
        at = datetime.fromisoformat(str(page.get("written_at") or page.get("written")))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def alarm(page: Mapping | None, today: date, regenerated: date | None = None) -> str | None:
    """#1251 (R-12): the live-against-replay drift alarm from the page's JSON: stop rule 2 fired on the pooled record,
    the replay does not cover the record (S6-31, `coverage_gap`: a fresh page whose rule "did not fire" only because
    the replay stopped short), or the page is stale after a missed regeneration (`staleness`). None when none."""
    if page is None:
        return "no tracking page"
    pooled = page.get("pooled") or {}
    if pooled.get("stop_rule_2_fired"):
        return (f"tracking stop rule 2 fired on the whole record: {pooled.get('longest_breach')} sessions in a row "
                f"above {STOP_BP:g} bp (rolling {ROLLING}); decision 15 section 11")
    short = coverage_gap(pooled, _made_at(page))
    if short:
        return "tracking: " + short
    return staleness(page.get("written") or page.get("as_of"), today, regenerated)


# ---------------------------------------------------------------- #1249 (audit 4 R-10): realised fills

SEND_AT = (15, 50)  # the 15:50 ET send time the judged backtest fills at


def _et(ts) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(ZoneInfo("America/New_York"))


def fill_quality(intents: Iterable[Mapping], fills: Iterable[Mapping], unfilled: Iterable[Mapping] = ()) -> list[dict]:
    """#1249 (R-10): one row per order session of the rule, from the journal alone (no minute bars): orders sent
    (`om_intent`), the share of their quantity the venue filled (`fill` rows by client order id), how many filled
    in full, in part or not at all, how many expired unfilled (`md_unfilled`), and the send minute against 15:50 ET
    (first, median and last order, minutes after 15:50). Fill prices against the 15:50 open or the send minute's open
    need minute bars and are not here."""
    got: dict[str, float] = {}
    for f in fills:
        c = str(f.get("coid") or "")
        if c:
            got[c] = got.get(c, 0.0) + abs(float(f.get("qty") or 0.0))
    expired = {str(u.get("coid")) for u in unfilled if u.get("coid")}
    by: dict[str, list[dict]] = {}
    for o in intents:
        q = abs(float(o.get("qty") or 0.0))
        if not o.get("coid") or q <= 0 or not o.get("session"):
            continue
        by.setdefault(str(o["session"])[:10], []).append(o)
    out = []
    for s in sorted(by):
        os_ = by[s]
        want = sum(abs(float(o["qty"])) for o in os_)
        have = sum(min(got.get(str(o["coid"]), 0.0), abs(float(o["qty"]))) for o in os_)
        share = [min(got.get(str(o["coid"]), 0.0), abs(float(o["qty"]))) / abs(float(o["qty"])) for o in os_]
        late = sorted(m for m in ((t.hour * 60 + t.minute + t.second / 60 - SEND_AT[0] * 60 - SEND_AT[1])
                                  for t in (_et(o.get("created")) for o in os_) if t is not None) if m is not None)
        out.append({"session": s, "orders": len(os_), "buys": sum(o.get("side") == "buy" for o in os_),
                    "sells": sum(o.get("side") == "sell" for o in os_), "filled_share": have / want if want else None,
                    "full": sum(x >= 1 - 1e-9 for x in share), "partial": sum(1e-9 < x < 1 - 1e-9 for x in share),
                    "none": sum(x <= 1e-9 for x in share),
                    "expired": sum(str(o["coid"]) in expired for o in os_),
                    "send_minutes_after_1550": None if not late else
                    {"first": round(late[0], 1), "median": round(late[len(late) // 2], 1), "last": round(late[-1], 1)}})
    return out


# ---------------------------------------------------------------- #1270 R-15: the live book against SPY

def active_vs_spy(live: pd.Series, spy: pd.Series, periods: int = 252, effect: float = 0.05) -> dict:
    """R-15: the paper record's daily active return against SPY on the common sessions (a gap session, NaN, left
    out): mean, tracking error a year, t, and how many sessions this tracking error needs before an active return
    of `effect` a year would show at t = 2 ((2 x TE / effect)^2 years). Information about how concentrated the book
    is and how little a few weeks can show, not a test."""
    both = live.dropna().index.intersection(spy.dropna().index)
    a = (live.reindex(both) - spy.reindex(both)).astype(float)
    n = int(a.size)
    if n < 2:
        return {"sessions": n, "mean_bp": None, "tracking_error": None, "t": None, "sessions_needed": None}
    sd = float(a.std(ddof=1))
    te = sd * math.sqrt(periods)
    t = float(a.mean() / (sd / math.sqrt(n))) if sd > 0 else None
    need = int(math.ceil((2 * te / effect) ** 2 * periods)) if te > 0 else None
    return {"sessions": n, "first": both[0].date().isoformat(), "last": both[-1].date().isoformat(),
            "mean_bp": float(a.mean() * 1e4), "tracking_error": te, "t": t, "effect": effect, "sessions_needed": need}


def _fill_lines(rows: Sequence[Mapping], execution: Mapping | None = None) -> list[str]:
    out = ["", "## Fill quality of the paper orders (#1249, audit 4 R-10)", "",
           "From the journal only: orders sent per session, the share of their quantity the paper venue filled, and "
           "the send minute against 15:50 ET (the minute the judged backtest fills at). SimBroker fills every order "
           "in full; the paper venue may not (18 Nov 2026: 23 of 30 expired). Prices against the 15:50 open and the "
           "send minute's open need minute bars: they are in the next section (#1483).", "",
           *([execution_quality.line(execution), ""] if execution is not None else []),
           "| Session | Orders (buy / sell) | Filled share of quantity | Full / part / none | Expired | "
           "Sent, minutes after 15:50 (first / median / last) |", "|---|---|---|---|---|---|"]
    if not rows:
        return out + ["| - | 0 | - | - | - | - |"]
    for r in rows:
        m = r.get("send_minutes_after_1550")
        sent = "-" if not m else f"{m['first']:+.1f} / {m['median']:+.1f} / {m['last']:+.1f}"
        share = "-" if r["filled_share"] is None else f"{r['filled_share']:.1%}"
        out.append(f"| {r['session']} | {r['orders']} ({r['buys']} / {r['sells']}) | {share} | "
                   f"{r['full']} / {r['partial']} / {r['none']} | {r['expired']} | {sent} |")
    return out


def _slip_lines(sl: Mapping | None) -> list[str]:
    """#1483 (from #1249 option A, audit 4 R-10): the realised slippage of the paper fills per session
    (`replay.fill_compare.session_table`), with what the minute history could not price."""
    out = ["", "## Realised slippage of the paper fills (#1483, audit 4 R-10)", "",
           "Each filled paper order's average price in basis points against the order (positive: it cost more), "
           "value-weighted per session: against the open of the 15:50 ET minute (what the judged backtest fills at), "
           "against the open of the minute the order was really sent in (`om_intent.created`), and against the price "
           "cost model v2 gives the same order at the 15:50 open; `v2 modelled` is the model's own cost. Minute bars "
           "of these sessions are inside the hold-out: they are read under this job's `gate_c_tracking` opening "
           "(Product, 15 Dec 2026, #1249 option A).", ""]
    if not sl:
        return out + ["No minute bars were read for this page (the fixture, or no paper order in the record)."]
    cov = sl.get("coverage") or {}
    out += [f"Orders {cov.get('orders', 0)}, filled {cov.get('filled', 0)}; priced against the 15:50 open "
            f"{cov.get('priced_1550', 0)}, against the send minute's open {cov.get('priced_send', 0)}"
            + (f"; {cov['ref_dropped']} minute opens more than 5% from the fill were not used (another split basis)"
               if cov.get("ref_dropped") else "") + ".", ""]
    if sl.get("missing"):
        out += [f"No minute bars up to {sl.get('end')} in the runner's data for: {', '.join(sl['missing'])}.", ""]
    out += ["| Session | Orders | Priced | bp vs 15:50 open | bp vs send-minute open | bp vs v2 price | "
            "v2 modelled bp | Scatter / worst vs 15:50 |", "|---|---|---|---|---|---|---|---|"]
    rows = sl.get("sessions") or []
    if not rows:
        return out + ["| - | 0 | 0 | - | - | - | - | - |"]

    def x(v, fmt: str) -> str:
        return "-" if v is None else format(v, fmt)

    for r in rows:
        out.append(f"| {r['session']} | {r['orders']} | {r['priced']} | {x(r['slip_1550_bp'], '+.1f')} | "
                   f"{x(r['slip_send_bp'], '+.1f')} | {x(r['vs_sim_bp'], '+.1f')} | {x(r['model_bp'], '+.1f')} | "
                   f"{x(r['scatter_1550_bp'], '.1f')} / {x(r['worst_1550_bp'], '+.1f')} |")
    return out


def _send_minute_lines(sm: Mapping | None) -> list[str]:
    """#1484 (from #1249 option A, audit 4 R-10): the paper record against a second replay of the same sessions whose
    near-close orders fill at the open of the journalled send minute, beside the stop rule's closing-print replay."""
    out = ["", "## Tracking at the journalled send minute (#1484, audit 4 R-10)", "",
           "A second SimBroker replay of the same sessions, the same engine path (`run_daily`, 15:50 execution, "
           "cost model v2, as the judged 15:50 runs): each session's near-close orders fill at the open of the minute "
           "the paper engine really sent them in (`om_intent.created`; a name the live engine did not order that "
           "session at the session's median send minute), not at the closing print. A name or session without a "
           "minute bar fills at the closing print. Stop rule 2 above stays judged on the closing-print replay; this "
           "section is information: how much of the gap the send minute and the cost model explain.", ""]
    if not sm:
        return out + ["The send-minute replay was not run (the fixture, or no paper order in the record)."]
    t, n = sm["tracking"], sm.get("notes") or {}
    out += [f"Paper orders priced at their own send minute: {n.get('orders_priced', 0)} of {n.get('orders', 0)}"
            + (f"; {n['basis_dropped']} minute opens more than 5% from the close were not used (another split basis)"
               if n.get("basis_dropped") else "") + ".", "",
            (f"Sessions compared: {t['sessions']}. Live {t['live_return']:+.2%}, send-minute replay "
             f"{t['replay_return']:+.2%}. " if t["sessions"] else "No common session. ")
            + f"Mean |difference| {_bp(t['mean_abs_bp'])} (closing-print replay: {_bp(sm.get('close_mean_abs_bp'))}); "
            f"longest run above {STOP_BP:g} bp (rolling {ROLLING}): {t['longest_breach']} sessions.", "",
            "| Session | Live minus closing-print replay | Live minus send-minute replay | Median send minute (ET) |",
            "|---|---|---|---|"]
    close = dict(zip(sm.get("close_dates") or [], sm.get("close_daily_bp") or [], strict=True))
    mins = n.get("sessions") or {}
    for d, x in zip(t["dates"], t["daily_bp"], strict=True):
        c = close.get(d)
        out.append(f"| {d} | {'-' if c is None else f'{c:+.1f} bp'} | {x:+.1f} bp | {mins.get(d, '-')} |")
    return out


def _active_lines(a: Mapping) -> list[str]:
    out = ["", "## The paper book against SPY (audit 4 R-15)", ""]
    if not a or a.get("tracking_error") is None:
        return out + ["Fewer than two common sessions with SPY: nothing to show yet."]
    return out + [
        f"{a['sessions']} sessions ({a['first']} to {a['last']}): mean daily active return {a['mean_bp']:+.1f} bp, "
        f"tracking error {a['tracking_error']:.1%} a year, t = {a['t']:+.2f}. The book holds a few dozen names at "
        f"nearly full investment, so it is a concentrated bet against the index. At this tracking error an active "
        f"return of {a['effect']:.0%} a year needs about {a['sessions_needed']:,} sessions to show at t = 2: a few "
        "weeks are no evidence of skill or of its absence. Information, not a test."]


def _bp(x) -> str:
    return "n/a" if x is None else f"{x:+.1f} bp"


def render(rule: str, run: Mapping, parts: Sequence[dict], targets: Sequence[dict], as_of: date | str,
           notes: Sequence[str] = (), free_run: Sequence[dict] = (), decided: Mapping[str, str] | None = None,
           pooled: Mapping | None = None, gaps: Sequence[Mapping] = (), fills: Sequence[Mapping] | None = None,
           active: Mapping | None = None, slippage: Mapping | None = None,
           send_minute: Mapping | None = None, execution: Mapping | None = None) -> str:
    """The weekly page: the stop rule judged on the whole record (#1241), with the gap split by likely cause; then
    one section per universe segment (information), the target-list check. #1250: every session without a ledger
    row (`ledger_gaps`) is named at the top and the session after it is left out."""
    out = [f"# {rule}: the paper record against the SimBroker replay of the same sessions (Gate C tracking)", "",
           f"Written {as_of} by `scripts/tracking_report.py` (M26 12.5, #874). Run {run.get('id')}: "
           f"{run.get('label') or ''} level {run.get('level')}, pot ${float(run.get('amount_usd') or 0):,.0f}, "
           f"started {run.get('started_on')}. The live record is the paper account's own (`kaibot.ledger_day`); the "
           "replay reads market data from inside the hold-out under the logged opening of purpose "
           "`gate_c_tracking` (`config/holdout.yaml`).", "",
           f"Stop rule 2 of decision 15 section 11: the live daily returns track the replay outside {STOP_BP:g} bp "
           f"(mean absolute difference over a rolling {ROLLING} sessions) for {BREACH_SESSIONS} sessions in a row. "
           "Before the 20th common session it is not judged. This is plumbing evidence, not Gate C of any rule.", ""]
    out += [f"- {n}" for n in notes]
    for g in gaps:
        out.append(f"- **Missing session{'s' if len(g['missing']) > 1 else ''}: {', '.join(g['missing'])}** has no "
                   f"ledger row (`kaibot.ledger_day`), so the live return of {g['carried_by']} spans "
                   f"{len(g['missing']) + 1} sessions. {g['carried_by']} is not compared with the replay (#1250).")
    if pooled is not None:
        t = pooled["tracking"]
        state = ("**fired**" if t["stop_rule_2_fired"] else "not fired") if t["judged"] else \
            f"not judged yet ({t['sessions']} of {ROLLING} sessions)"
        out += ["", "## Stop rule 2 on the whole record (every segment pooled, #1241)", "",
                "The rule as decision 15 section 10 and `config/gate_v2.yaml` `gate_c.tracking` state it: rolling "
                f"{ROLLING} sessions of the paper record, {STOP_BP:g} bp, {BREACH_SESSIONS} in a row. It is judged on "
                "every compared session since the start, across universe changes: each replay session already "
                "uses the universe that session had. The segments below are information.", "",
                (f"Sessions compared: {t['sessions']}. Live {t['live_return']:+.2%}, replay {t['replay_return']:+.2%}. "
                 if t["sessions"] else "No common session. ")
                + f"Mean |difference| {_bp(t['mean_abs_bp'])}; latest rolling-{ROLLING} "
                f"{_bp(next((x for x in reversed(t['rolling_bp']) if x is not None), None))}; longest run above "
                f"{STOP_BP:g} bp: {t['longest_breach']} sessions; stop rule 2: {state}.", "",
                "Where the gap comes from (one likely cause per session from the journal; a label, not a "
                "decomposition):", "", "| Cause | Sessions | Sum of abs(live - replay) | Share |", "|---|---|---|---|"]
        out += [f"| {c['cause']} | {c['sessions']} | {c['abs_bp']:.1f} bp | {c['share']:.0%} |"
                for c in pooled.get("causes") or []] or ["| - | 0 | - | - |"]
    for p in parts:
        t = p["tracking"]
        state = ("**fired**" if t["stop_rule_2_fired"] else "not fired") if t["judged"] else \
            f"not judged yet ({t['sessions']} of {ROLLING} sessions)"
        out += ["", f"## {p['first']} to {p['last']}: universe {p['universe']}", "",
                f"Sessions compared: {t['sessions']}. Live {t['live_return']:+.2%}, replay {t['replay_return']:+.2%}"
                if t["sessions"] else "No common session.",
                "", f"Mean |difference| {_bp(t['mean_abs_bp'])}; cumulative {_bp(t['cumulative_bp'])}; longest "
                    f"run above {STOP_BP:g} bp (rolling {ROLLING}): {t['longest_breach']} sessions; stop rule 2: "
                    f"{state}.", "",
                "| Session | Live minus replay | Rolling-20 mean absolute |", "|---|---|---|"]
        out += [f"| {d} | {x:+.1f} bp | {'-' if r is None else f'{r:.1f} bp'} |"
                for d, x, r in zip(t["dates"], t["daily_bp"], t["rolling_bp"], strict=True)]
        if t.get("gap_sessions"):
            out += ["", "Not compared (the session before has no ledger row): " + ", ".join(t["gap_sessions"])]
        if t["missing_in_replay"]:
            out += ["", "Sessions of the live record without a replay session: " + ", ".join(t["missing_in_replay"])]
    if send_minute is not None or fills is not None:
        out += _send_minute_lines(send_minute)
    if active is not None:
        out += _active_lines(active)
    if fills is not None:
        out += _fill_lines(fills, execution)
        out += _slip_lines(slippage)
    decided = decided or {}
    out += ["", "## The journalled target lists against the replay's decisions", "",
            "The acceptance check (#874): on each journalled decision session the decision core "
            "(`engine.daily.decide_after_close`) is run on the replay's view of that evening with the book the journal "
            "says the live engine held (`md_decision.held`). Same view and same holdings must give the same names. "
            "`Ranked` is how many stocks each side ranked: the rule buys from the top 20% of them, so a view that "
            "ranked fewer stocks (a decision taken while the store refresh was still running) has a narrower band.", ""]
    out += _target_table(targets, decided, held=False)
    if free_run:
        out += ["", "### The free-running replay's target lists (information, not the check)", "",
                "The SimBroker replay keeps its own book: it fills every order at the close, where the paper venue "
                "may leave a market-on-close order unfilled. A name its book held and the live book did not "
                "(`held only in the replay`) comes from an earlier fill, not from the decision.", ""]
        out += _target_table(free_run, decided, held=True)
    return "\n".join(out) + "\n"


def _ranked(t: Mapping) -> str:
    a, b = t.get("ranked_live"), t.get("ranked_replay")
    return "-" if a is None and b is None else f"{'?' if a is None else a} / {'?' if b is None else b}"


def _target_table(targets: Sequence[dict], decided: Mapping[str, str], held: bool) -> list[str]:
    if not targets:
        return ["No decision session in common."]
    out = ["| Decision session | Decided (live) | Same names | Live | Replay | Ranked (live / replay) | Only live | "
           "Only replay | Buys that differ |" + (" Held only in the replay | Held only live |" if held else ""),
           "|---|---|---|---|---|---|---|---|---|" + ("---|---|" if held else "")]
    for t in targets:
        row = (f"| {t['session']} | {decided.get(t['session'], '-')} | {'yes' if t['same'] else '**no**'} | "
               f"{t['names_live']} | {t['names_replay']} | {_ranked(t)} | {', '.join(t['only_live']) or '-'} | "
               f"{', '.join(t['only_replay']) or '-'} | {t.get('edge') or '-'} |")
        if held:
            row += (f" {', '.join(t.get('held_only_replay') or []) or '-'} |"
                    f" {', '.join(t.get('held_only_live') or []) or '-'} |")
        out.append(row)
    return out
