"""`earnings_surprise_drift` through the ENGINE with SimBroker (docs/prereg/earnings_surprise_drift.md with Amendment 1,
frozen). Research only.

    python scripts/earnings_surprise_drift.py --variant no_buy_before_report --data data --end 2024-12-31
    python scripts/earnings_surprise_drift.py --variant sue_sec_h60 --data data --end 2024-12-31
    python scripts/earnings_surprise_drift.py --variant sue_sec_h20 --fixture --out /tmp/e --trials '' --control-runs 20

`no_buy_before_report`: `trend_momentum` with and without the filter; one trial (Amendment 1, section 4).
`sue_sec_h20`, `sue_sec_h40`, `sue_sec_h60`: the SUE sleeve at one hold and its five neighbours; six trials (section 3).
It stops with "not testable" and logs nothing while the XBRL store has no earnings per share, as on 24 December 2026.
The Alpha Vantage variant was dropped by the owner and has no code. Every row is logged before anything is judged.
"""

from __future__ import annotations

import argparse
import bisect
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import holdout, snapshot  # noqa: E402
from kaibot.evaluation import prereg as prereg_mod  # noqa: E402
from kaibot.evaluation import sleeve_run as sr  # noqa: E402
from kaibot.evaluation import sue as sue_mod  # noqa: E402
from kaibot.evaluation import tbill as tbill_mod  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.ingest import nyse_sessions as nyse  # noqa: E402
from kaibot.ingest.earnings_pit import expected_report, report_events  # noqa: E402
from kaibot.replay import multiday_core as mc  # noqa: E402
from kaibot.replay.multiday import costs_for  # noqa: E402
from kaibot.strategies.momentum import VERSIONS  # noqa: E402
from kaibot.strategies.surprise_drift import HOLDS, NEIGHBOURS, BeforeReport, Surprise, SurpriseDrift  # noqa: E402

RULE, BOOK, FILTER = "earnings_surprise_drift", "trend_momentum", "no_buy_before_report"
VARIANTS = (*(f"sue_sec_h{h}" for h in HOLDS), FILTER)
COSTS = (1.0, 2.0, 3.0, 0.0)
CONTROL_RUNS, CONTROL_SEED = 2000, 797
SD12 = {"n": 12, "least": 6}  # the neighbour `sue_sd12`


# ---------------------------------------------------------------- the data


