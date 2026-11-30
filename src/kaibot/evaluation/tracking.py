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

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date

import pandas as pd

# decision 15 s.11 stop rule 2, as config/gate_v2.yaml `gate_c` settles it (decision 15 s.10); a test holds them equal
STOP_BP = 10.0          # gate_c.tracking.tolerance_bp_per_session
ROLLING = 20            # gate_c.tracking.rolling_sessions
BREACH_SESSIONS = 10    # gate_c.retirement.tracking_breach_sessions (breach_rule: consecutive)
BREAK_JUMP = 0.10       # a change of more than 10% in the decision's universe size starts a new segment


def live_returns(ledger_days: Iterable[Mapping]) -> pd.Series:
    """Daily returns of the paper record from `kaibot.ledger_day` rows (session, start_equity, close_equity): each
    close over the previous close, the first over its start equity (the pot)."""
    rows = sorted(({"session": str(r["session"])[:10], "start": float(r["start_equity"]),
                    "close": float(r["close_equity"])} for r in ledger_days), key=lambda r: r["session"])
    out, prev = {}, None
    for r in rows:
        base = prev if prev is not None else r["start"]
        out[pd.Timestamp(r["session"])] = r["close"] / base - 1.0 if base > 0 else math.nan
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
            "daily_bp": [round(float(x), 2) for x in d], "dates": [x.date().isoformat() for x in both],
            "rolling_bp": [None if pd.isna(x) else round(float(x), 2) for x in roll],
            "mean_abs_bp": float(d.abs().mean()) if both.size else None,
            "cumulative_bp": float(d.sum()) if both.size else None,
            "longest_breach": int(best), "stop_rule_2_fired": bool(best >= BREACH_SESSIONS),
            "judged": bool(roll.notna().any()),
            "live_return": float((1 + live.reindex(both)).prod() - 1) if both.size else None,
            "replay_return": float((1 + replay.reindex(both)).prod() - 1) if both.size else None}


def target_names(target: Mapping | None) -> set[str]:
    """The names a journalled target list (`live_daily.target_to_json`) or a replay one holds."""
    if not target:
        return set()
    w = target.get("weights") or []
    return {s for s, _ in w} if isinstance(w, list) else set(w)


def compare_targets(live: Mapping[str, Mapping | None], replay: Mapping[str, Mapping | None]) -> list[dict]:
    """Per decision session both have: the same names (the acceptance check: the replay reproduces the journalled
    target lists), and the names only one side holds."""
    out = []
    for s in sorted(set(live) & set(replay)):
        a, b = target_names(live[s]), target_names(replay[s])
        out.append({"session": s, "same": a == b, "names_live": len(a), "names_replay": len(b),
                    "only_live": sorted(a - b), "only_replay": sorted(b - a)})
    return out


def _bp(x) -> str:
    return "n/a" if x is None else f"{x:+.1f} bp"


def render(rule: str, run: Mapping, parts: Sequence[dict], targets: Sequence[dict], as_of: date | str,
           notes: Sequence[str] = ()) -> str:
    """The weekly page: one section per universe segment, the stop rule's state, the target-list check."""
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
        if t["missing_in_replay"]:
            out += ["", "Sessions of the live record without a replay session: " + ", ".join(t["missing_in_replay"])]
    out += ["", "## The journalled target lists against the replay's", ""]
    if not targets:
        out.append("No decision session in common.")
    else:
        out += ["| Decision session | Same names | Live | Replay | Only live | Only replay |",
                "|---|---|---|---|---|---|"]
        out += [f"| {t['session']} | {'yes' if t['same'] else '**no**'} | {t['names_live']} | {t['names_replay']} | "
                f"{', '.join(t['only_live'][:12]) or '-'} | {', '.join(t['only_replay'][:12]) or '-'} |"
                for t in targets]
    return "\n".join(out) + "\n"
