"""#1363: a Gate C tracking report (`scripts/tracking_report.py`'s docs/research/results/tracking/<rule>.json) as the
rows of `kaibot.tracking_day` (migration 0075), printed as SQL for Product to apply. Nothing here connects anywhere.

    python -m kaibot.evaluation.tracking_load docs/research/results/tracking/trend_momentum.json > load.sql
    python -m kaibot.evaluation.tracking_load <report.json> --ledger ledger_day.json > load.sql   # an older report

A report written after #1363 carries each compared session's two returns (`live_daily`, `replay_daily`). An older one
carries only the difference (`daily_bp`): then `--ledger` gives the run's `kaibot.ledger_day` rows (a JSON list of
{session, start_equity, close_equity}), the live return is read from them the way that report did (close over the
previous close, no gap rule: `calendar=None`), and the replay return is the live return less the difference. A
reconstructed segment must give the report's own segment returns, or nothing is printed.

The SQL is one transaction of `insert ... on conflict do nothing`: a report's rows are never revised (0075's trigger
refuses an update); a newer report has a newer `computed_at` and is new rows.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from kaibot.evaluation import tracking

TOL = 1e-6  # a reconstructed segment's compounded return against the report's own
ROUND = 0.005e-4  # the report rounds each difference to 0.01 bp: a rebuilt replay return is off by up to this


def _computed_at(report: Mapping) -> str:
    at = str(report.get("written_at") or report["as_of"])
    return at if "T" in at else f"{at[:10]}T00:00:00Z"


def rows(report: Mapping, ledger: Iterable[Mapping] | None = None) -> list[dict]:
    """The `kaibot.tracking_day` rows of one report. Raises ValueError when an older report has no `--ledger`, or
    when the rows rebuilt from it do not give the report's segment returns."""
    run_id, rule, at = int(report["run"]["id"]), str(report["rule"]), _computed_at(report)
    live_all = tracking.live_returns(ledger, calendar=None) if ledger is not None else None
    decided = {t["session"]: bool(t["same"]) for t in report.get("targets") or []}
    out: list[dict] = []
    for k, seg in enumerate(report["segments"], start=1):
        t = seg["tracking"]
        dates, diff, roll = t["dates"], t["daily_bp"], t["rolling_bp"]
        if "live_daily" in t:
            live, rep = list(t["live_daily"]), list(t["replay_daily"])
        else:
            if live_all is None:
                raise ValueError(f"segment {k}: the report has no per-session returns; give --ledger")
            live = [float(live_all.get(_ts(d), math.nan)) for d in dates]
            rep = [x - b / 1e4 for x, b in zip(live, diff, strict=True)]
            _same(k, live, t.get("live_return"), TOL)
            _same(k, rep, t.get("replay_return"), TOL + ROUND * len(rep))
        for d, lv, rp, b, r in zip(dates, live, rep, diff, roll, strict=True):
            out.append({"run_id": run_id, "rule": rule, "computed_at": at, "session": d, "segment": k,
                        "universe": seg.get("universe"), "live_ret": lv, "replay_ret": rp, "diff_bp": b,
                        "rolling_bp": r, "targets_match": decided.get(d), "cause": None})
        for d in list(t.get("gap_sessions") or []) + list(t.get("missing_in_replay") or []):
            if seg["first"] <= d <= seg["last"]:
                lv = None if d in (t.get("gap_sessions") or []) else _live_or_none(live_all, d)
                out.append({"run_id": run_id, "rule": rule, "computed_at": at, "session": d, "segment": k,
                            "universe": seg.get("universe"), "live_ret": lv, "replay_ret": None, "diff_bp": None,
                            "rolling_bp": None, "targets_match": decided.get(d), "cause": None})
    return sorted(out, key=lambda r: r["session"])


def _ts(d: str):
    import pandas as pd

    return pd.Timestamp(d)


def _live_or_none(live_all, d: str) -> float | None:
    if live_all is None:
        return None
    x = live_all.get(_ts(d))
    return None if x is None or math.isnan(x) else float(x)


def _same(k: int, daily: Sequence[float], want: float | None, tol: float) -> None:
    if want is None:
        return
    got = math.prod(1 + x for x in daily) - 1
    if not math.isfinite(got) or abs(got - want) > tol:
        raise ValueError(f"segment {k}: the ledger gives {got:+.6f}, the report {want:+.6f}: not the report's record")


def _lit(v) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(float(v)) if isinstance(v, float) else str(v)
    return "'" + str(v).replace("'", "''") + "'"


COLS = ("run_id", "rule", "computed_at", "session", "segment", "universe", "live_ret", "replay_ret", "diff_bp",
        "rolling_bp", "targets_match", "cause")


def sql(rs: Sequence[Mapping], source: str = "") -> str:
    """One transaction inserting the rows; a row already there is left as it is."""
    head = [f"-- kaibot.tracking_day rows of a Gate C tracking report{f' ({source})' if source else ''}; "
            "written by kaibot.evaluation.tracking_load (#1363). Apply after migration 0075.",
            "begin;"]
    if not rs:
        return "\n".join(head + ["commit;", ""])
    vals = ",\n".join("  (" + ", ".join(_lit(r[c]) for c in COLS) + ")" for r in rs)
    body = [f"insert into kaibot.tracking_day ({', '.join(COLS)}) values", vals,
            "on conflict (run_id, rule, computed_at, session) do nothing;", "commit;", ""]
    return "\n".join(head + body)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", help="docs/research/results/tracking/<rule>.json")
    ap.add_argument("--ledger", help="the run's kaibot.ledger_day rows as JSON (an older report only)")
    a = ap.parse_args(argv)
    report = json.loads(Path(a.report).read_text())
    ledger = json.loads(Path(a.ledger).read_text()) if a.ledger else None
    sys.stdout.write(sql(rows(report, ledger), Path(a.report).name))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