def report_rows(s: sr.Setup, data_dir: Path, universe_file: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    """The SEC reports accepted up to the window's end, and company -> the store's key."""
    from kaibot.ingest.sp500_pit import Membership

    t = pd.read_parquet(data_dir / "earnings" / "announcements.parquet")
    t = t[pd.to_datetime(t["session"]) <= pd.Timestamp(s.window[1])]  # never a report of the hold-out
    ms = Membership.load(universe=universe_file)
    return t, {c: s.data.symbols[j] for c, j in ms.key_map(list(s.data.symbols)).items()}


def fixture_reports(s: sr.Setup) -> pd.DataFrame:
    """Made-up reports for the committed fixture: each stock every 91 days (as real companies do), on the session from
    that day on, before the open."""
    days, rows = [s.data.day(i) for i in range(len(s.data.dates))], []
    for n, j in enumerate(s.data.stocks.tolist()):
        for after in range(5 + (n * 11) % 91, (days[-1] - days[0]).days, 91):
            day = days[bisect.bisect_left(days, days[0] + timedelta(days=after))]
            rows.append({"company": s.data.symbols[j], "cik": f"{n:010d}", "session": day, "report": True,
                         "accepted_ts": pd.Timestamp(day.isoformat() + " 12:00", tz="UTC")})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- the filter


def expected_from(events: dict[str, list[int]], days: list[date]):
    """`BeforeReport.expected`: only reports whose first tradable session is row k or earlier are read."""
    def f(symbol: str, k: int, day: date) -> date | None:
        return expected_report([days[i] for i in sorted(events.get(symbol, ())) if i <= k], day)
    return f


def exact_from(events: dict[str, list[int]], days: list[date]):
    """LOOK-AHEAD, a bound only: the true next report after the decision day."""
    def f(symbol: str, k: int, day: date) -> date | None:
        return next((days[i] for i in sorted(events.get(symbol, ())) if days[i] > day), None)
    return f


def filter_marks(s: sr.Setup, offsets: tuple[int, ...]) -> dict:
    """Amendment 1, section 4: (a) total return, (b) the median CAGR over SPY over the start offsets, (c) drawdown. The
    filtered book against the same book without it."""
    def total(label: str) -> float:
        return float(np.prod(1 + sr.account(s, label).net) - 1)

    def over_spy(kind: str) -> float:
        got = []
        for o in offsets:
            acc = sr.account(s, f"{kind}|1x" if o == 0 else f"{kind}|start{o}")
            got.append(g3.control_pair(s.gate, acc.net, acc.spy)["cagr_points_over_control"])
        return float(np.median(got))

    def drawdown(label: str) -> float:
        return g3.mtm.max_drawdown(sr.account(s, label).net)

    out = {}
    for c in ("1x", "2x"):
        x, y = total(f"filter|{c}"), total(f"book|{c}")
        out[f"b2_{c}"] = {"filter": x, "book": y, "met": bool(x >= y)}
        x, y = drawdown(f"filter|{c}"), drawdown(f"book|{c}")
        out[f"drawdown_{c}"] = {"filter": x, "book": y, "met": bool(x <= y)}
    x, y = over_spy("filter"), over_spy("book")
    out["b7"] = {"filter": x, "book": y, "offsets": list(offsets), "met": bool(x >= y)}
    return out


def paired_difference(gate: g3.GateV3, a: pd.Series, b: pd.Series) -> dict:
    """Mean yearly difference of two accounts' daily returns, with the 90% interval of the gate's paired bootstrap."""
    d = (a - b).to_numpy()
    boot = d[g3.bootstrap_paths(gate, len(d))].mean(axis=1) * 252
    return {"per_year": float(d.mean() * 252), "interval_90": [float(v) for v in np.quantile(boot, [0.05, 0.95])]}


def run_filter(s: sr.Setup, reports: pd.DataFrame, column: dict[str, str]) -> tuple[dict, str]:
    rows = reports.assign(company=reports["company"].map(column)).dropna(subset=["company"])
    events = report_events(rows, s.data.dates, list(s.data.symbols))
    days = [d.astype(object) for d in s.data.dates]
    book = VERSIONS[BOOK]

    def filtered(when=None, name: str = f"{BOOK}~{FILTER}") -> BeforeReport:
        return BeforeReport(book, when or expected_from(events, days), nyse.sessions, name=name)

    main_rule = filtered()
    offsets = g3.control_offsets(s.gate)
    for c in COSTS:
        sr.play(s, f"book|{c:g}x", book, cost=c)
        sr.play(s, f"filter|{c:g}x", main_rule if c == 1.0 else filtered(), cost=c, n_trials=int(c == 1.0))
    for o in offsets[1:]:
        sr.play(s, f"book|start{o}", book, late=o)
        sr.play(s, f"filter|start{o}", filtered(), late=o)
    sr.play(s, "bound|exact_dates", filtered(exact_from(events, days), f"{BOOK}~exact_report_dates"))
    bought = {(s.data.dates[f["i"]].astype(object), f["symbol"]) for f in s.runs["book|1x"][0].fills
              if f["side"] == "buy"}
    return {"taken_off_the_list": len(main_rule.stopped),
            "buys_stopped": sum(x in bought for x in main_rule.stopped), "stocks_with_reports": len(events),
            "reports": int(sum(len(v) for v in events.values()))}, "filter|1x"


# ---------------------------------------------------------------- the SUE sleeve


def sue_events(s: sr.Setup, a, data_dir: Path) -> tuple[dict[str, tuple[Surprise, ...]], dict]:
    """The reports' SUE with the frozen settings ("base") and those of `sue_sd12`, and the coverage."""
    if a.fixture:
        rng = np.random.default_rng(797)
        ev = tuple(Surprise(s.data.symbols[j], i, float(rng.normal())) for n, j in enumerate(s.data.stocks.tolist())
                   for i in range(5 + (n * 7) % 63, len(s.data.dates), 21))
        return {"base": ev, "sue_sd12": ev[1:]}, {"made_up": len(ev)}
    from kaibot.data.fundamentals import Fundamentals

    facts = Fundamentals(data_dir / "fundamentals").facts
    reports, column = report_rows(s, data_dir, Path(a.universe_file))
    days, split = [d.astype(object) for d in s.data.dates], sue_mod.split_between(s.data)
    base, cover = sue_mod.surprises(reports, facts, column, days, split)
    other, _ = sue_mod.surprises(reports, facts, column, days, split, **SD12)
    return {"base": tuple(base), "sue_sd12": tuple(other)}, cover


def run_sue(s: sr.Setup, a, data_dir: Path) -> tuple[dict, str, SurpriseDrift]:
    ev, cover = sue_events(s, a, data_dir)
    rule = SurpriseDrift(ev["base"], int(a.variant.removeprefix("sue_sec_h")), name=a.variant)
    for c in COSTS:
        sr.play(s, f"{a.variant}|{c:g}x", rule, cost=c, n_trials=int(c == 1.0))
    for name, kw in NEIGHBOURS.items():
        n = rule.with_params(name=f"{a.variant}~{name}", events=ev.get(name, ev["base"]), **kw)
        sr.play(s, f"neighbour|{name}", n, n_trials=1)
    return cover, f"{a.variant}|1x", rule


# ---------------------------------------------------------------- one run


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--variant", required=True, choices=VARIANTS)
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2016-01-04", help="first session loaded (the warm-up)")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--fixture", action="store_true", help="the committed made-up prices and made-up reports (tests)")
    ap.add_argument("--control-runs", type=int, default=CONTROL_RUNS, help="the SUE sleeve's; the filter has none")
    ap.add_argument("--out", default=None, help="report directory (default <data>/reports)")
    ap.add_argument("--trials", default=None, help="trial registry (default <data>/trials.jsonl; '' = none, fixture)")
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    data_dir = Path(a.data)
    trials_mod.guard(RULE)  # registered before any data is read
    trials_mod.guard(BOOK)
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)
    holdout.enforce(script=__file__, end=a.end, rule=RULE, opening=a.open_holdout, data=data_dir)
    pre = prereg_mod.load(RULE)
    if a.variant != FILTER and not a.fixture:  # before any price is loaded
        from kaibot.data.fundamentals import Fundamentals

        try:
            sue_mod.eps_rows(Fundamentals(data_dir / "fundamentals").facts)
        except sue_mod.NoEPS as e:
            raise SystemExit(f"{a.variant}: not testable. {e}") from None
    t0 = time.time()
    s = sr.load(data_dir, Path(a.universe_file), fixture=a.fixture, start=a.start, end=a.end)
    print(f"{a.variant}: {s.window[0]} to {s.window[1]}, universe {s.universe}, fill {s.source['fill']}", flush=True)
    rule = None
    if a.variant == FILTER:
        reports, column = (fixture_reports(s), {x: x for x in s.data.symbols}) if a.fixture \
            else report_rows(s, data_dir, Path(a.universe_file))
        coverage, main_label = run_filter(s, reports, column)
    else:
        coverage, main_label, rule = run_sue(s, a, data_dir)
    run_at = datetime.now(UTC)
    tag = f"{RULE}_{a.variant}_{s.universe}_{run_at.strftime('%Y%m%dT%H%M%S')}"
    bills = tbill_mod.find(data_dir)
    if trials_path is not None:
        sr.log_trials(s, trials_path, tag, run_at, lambda label: BOOK if label.startswith("book") else RULE, bills)
    source = {**s.source, "run_at": run_at.isoformat(timespec="seconds")}
    years = sr.by_year(s, main_label)
    out = {"run_at": source["run_at"], "code_sha": sr.code_sha(), "rule": RULE, "variant": a.variant,
           "prereg_sha256": pre.sha256, "gate_sha": s.gate.sha, "holdout": holdout.stamp(None),
           "data_snapshot": snapshot.store_snapshot(data_dir), "universe": s.universe, "data": s.info,
           "window": s.window, "minutes": s.minutes, "source": source, "coverage": coverage, "by_year": years,
           "rows": [r for _, r in s.runs.values()]}
    if a.variant == FILTER:
        marks = filter_marks(s, g3.control_offsets(s.gate))
        diff = paired_difference(s.gate, sr.account(s, "filter|1x").net, sr.account(s, "book|1x").net)
        ok = all(m["met"] for m in marks.values()) and coverage["buys_stopped"] > 0  # else no test
        out |= {"filter_marks": marks, "paired_difference": diff, "passes_as_a_filter": ok}
        lines = [f"| {k} | {m['filter']:.4f} | {m['book']:.4f} | {'holds' if m['met'] else 'FAILS'} |"
                 for k, m in marks.items()]
        head = "Not worse in this sample, unproven" if ok else "Does not pass as a filter"
        text = (f"# {RULE}: {FILTER}\n\n**{head}.** "
                f"It stopped {coverage['buys_stopped']} buys the book alone made that session (and took "
                f"{coverage['taken_off_the_list']} candidates off the list in all). Fill: {source['fill']}"
                f"{'' if source['fill'] == 'at_1550' else ' (provisional: gate v3 asks for the 15:50 price)'}.\n\n"
                "| Mark | With the filter | The book alone | |\n|---|---|---|---|\n" + "\n".join(lines) +
                f"\n\nYearly difference {diff['per_year']:.2%}, 90% interval {diff['interval_90'][0]:.2%} to "
                f"{diff['interval_90'][1]:.2%}. The run `bound, exact_dates` looks ahead: a bound, never a result.\n\n"
                + sr.tables(s, years))
    else:
        control = None
        if a.control_runs > 0:
            run = s.runs[main_label][0]
            control = mc.exposure_matched_control(
                s.market, s.pol, mc.VERSIONS[BOOK], run.book, run, s.i0, s.i1, runs=a.control_runs, seed=CONTROL_SEED,
                equity0=sr.EQUITY0, costs=costs_for(sr.COST_MODEL),
                pool=lambda e: rule.pool(s.data.view(e - 1)),  # the stocks with a signal at the decision
                progress=lambda n: print(f"  random control: {n} of {a.control_runs}", flush=True)
                if n % 100 == 0 else None)
        rep = g3.evaluate_sleeve(
            s.gate, rule=RULE, account=sr.account(s, main_label, control=control),
            neighbours={k.split("|")[1]: sr.account(s, k) for k in s.runs if k.startswith("neighbour")}, prereg=pre,
            source=source, tbill=bills, first_run_at=run_at, as_of=run_at,
            registry=trials_mod.load(trials_file=trials_path) if trials_path is not None else None)
        bad = [m for m in ("s1", "s2", "s6") if not rep["marks"][m]["met"]]
        out |= {"gate_v3_sleeve": rep, "rejected": bool(bad), "rejected_because": bad, "control": control}
        head = f"Rejected: {', '.join(m.upper() for m in bad)} not met" if bad else "Not rejected by S1, S2 and S6"
        text = f"# {RULE}: {a.variant}\n\n**{head}.**\n\n{g3.render_sleeve(rep)}\n{sr.tables(s, years)}"
    out["runtime_s"] = round(time.time() - t0, 1)
    out["file"] = sr.write(s, Path(a.out or data_dir / "reports"), tag, out, text)
    return out


if __name__ == "__main__":
    main()
