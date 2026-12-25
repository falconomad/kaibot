"""Re-score every existing rule report under gate v3 WITHOUT re-running any rule (M11 ticket 2.5, issue #456).

.venv/bin/python scripts/gate_v3_rescore.py                      reads data/reports, writes the table
.venv/bin/python scripts/gate_v3_rescore.py --data data --out docs/research/results

Reads only what earlier runs wrote: the report JSON files and daily CSVs under <data>/reports, the trial registry
<data>/trials.jsonl and the Treasury-bill file <data>/inputs/fred_dtb3.json (scripts/fetch_tbill.py). It runs
no simulator, loads no price bar and logs no trial. Writes <out>/gate_v3_rescore.md and .json.

What it does, per rule and kind of run (the newest report of each):
1. cuts the account's daily returns to gate v3's research window (2017-05-01 to 2024-12-31). Sessions in the
   hold-out are dropped before any number is computed FROM THE DAILY FILES (S1, S2, S4, S5). One number cannot
   be cut: the control's p-value (S3 and the correction across families) is the one the earlier report stored,
   over that report's whole window, hold-out sessions included when the run went past 2024-12-31. Recomputing
   it needs a re-run. The table marks those rows;
2. scores the sleeve marks S1 to S6 of decision 16 (kaibot.evaluation.gate_v3);
3. applies Holm's correction across the rule families, using the best-evidenced run of each rule for its family's
   p-value (the engine with SimBroker before the research harness, the point-in-time universe before today's list).

A re-score is information, not a verdict: every rule here was pre-registered before decision 16, so none can
`pass`. A mark that the existing report cannot support is shown as unknown with the reason (for example a control
that drew from the whole universe for a rule that picks among companies with a headline).

Books (#456, decision 16 section 5; the index core #458 and the core with its sleeve #459): a report that holds a
book test (`gate_v3_book`, written by scripts/index_core.py and scripts/index_core_book.py) is NOT scored as a
sleeve. For each book, index cap and universe, the newest report is re-scored with `gate_v3.evaluate_book` from its
own daily files: the judged account (`base|1x` / `book|1x`), its pre-declared neighbours, the sleeve verdict its
run stored (`gate_v3_sleeve`, the book script's sleeve test) and the budgets the engine ran. SPY is the series the
run wrote beside its report (`spy_daily.csv`), else the longest total-return series of the folder. Nothing is
re-run. The table shows the verdict the run gave next to the re-score and says when they differ (for example a
report scored under an earlier `config/gate_v3.yaml`). A book report's rows never enter the sleeve table or the
family correction. Its sleeve test is the book script's own, shown with the book.

Gate v3.1 (decision 18, #701): each book row lists N, the configurations of its book idea in the registry, which
B2's chance test deflates by; and a verdict is printed with "hindsight" when an amendment of the pre-registration
was committed after the first logged run.

Gate v3.1, B7 (decision 18 section 10, #706): a book with a return sleeve is re-scored against its budget-matched
control book from the report's own daily files (`control_book.pairs`: the book and its control at each start
offset). A book report written before #706 has no control book, so its B7 is unknown.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import mtm, prereg, rescore_series, results, snapshot, supersede, tbill, trials  # noqa: E402

EVIDENCE = {"engine_core": 0, "spy_engine": 0, "core": 1, "oneshots": 1, "spy_trend": 1, "spy": 2, "multiday": 3,
            "walkforward": 4}


def evidence_rank(row: results.Row) -> tuple:
    """Lower is better evidence: the engine first, then the point-in-time universe, then cost model v2."""
    cm = row.meta.get("cost_model_row") or row.meta.get("cost_model")
    return (EVIDENCE.get(row.set, 5), 0 if row.meta.get("universe_mode") == "point_in_time" else 1,
            0 if cm == "v2" else 1, row.label)


def gate_rule(gate: g3.GateV3, row: results.Row) -> str:
    """The name the rule has in config/gate_v3.yaml: its own, else the rule of the report it is a version of. #876
    (S-17): a walk-forward experiment ("control", "high_vix", ...) is a run of `dip_reversal`."""
    if row.set == "walkforward" and not gate.family_of(row.rule) and gate.family_of(WALKFORWARD_RULE):
        return WALKFORWARD_RULE
    if gate.family_of(row.rule) or not row.meta.get("report_rule"):
        return row.rule
    return row.meta["report_rule"] if gate.family_of(row.meta["report_rule"]) else row.rule


def not_the_rules_p(gate: g3.GateV3, row: results.Row) -> str | None:
    """#1244 (audit 4 R-5): why a row's p-value may never stand for its rule, or None. A run superseded by a recorded
    defect (`supersede.mark_row`: the 501-key view of #812) is not current; a variant scored under its parent rule
    (`weekly_fall_rebound_20` under `weekly_fall_rebound`, through the report's `report_rule`) is another
    configuration, not the pre-registered base. Walk-forward experiments stay runs of their rule (#876)."""
    if supersede.mark_row(row):
        return supersede.MARK
    name = gate_rule(gate, row)
    if name != row.rule and row.set != "walkforward":
        return f"variant {row.rule} of {name}, not its pre-registered base"
    return None


def pick_rule_p(gate: g3.GateV3, base_rows, check) -> tuple[dict[str, float | None], dict[str, dict]]:
    """Pass 1: one p-value per rule, from its best-evidenced CURRENT base run whose p-value may enter Holm (#704,
    decision 18 s.8: final_requires met, enough runs, a matched control, no hold-out session). Every other p-value
    is kept greyed out: shown, never in the correction (it counts as 1 there). #1244: a superseded run or a variant
    (`not_the_rules_p`) is never taken, neither for Holm nor as the greyed figure. `check(name, row)` -> (p, why)."""
    rule_p: dict[str, float | None] = {}
    greyed: dict[str, dict] = {}
    for row in sorted(base_rows, key=evidence_rank):
        name = gate_rule(gate, row)
        if name in rule_p or gate.rule(name) is None or not_the_rules_p(gate, row):
            continue
        p, why = check(name, row)
        if p is None:
            continue
        if not why:
            rule_p[name] = p
            greyed.pop(name, None)
        elif name not in greyed:
            greyed[name] = {"p": p, "why": why, "report": row.report, "label": row.label}
    return rule_p, greyed


def account(row: results.Row, spy) -> g3.Account | None:
    d = results.daily(row)
    if d is None or spy is None:
        return None
    return g3.Account(d["ret"], spy[0], d.get("exposure"), d.get("cost"), row.control,
                      row.meta.get("universe_mode") or "today",
                      intraday_exposure=d.get("exposure_intraday"),  # #703: an intraday rule's time in SPY
                      intraday_fills=row.set in INTRADAY_ENGINE_SETS)  # #876 (S-7)


WALKFORWARD_RULE = "dip_reversal"  # scripts/walk_forward.py logs every experiment under this rule
# #876 (S-7): the engine path of an intraday rule: its fills are intraday, so its daily file must say how long it held
INTRADAY_ENGINE_SETS = ("spy_engine", "spy_cost_rerun")


def fill_of(execution) -> str:
    """#876 (S-8): the fill a run's near-close orders got, as `final_requires.fill` names it."""
    return {"at_1550": "at_1550", "close": "close"}.get(execution, "not stated")


def source_of(row: results.Row, spy_kind: str | None) -> dict:
    cm = row.meta.get("cost_model_row") or row.meta.get("cost_model")
    return {"engine": row.meta.get("engine"), "cost_model": cm or "not stated",
            "fill": fill_of(row.meta.get("execution")),
            "data_repairs": bool(row.meta.get("universe_mode") == "point_in_time"
                                 and row.meta.get("bars") in (None, "store")),
            "benchmark": spy_kind or "not stated", "report": row.report, "run_at": row.meta.get("run_at"),
            "code_sha": row.meta.get("code_sha")}


def holdout_sessions(gate: g3.GateV3, row: results.Row) -> int:
    """Sessions of the row's daily file after the research window (its control saw them)."""
    d = results.daily(row)
    return 0 if d is None else int((d.index > gate.window[1]).sum())


def holm_check(gate: g3.GateV3, name: str, row: results.Row, pool) -> tuple[float | None, list[str]]:
    """#704: the row's control p-value and why it may not enter Holm (empty: it may)."""
    f, rep = row_report(row)
    spy = results.spy(f, rep, pool) if f is not None else None
    return g3.holm_input(gate, name, row.control, source_of(row, spy[1] if spy else None),
                         holdout_sessions(gate, row))


_REPORTS: dict[str, tuple] = {}


def row_report(row: results.Row) -> tuple:
    return _REPORTS.get(row.report, (None, None))


def first_run(registry, rule: str) -> datetime | None:
    stamps = sorted(str(r["ts"]) for r in registry.rows if r.get("strategy") == rule and r.get("ts"))
    try:
        return datetime.fromisoformat(stamps[0].replace("Z", "+00:00")) if stamps else None
    except ValueError:
        return None


def is_book_report(gate: g3.GateV3, rep: dict) -> bool:
    """A report of a book test (#456): it holds `gate_v3_book`, or it is named after a book under `books:`."""
    return isinstance(rep.get("gate_v3_book"), dict) or any(
        isinstance(rep.get(k), str) and gate.book(rep[k]) is not None for k in ("book", "rule"))


BOOK_BASE = ("base|1x", "book|1x")  # the judged account of scripts/index_core.py / scripts/index_core_book.py
BOOK_NEIGHBOUR = ("neighbour|", "book_neighbour|")


def book_name(rep: dict) -> str:
    return str(rep.get("book") or rep.get("rule") or (rep.get("gate_v3_book") or {}).get("rule") or "?")


def book_key(rep: dict) -> tuple[str, str, str]:
    """(book, index cap at Hunter, universe). A report written before `--index-cap` existed (#458) records no cap: it
    ran at config/index_core.yaml's, 27% since #600 (23 Nov 2026, before any book run)."""
    cap = rep.get("index_cap_pct", 27.0)
    return (book_name(rep), f"{float(cap):g}%", str(rep.get("universe") or "?"))


def control_books(rep: dict, rows: dict) -> dict | None:
    """#706: {start offset: (the book's daily net returns, its control book's)} from the report's `control_book`
    pairs and their daily files; None when the report has no control book (written before #706)."""
    cb = rep.get("control_book") if isinstance(rep.get("control_book"), dict) else None
    pairs = (cb or {}).get("pairs") if isinstance((cb or {}).get("pairs"), dict) else None
    if not pairs:
        return None
    out = {}
    for k, labels in pairs.items():
        if not (isinstance(labels, list) and len(labels) == 2 and all(lb in rows for lb in labels)):
            continue
        b, c = (results.daily(rows[lb]) for lb in labels)
        if b is not None and c is not None and str(k).isdigit():
            out[int(k)] = (b["ret"], c["ret"])
    return out


def _series(gate: g3.GateV3, acc: g3.Account, folder: Path | None) -> dict | None:
    """#1245 (R-6): the series the row was judged on, committed under <out>/rescore_series/ (None: not written)."""
    return None if folder is None else rescore_series.write(rescore_series.frame(gate, acc), folder)


def rescore_books(gate: g3.GateV3, found, pool, registry, bills, root: Path, as_of,
                  series_dir: Path | None = None) -> tuple[list, list]:
    """(one re-scored row per book, index cap and universe: the newest report of each; the book reports that
    could not be scored). Reads only the reports' daily files; nothing is re-run."""
    newest: dict[tuple, tuple] = {}
    for f, rep in found:  # oldest first, so the newest report of a key wins
        newest[book_key(rep)] = (f, rep)
    out, skipped = [], []
    for key, (f, rep) in sorted(newest.items()):
        name = key[0]
        rows = {r.label: r for r in results.rows(f, rep)}
        base = next((rows[k] for k in BOOK_BASE if k in rows), None)
        spy = results.spy(f, rep, pool)
        d = results.daily(base) if base is not None else None
        if d is None or spy is None:
            why = "no judged account (base|1x / book|1x) with a daily file" if d is None else \
                "no SPY series for its sessions"
            skipped.append({"rule": name, "run": f"book, index cap {key[1]}, {key[2]}", "report": f.name,
                            "why": why, "summary": {}})
            continue
        uni = "point_in_time" if key[2] in ("pit", "point_in_time") else key[2]
        acc = g3.Account(d["ret"], spy[0], d.get("exposure"), d.get("cost"), None, uni)
        nb = {}
        for label, r in rows.items():
            if label.startswith(BOOK_NEIGHBOUR) and (nd := results.daily(r)) is not None:
                nb[label.split("|", 1)[1]] = nd["ret"]
        stored_sleeve = rep.get("gate_v3_sleeve") if isinstance(rep.get("gate_v3_sleeve"), dict) else None
        listed = gate.book(name) or {}
        if stored_sleeve is not None:
            sleeves = {str(stored_sleeve.get("rule")): str(stored_sleeve.get("verdict"))}
        elif not (listed.get("sleeves") or {}):
            sleeves = {}  # a book without a return sleeve: B6 holds with the empty mapping
        else:
            sleeves = None  # a listed sleeve without a stored verdict: B6 unknown
        ran = (rep.get("budgets") or {}).get("engine") if isinstance(rep.get("budgets"), dict) else None
        if ran is None and not (listed.get("sleeves") or {}):
            ran = {}
        try:
            reg = prereg.load(name, root)
        except prereg.PreregError:
            reg = None
        src = rep.get("source") if isinstance(rep.get("source"), dict) else {}
        controls = control_books(rep, rows)
        try:
            rep3 = g3.evaluate_book(gate, book=name, account=acc, neighbours=nb, sleeves=sleeves, prereg=reg,
                                    source={"fill": fill_of(src.get("execution")), **src, "report": f.name,
                                            "run_at": rep.get("run_at"), "code_sha": rep.get("code_sha")},
                                    registry=registry, first_run_at=first_run(registry, name), tbill=bills,
                                    as_of=as_of, ran_budgets=ran, control_books=controls, blocks=True)
        except ValueError as e:
            skipped.append({"rule": name, "run": f"book, index cap {key[1]}, {key[2]}", "report": f.name,
                            "why": str(e), "summary": {}})
            continue
        stored = rep.get("gate_v3_book") if isinstance(rep.get("gate_v3_book"), dict) else {}
        out.append({"book": name, "index_cap": key[1], "universe": key[2], "report": f.name,
                    "run_at": rep.get("run_at"), "gate_v3": rep3, "spy": spy[1],
                    "cash": gate.book_cash(rep.get("run_at")),  # #1248: the convention, per row
                    "series": _series(gate, acc, series_dir),  # #1245
                    "data_snapshot": rep.get("data_snapshot") if isinstance(rep.get("data_snapshot"), dict) else None,
                    "universe_keys": results.universe_keys(rep),
                    "superseded": supersede.mark(report=f.name, run_at=rep.get("run_at"), universe_mode=key[2],
                                                 rule=name, keys=results.universe_keys(rep)),
                    "sleeve_test": None if stored_sleeve is None else {
                        "rule": stored_sleeve.get("rule"), "verdict": stored_sleeve.get("verdict")},
                    "at_run": {"verdict": stored.get("verdict"), "gate_sha": stored.get("gate_sha"),
                               "marks": {k: (v or {}).get("met") for k, v in (stored.get("marks") or {}).items()}}})
    return out, skipped


def rescore(data: Path, root: Path = ROOT, as_of: datetime | None = None, series_dir: Path | None = None) -> dict:
    """`series_dir` (#1245): where each scored row's series is written (`rescore_series`); None writes none."""
    gate = g3.GateV3.load(root)
    folder = data / "reports"
    everything = results.reports(folder)
    if as_of is None and (newest := results.reports_as_of(everything)):
        as_of = datetime.fromisoformat(newest)  # #452: the newest report's time, so a rerun writes the same file
    found = [(f, rep) for f, rep in everything if not is_book_report(gate, rep)]
    book_found = [(f, rep) for f, rep in everything if is_book_report(gate, rep)]
    every = [r for f, rep in found for r in results.rows(f, rep)]
    # #1015: a run on a hand-picked custom list is a trial of its own (its own row and configuration key in the trial
    # registry, where it counts) and never a rule's verdict: listed with its label, never scored or a neighbour here
    hand_picked = sorted({(r.report, r.rule) for r in every if r.meta.get("universe_mode") == "hand_picked"})
    every = [r for r in every if r.meta.get("universe_mode") != "hand_picked"]
    by_file = dict((f.name, (f, rep)) for f, rep in found)
    _REPORTS.clear()
    _REPORTS.update(by_file)
    pool = results.spy_pool(folder)
    bills = tbill.find(data)
    registry = trials.load(None, data / "trials.jsonl")
    books, books_skipped = rescore_books(gate, book_found, pool, registry, bills, root, as_of, series_dir)
    base = results.newest_per_rule(every)
    neighbours = {}
    for r in every:
        if r.role == "neighbour" and r.neighbour and r.cost in (None, 1.0, "0.5 bp") and r.meta.get("fill") in (
                None, "base"):
            neighbours.setdefault((r.report, r.rule), {})[r.neighbour] = r

    # pass 1: one p-value per rule (pick_rule_p)
    rule_p, greyed = pick_rule_p(gate, base.values(), lambda name, row: holm_check(gate, name, row, pool))
    fam_p = g3.family_p(gate, rule_p)
    fam_grey = {f: {r: greyed[r] for r in b["rules"] if r in greyed and r not in rule_p}
                for f, b in gate.families.items()}

    # pass 2: the marks
    out, skipped = [], []
    for (rule, kind), row in sorted(base.items(), key=lambda kv: (kv[0][0], evidence_rank(kv[1]))):
        f, rep = by_file[row.report]
        spy = results.spy(f, rep, pool)
        acc = account(row, spy)
        name = gate_rule(gate, row)
        if acc is None or acc.exposure is None:
            why = "no daily file" if row.daily_file is None else (
                "no SPY series for its sessions" if spy is None else "the daily file has no exposure column")
            skipped.append({"rule": rule, "run": kind, "report": row.report, "why": why, "summary": row.summary})
            continue
        nb = {k: a for k, r in neighbours.get((row.report, row.rule), {}).items()
              if (a := account(r, spy)) is not None}
        try:
            reg = prereg.load(name, root)
        except prereg.PreregError:
            reg = None
        fam = gate.family_of(name)
        try:
            rep3 = g3.evaluate_sleeve(gate, rule=name, account=acc, neighbours=nb, prereg=reg,
                                      source=source_of(row, spy[1]), registry=registry,
                                      first_run_at=first_run(registry, name), tbill=bills,
                                      other_family_p={k: v for k, v in fam_p.items() if k != fam}, as_of=as_of,
                                      blocks=True)
        except ValueError as e:
            skipped.append({"rule": rule, "run": kind, "report": row.report, "why": str(e), "summary": row.summary})
            continue
        v2 = rep.get("gate_b")
        hp, hwhy = holm_check(gate, name, row, pool)
        out.append({"rule": rule, "scored_as": name, "run": kind, "report": row.report, "label": row.label,
                    "evidence_rank": list(evidence_rank(row))[:3], "gate_v2": v2 if isinstance(v2, list | dict)
                    else None, "gate_v3": rep3,
                    "holm_input": {"p": hp, "enters_holm": hp is not None and not hwhy, "why_not": hwhy},
                    "universe_keys": row.meta.get("universe_keys"), "superseded": supersede.mark_row(row),
                    "data_snapshot": row.meta.get("data_snapshot"),  # #1245
                    "series": _series(gate, acc, series_dir)})
    return {"generated_at": (as_of or datetime.now(UTC)).isoformat(timespec="seconds"), "gate_sha": gate.sha,
            "window": [str(gate.window[0].date()), str(gate.window[1].date())], "level": gate.level,
            "families": {f: {"rules": list(b["rules"]), "p": fam_p[f], "greyed": fam_grey[f]}
                         for f, b in gate.families.items()},
            "holm": g3.holm(fam_p, gate.level), "rule_p": rule_p, "rule_p_greyed": greyed, "tbill": bills is not None,
            "registry": registry.summary(), "reports_read": len(everything),
            "series_rates": None if series_dir is None or bills is None else
            rescore_series.write(rescore_series.rates_frame(gate, bills), series_dir),
            "other_files": results.other_files(folder), "rows": out, "books": books,
            "skipped": skipped + books_skipped,
            "hand_picked": [{"report": f, "rule": r, "label": "hand-picked list: hindsight and survivorship bias"}
                            for f, r in hand_picked]}


DAGGER = "†"  # a control p-value from a report whose window ran into the hold-out


def _cell(mark: dict) -> str:
    return {True: "pass", False: "FAIL", None: "?"}[mark["met"]]


def _num(x, fmt="{:.2%}") -> str:
    return "n/a" if x is None else fmt.format(x)


def _pcell(r: dict, n3: dict) -> str:
    """The control p of a sleeve row; greyed out (italics) when it may not enter Holm (#704)."""
    p = n3.get("p_value")
    if p is None:
        return "n/a"
    cell = f"{p:.4f}{DAGGER if r['gate_v3'].get('sessions_in_holdout_dropped') else ''}"
    return cell if (r.get("holm_input") or {}).get("enters_holm") else f"_{cell} (greyed)_"


def _hcell(r: dict, n3: dict) -> str:
    if n3.get("holm_adjusted") is None:
        return "n/a"
    return _num(n3["holm_adjusted"], "{:.4f}") if (r.get("holm_input") or {}).get("enters_holm") else "_greyed_"


def _control_cell(mark: dict | None) -> str:
    nums = (mark or {}).get("numbers") or {}
    sp = nums.get("cagr_points_over_control")
    if not sp:
        return "n/a" if (mark or {}).get("met") is True else "-"
    iv = nums.get("cagr_points_over_control_interval")
    return (f"{sp['median']:.2f} pts ({sp['min']:.2f} to {sp['max']:.2f}, {sp['n']} offsets)"
            + (f"; 90% interval {iv[0]:.2f} to {iv[1]:.2f}" if iv else ""))


def _iv(x, fmt="{:.2f}") -> str:
    return "n/a" if not x else f"{fmt.format(x[0])} to {fmt.format(x[1])}"


def _power(res: dict) -> list[str]:
    """#875 (audit 3 S-5): every verdict's power line, sleeves (S4) and books (B2's chance test)."""
    out = ["", "## Power of each verdict (printed, never judged)", "",
           f"How often the deflated-Sharpe test would pass a rule with real skill: for sleeves (S4) a true "
           f"information ratio of the active return of {mtm.POWER_IR:g} a year; for books (B2's chance test) a "
           f"true gain of the book's Sharpe over SPY's of {mtm.POWER_SHARPE_GAIN:g} a year: two different "
           "quantities (#1270, R-13). Same N, hurdle and sampling error as the verdict; the JSON also holds the "
           f"power at {', '.join(f'{x:g}' for x in mtm.POWER_GRID)} (`power_grid`). A low number means a fail says "
           "little.", "",
           "| Rule or book | Run | N | Power |", "|---|---|---|---|"]
    for r in res["rows"]:
        n = (r["gate_v3"]["marks"].get("s4") or {}).get("numbers") or {}
        out.append(f"| {r['rule']} | {r['run']} | {_num(n.get('configurations'), '{:,}')} | "
                   f"{_num(n.get('power'), '{:.0%}')} |")
    for b in res.get("books", []):
        ch = ((b["gate_v3"]["marks"].get("b2") or {}).get("numbers") or {}).get("chance") or {}
        out.append(f"| {b['book']} | index cap {b['index_cap']} | "
                   f"{_num((b['gate_v3'].get('book_configurations') or {}).get('configurations'), '{:,}')} | "
                   f"{_num(ch.get('power'), '{:.0%}')} |")
    return out


def _sensitivity(res: dict) -> list[str]:
    """#876 (S-6, #709): the addendum's numbers at the judged block and at 60 and 120 sessions, side by side."""
    books = [b for b in res.get("books", []) if (b["gate_v3"].get("block_sensitivity") or {})]
    rows = [r for r in res["rows"] if (r["gate_v3"].get("block_sensitivity") or {}).get("s1")]
    if not books and not rows:
        return []
    out = ["", "## Bootstrap block sensitivity (pre-registered addendum, #709)", "",
           "Printed, never judged (`docs/prereg/addenda/gate_v3_bootstrap_blocks.md`): the verdict is the one at the "
           "judged mean block of 20 sessions. Same 2,000 runs, seed 16 and 90% interval at each block; point "
           "estimates do not change. A pass whose chance test fails at a longer block reads `block-sensitive`."]
    if books:
        out += ["", "| Book | Index cap | Block | CAGR over SPY, points | Total return over SPY, points | Drawdown "
                "over SPY's | Share beating SPY | Share with a shallower drawdown | se of the Sharpe gain | Hurdle | "
                "DSR |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        for b in books:
            s = b["gate_v3"]["block_sensitivity"]
            for blk in sorted((k for k in s if k.isdigit()), key=int):
                x = s[blk]
                out.append(f"| {b['book']} | {b['index_cap']} | {blk} | "
                           f"{_iv(x.get('cagr_vs_spy_points_interval'))} | "
                           f"{_iv(x.get('total_return_vs_spy_points_interval'))} | "
                           f"{_iv(x.get('max_drawdown_vs_spy_interval'))} | "
                           f"{_num(x.get('bootstrap_share_beating_spy'), '{:.1%}')} | "
                           f"{_num(x.get('bootstrap_share_shallower_drawdown'), '{:.1%}')} | "
                           f"{_num(x.get('se'), '{:.3f}')} | {_num(x.get('hurdle'), '{:.3f}')} | "
                           f"{_num(x.get('dsr'), '{:.3f}')} |")
    if rows:
        out += ["", "| Rule | Run | S1 interval at 20 | at 60 | at 120 |", "|---|---|---|---|---|"]
        for r in rows:
            s = r["gate_v3"]["block_sensitivity"]["s1"]
            out.append(f"| {r['rule']} | {r['run']} | " + " | ".join(
                _iv((s.get(k) or {}).get("interval"), "{:.2%}") for k in ("20", "60", "120")) + " |")
    return out


SUP = "superseded by #812"


def _sup(r: dict) -> str:
    """#870: the mark of a row (or book) scored from a 501-key report; the replacement is listed below the table."""
    return f" **{SUP}**" if r.get("superseded") else ""


def render(res: dict) -> str:
    out = ["# Gate v3 re-score of the existing rule reports", "",
           f"Generated {res['generated_at']} by `scripts/gate_v3_rescore.py` from {res['reports_read']} reports. No "
           "rule was re-run. Marks are those of decision 16 (`docs/decisions/16_gate_v3.md`), judged on "
           f"{res['window'][0]} to {res['window'][1]}; later sessions were dropped before any number was computed "
           "from the daily files. The exception is the control's p-value (S3, the Holm column and the families "
           "table): it is the earlier report's own figure over that report's whole window. Where that window ran "
           "into the hold-out the p-value is marked with a dagger (†): it has seen hold-out sessions and is not a "
           "research-window number.",
           "", "**This is a re-score, not a verdict.** Every rule below was pre-registered before decision 16, so "
           "none can pass gate v3; `provisional` means every mark that could be scored holds. Gate v2's verdicts "
           "stand as they were given.", "",
           "Idle cash (#1248, one convention per test, printed on every row): sleeves "
           + ("with Treasury bills on both sides (the bills cancel for a selection sleeve)" if res["tbill"] else
              "at 0% on both sides (no bill-rate file: run scripts/fetch_tbill.py)")
           + "; books judged at 0% on this table (`book.cash.judged` in config/gate_v3.yaml), the T-bill view "
             "in the JSON. Decision 23: a book run made on or after 4 Dec 2026 is judged with T-bills on the "
             "hold-out" + f". Trial registry: {res['registry']['configurations']:,} configurations in all, from "
           f"{res['registry'].get('runs', res['registry'].get('rows', 0)):,} runs"
           + (f"; {res['registry']['superseded_rows']:,} runs replaced by their re-run after a recorded defect "
              f"count 0 ({res['registry']['configurations_replaced_by_reruns']:,} configurations; decision 21)"
              if res["registry"].get("superseded_rows") else "") + ".", "",
           "| Rule | Run | Exposure | Idle cash | Active return a year | 90% interval | t | At 2x costs | Control p | "
           "Holm-adjusted | Deflated Sharpe (N) | S1 | S2 | S3 | S4 | S5 | S6 | Gate v3 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        g, m = r["gate_v3"], r["gate_v3"]["marks"]
        n1, n2, n3, n4 = (m[k]["numbers"] for k in ("s1", "s2", "s3", "s4"))
        out.append(
            f"| {r['rule']} | {r['run']}{_sup(r)} | {_num(g['statistics']['mean_exposure'], '{:.0%}')} | "
            f"{g['statistics'].get('cash') or '?'} | {_num(n1['annualised'])} | "
            f"{_num(n1['interval'][0])} to {_num(n1['interval'][1])} | {n1['t']:.2f} | "
            f"{_num((n2.get('active_return_at') or {}).get('2x'))} | {_pcell(r, n3)} | "
            f"{_hcell(r, n3)} | {_num(n4.get('dsr'), '{:.3f}')}"
            f"{' (' + format(n4['configurations'], ',') + ')' if n4.get('configurations') else ''}"
            # A1-D3: a primary rule is judged at N = 1; the family's figure stands beside it, for information
            + (f"; family {n4['family_dsr']:.3f} ({n4['family_configurations']:,}), not judged"
               if n4.get("family_dsr") is not None else "") + " | "
            + " | ".join(_cell(m[k]) for k in ("s1", "s2", "s3", "s4", "s5", "s6"))
            + f" | {g.get('verdict_text') or g['verdict']} |")
    out += ["", "## The data each row read (#1245)", "",
            "A rerun by anyone reads the same inputs only when its data snapshot (a manifest hash of the daily store "
            "and the universe files, `kaibot.evaluation.snapshot`) is the same. Rows from runs made before #1245 "
            "recorded none.", ""]
    seen_snap: dict[str, dict | None] = {}
    for r in [*res["rows"], *res.get("books", [])]:
        seen_snap.setdefault(r["report"], r.get("data_snapshot"))
    recorded = {k: v for k, v in seen_snap.items() if v and v.get("id")}
    out += [f"- `{k}`: {snapshot.text(v)}" for k, v in sorted(recorded.items())]
    out.append(f"- {len(seen_snap) - len(recorded)} of {len(seen_snap)} reports recorded no data snapshot.")
    with_series = [r for r in [*res["rows"], *res.get("books", [])] if r.get("series")]
    out += ["", f"Series (#1245): {len(with_series)} of {len(res['rows']) + len(res.get('books', []))} scored rows "
                "have the daily series they were judged on committed under `rescore_series/` (research window only, "
                "named by its sha256, which the JSON records per row); CI re-derives S1, S2 and B1 to B3 from them "
                "(`kaibot.evaluation.rescore_series.check`)."]
    out += ["", "## Why a mark is unknown or failed", ""]
    for r in res["rows"]:
        why = [f"{k.upper()}: {v['why']}" for k, v in r["gate_v3"]["marks"].items()
               if v["met"] is not True and v["why"]]
        hi = r.get("holm_input") or {}
        if hi.get("p") is not None and not hi.get("enters_holm"):
            why.append("control p greyed out, not in Holm: " + ", ".join(hi.get("why_not") or []))
        if why:
            out.append(f"- **{r['rule']}** ({r['run']}): " + "; ".join(why) + ".")
    out += ["", "## Rule families and the correction", "",
            f"Holm's step-down at a family-wise level of {res['level']:g} over {len(res['families'])} families. A "
            "family's p-value is the smallest control p-value of its rules times the number of rules it lists; a "
            "family without a usable control counts as 1.", "",
            "Gate v3.1 (decision 18 section 8): only a p-value from a run that meets `final_requires` (the engine "
            "with SimBroker, cost model v2, data repairs, SPY total return), with enough control runs, a matched "
            "control (at most 0.5% of slots unfilled) and no hold-out session enters Holm. Every other p-value is "
            "shown greyed out, in italics with the reason, and counts as 1.", "",
            "| Family | Rules | Family p (in Holm) | Holm-adjusted | Clears the level | Greyed out (not in Holm) |",
            "|---|---|---|---|---|---|"]
    for f, body in res["families"].items():
        h = res["holm"][f]
        grey = "; ".join(f"_{r} p {g['p']:.4f}: {', '.join(g['why'])}_" for r, g in (body.get("greyed") or {}).items())
        out.append(f"| {f} | {', '.join(body['rules'])} | {_num(body['p'], '{:.4f}')} | "
                   f"{_num(h['adjusted'] if h['known'] else None, '{:.4f}')} | {'yes' if h['rejected'] else 'no'} | "
                   f"{grey or '-'} |")
    out += ["", "## Books (the book test, decision 16 section 5)", ""]
    if not res.get("books"):
        out.append("No book report was found.")
    else:
        out += ["B2 is the owner's goal metric (decision 24, 8 Dec 2026): the book beats SPY outright, its total "
                "return over the judged sessions above SPY's, and (#1247, decision 24 s.8.3) its maximum drawdown no "
                "deeper than 1.1x SPY's over the same sessions. Gate v3.1 (decision "
                "18): B2 also needs the chance test: the book's Sharpe over SPY's, deflated by N, the configurations "
                "logged for the book's idea. `hindsight` in the verdict: an amendment of the pre-registration was "
                "committed after the first logged run.", "",
                "Each book is re-scored from its own daily files (nothing re-run), judged at Hunter on the research "
                "window, with idle cash as its `Idle cash` cell says (#1248). A report that records no index cap "
                "ran at the config's 27% (#600). `At run` is the verdict the run itself gave. A book's sleeve test "
                "is the one its script ran (`gate_v3_sleeve`); its rows are not "
                "in the sleeve table or in the family correction above.", "",
                "| Book | Index cap at Hunter | Universe | Idle cash | CAGR | SPY CAGR | Max drawdown | "
                "SPY max drawdown | N (book idea) | B2 chance (deflated) | B1 | B2 | B3 | B4 | B5 | B6 | B7 | "
                "Book over control (median, range) | Sleeve test | Gate v3 | At run |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for b in res["books"]:
            g, m = b["gate_v3"], b["gate_v3"]["marks"]
            n = m["b2"]["numbers"]
            same = b["at_run"]["verdict"] == g["verdict"] and all(
                b["at_run"]["marks"].get(k) == m[k]["met"] for k in m if k in b["at_run"]["marks"])
            at = b["at_run"]["verdict"] or "n/a"
            if not same:
                at += " (differs" + ("; scored under another gate_v3.yaml" if b["at_run"]["gate_sha"] not in (
                    None, g["gate_sha"]) else "") + ")"
            st = b["sleeve_test"]
            nb, ch = g.get("book_configurations") or {}, n.get("chance") or {}
            ncell = f"{nb['configurations']} ({nb['idea']})" if nb.get("configurations") is not None else \
                f"? ({nb.get('idea', b['book'])})"
            out.append(f"| {b['book']} | {b['index_cap']} | {b['universe']}{_sup(b)} | "
                       f"{(b.get('cash') or {}).get('text', '?')} | {_num(n.get('cagr'))} | "
                       f"{_num(n.get('spy_cagr'))} | {_num(n.get('max_drawdown'))} | "
                       f"{_num(n.get('spy_max_drawdown'))} | {ncell} | {_num(ch.get('dsr'), '{:.3f}')} | "
                       + " | ".join(_cell(m[k]) if k in m else "?" for k in ("b1", "b2", "b3", "b4", "b5", "b6", "b7"))
                       + f" | {_control_cell(m.get('b7'))}"
                       + f" | {'none' if st is None else st['rule'] + ': ' + str(st['verdict'])} | "
                       f"{g.get('verdict_text') or g['verdict']} | {at} |")
        out += ["", "Why a book mark is unknown or failed:", ""]
        for b in res["books"]:
            why = [f"{k.upper()}: {v['why']}" for k, v in b["gate_v3"]["marks"].items()
                   if v["met"] is not True and v["why"]]
            why += [f"provisional: {r}" for r in b["gate_v3"].get("provisional_reasons") or []]
            if why:
                out.append(f"- **{b['book']}** (index cap {b['index_cap']}, `{b['report']}`): " + "; ".join(why)
                           + ".")
    out += _sensitivity(res)
    out += _power(res)
    stale = [(r.get("rule") or r.get("book"), r) for r in [*res["rows"], *res.get("books", [])] if r.get("superseded")]
    if stale:
        out += ["", f"## {supersede.MARK}", "",
                f"{len(stale)} rows above (marked **{SUP}**) are scored from reports of point-in-time runs made "
                f"before the fix of #{supersede.FIX_PR} ({supersede.FIX_MERGED:%d %b %Y %H:%M} UTC), on the 501-key "
                f"view of #{supersede.ISSUE}. Their marks are not current. What replaces each:", ""]
        out += [f"- **{name}** (`{r['report']}`): {r['superseded']['replacement']}." for name, r in stale]
    if res["skipped"]:
        out += ["", "## Runs that could not be scored", "", "| Rule | Run | Report | Why |", "|---|---|---|---|"]
        out += [f"| {s['rule']} | {s['run']} | `{s['report']}` | {s['why']} |" for s in res["skipped"]]
    if res.get("hand_picked"):
        out += ["", "## Runs on hand-picked lists (#1015)", "",
                "**Hand-picked list: hindsight and survivorship bias.** Each is a trial of its own: it counts in the "
                "trial registry and is never scored as its rule's verdict.", ""]
        out += [f"- {h['rule']}: `{h['report']}`" for h in res["hand_picked"]]
    out += ["", f"gate_v3.yaml sha256 `{res['gate_sha']}`."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "research" / "results"))
    ap.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)  # tests: another repository root
    a = ap.parse_args(argv)
    if not (Path(a.data) / "reports").is_dir():
        sys.exit(f"no {Path(a.data) / 'reports'}: this script reads the reports of earlier runs (the research Mac)")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    series_dir = out / rescore_series.FOLDER
    res = rescore(Path(a.data), Path(a.root), series_dir=series_dir)
    keep = {e["file"] for e in [*(r.get("series") for r in [*res["rows"], *res["books"]]), res.get("series_rates")]
            if e}
    rescore_series.prune(series_dir, keep)  # an earlier re-score's files that no row names any more
    (out / "gate_v3_rescore.json").write_text(results.portable(json.dumps(res, indent=1, default=str), a.root,
                                                               a.data))
    text = results.portable(render(res), a.root, a.data)  # no path of this machine in the repository (#594, #452)
    (out / "gate_v3_rescore.md").write_text(text)
    print(text)
    print(f"wrote {out / 'gate_v3_rescore.md'} and .json: {len(res['rows'])} runs scored, "
          f"{len(res['skipped'])} could not be scored", file=sys.stderr)
    return res


if __name__ == "__main__":
    main()
