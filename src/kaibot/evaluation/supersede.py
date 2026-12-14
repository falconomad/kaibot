"""Which research results rest on the 501-key point-in-time view of #812, and what replaces each one (M26 ticket
12.1, #870; audit 3 S-1, D-12).

The defect: from the store day (12 Nov 2026) until the fix (#817, merged 27 Nov 2026 18:22 UTC) the point-in-time
loader saw 501 of the 726 keys: a current member's store key drifted with the run date, so the 225 current members
outside today's 288 plain keys were dropped. Every point-in-time run of a stock-picking rule made before the fix is
on that view. SPY-only runs (the index core, the SPY rules) hold no stock list and are not affected; runs on
today's universe (`universe_mode: today`) never used the point-in-time loader.

One table, read by three writers so they can never disagree:
- `scripts/export_results.py`: a "Superseded by #812" line on every affected run section, page, index row and
  copied as-reported page, with the link to its replacement;
- `scripts/gate_v3_rescore.py`: the same mark on each affected row and book of the gate table;
- `tests/unit/test_results_superseded.py`: the check that no committed results file shows an affected run
  without the mark.

A replacement is a re-run on the corrected point-in-time view (the store holds 726 keys; a run's view records
how many it held: 713 for the re-runs of 27 to 30 Nov, 716 for the engine run of 9 Dec; audit 4 R-14): either
posted (the runner's comment) or queued (its job id in
`ops/runner/queue.yaml`, still pending). A result that will not be re-run carries the reason instead; the rule for
which results are re-run is decision 21 (#873).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

ISSUE = 812
FIX_PR = 817
# #817 (commit 31c9d9b) merged: every run started before this used the 501-key view
FIX_MERGED = datetime(2026, 11, 27, 18, 22, tzinfo=UTC)
MARK = "Superseded by #812"
_C = "https://github.com/falconomad/kaibot/issues/812#issuecomment-"
# #870: the engine + SimBroker run of trend_momentum on the corrected view (716 keys in its report; owner step C5
# as a runner job), posted there
C5_POST = "https://github.com/falconomad/kaibot/issues/870#issuecomment-7555150637"
QUEUE_URL = "https://github.com/falconomad/kaibot/blob/main/ops/runner/queue.yaml"
# Sets that hold SPY only: no stock list, so the shrunken view cannot touch them (results._meta treats them so too)
SPY_ONLY_SETS = frozenset({"spy", "spy_engine", "spy_trend", "spy_cost_rerun"})
# Rules that hold SPY only, whatever their set: the index core and every rule named spy_* (the SPY rules' own names
# stay out of src/: the SPY research-only guard of the unit tests)
SPY_ONLY_RULES = frozenset({"index_core"})
SPY_ONLY_PREFIX = "spy_"
ONESHOT_RULES = ("ath_breakout", "pullback_uptrend", "post_earnings_week", "weekly_fall_rebound", "news_gap_week")
# the runner's comment on #812 for each one-shot re-run (all posted 30 Nov 2026, status ok)
ONESHOT_POSTS = {"pullback_uptrend": "7273681409", "ath_breakout": "7274165598", "post_earnings_week": "7274313097",
                 "weekly_fall_rebound": "7274534083", "news_gap_week": "7274589496"}


@dataclass(frozen=True)
class Replacement:
    job: str | None           # the re-run's job id in ops/runner/queue.yaml (None: not a runner job)
    url: str | None           # where the re-run's result is posted (None: still pending)
    note: str = ""            # for a result that is not re-run, or re-run by hand: why, and by whom
    keys: int | None = None   # R-14: the keys the re-run's own report records in its view (None: not read here)

    def view(self) -> str:
        """R-14 (audit 4): the view named by what the re-run recorded, never by the store's 726."""
        return "the corrected point-in-time view (#817" + (f"; {self.keys} keys in its view)" if self.keys else ")")

    def text(self) -> str:
        if self.url:
            return f"replaced by the re-run on {self.view()}, job `{self.job}`: [result]({self.url})"
        if self.job:
            return f"re-run queued on {self.view()}, job `{self.job}` ([queue]({QUEUE_URL})); pending"
        return self.note


# Report file name (prefix match, first match wins) -> its replacement. Longer prefixes first.
REPLACEMENTS: tuple[tuple[str, Replacement], ...] = (
    ("core_balanced_trend_momentum_pit_", Replacement("tm-core-pit-after812-2026-11-27", _C + "7226768851")),
    ("core_balanced_mom_12_1_band_nofilter_pit_",
     Replacement("mom-band-nofilter-core-pit-after812-2026-11-27", _C + "7227636912")),
    ("core_balanced_mom_12_1_band_pit_", Replacement("mom-band-core-pit-after812-2026-11-27", _C + "7227169141")),
    ("trend_momentum_gbm_", Replacement("tm-gbm-pit-after812-2026-11-27", _C + "7228000678")),
    # the 80% book's first re-run (index-core-book-80-after812-2026-11-27) was cut off on 28 Nov and never posted
    # (#872); a new id re-queued it, posted 30 Nov
    ("index_core_trend_momentum_aggressive_pit_cap80_", Replacement("index-core-book-80-after812-rerun-2026-11-30",
                                                                    _C + "7275608770")),
    ("index_core_trend_momentum_aggressive_pit_cap97_",
     Replacement("index-core-book-97-after812-2026-11-27", _C + "7263343063")),
    ("index_core_trend_momentum_aggressive_pit_",
     Replacement("index-core-book-after812-2026-11-27", _C + "7228469422")),
    ("near_close_1550_", Replacement("near-close-1550-after812-2026-11-27", _C + "7263452341")),
    # #870 (owner step C5, run on the runner since #1136): posted on #870, 9 Dec 2026, status ok
    ("engine_", Replacement("engine-trend-momentum-pit-726-c5-2026-12-09", C5_POST, keys=716)),
    *((f"oneshots_{r}_", Replacement(f"oneshots-{r.replace('_', '-')}-after812-2026-11-30", _C + ONESHOT_POSTS[r]))
      for r in ONESHOT_RULES),
)

# Pages the run scripts wrote themselves (docs/research/results/as_reported/) that rest on the 501-key view whatever
# their report list says: the two event studies, run on 21 and 25 Nov.
STUDY_PAGES: dict[str, Replacement] = {
    "filing_flags_study.md": Replacement(None, None, "not re-run: the study reads to the newest bar (no `--end`) "
                                         "and its pre-registration judges the years 2017 to 2026, so it cannot be "
                                         "re-run unchanged inside the research window; invalid, do not cite (#870)"),
    "market_alarm_backfill.md": Replacement("market-alarm-726-c5-2026-12-12", None,
                                            "re-run queued: its second measure (M2) reads the newest engine + "
                                            "SimBroker point-in-time run of trend_momentum in the runner's reports, "
                                            "the engine run of 9 Dec 2026 on the corrected view (716 keys; "
                                            "owner step C5); job "
                                            "market-alarm-726-c5-2026-12-12 (`market_alarm_report.py --start "
                                            "2016-01-01 --end 2024-12-31`), pending (#870)"),
}
# The pit summary pages: affected while they list a report of a pit run made before the fix
PIT_SUMMARY_PAGES = ("experiments_core_pit_summary.md", "experiments_oneshots_summary.md")
_STAMP = re.compile(r"_(20\d{6}T\d{6})")


def _ts(x) -> datetime | None:
    if isinstance(x, datetime):
        return x if x.tzinfo else x.replace(tzinfo=UTC)
    if not isinstance(x, str) or not x:
        return None
    try:
        d = datetime.fromisoformat(x.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def report_time(report: str) -> datetime | None:
    """The run time a report's file name carries (`..._20261113T084508.json`), UTC."""
    m = _STAMP.search(report or "")
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=UTC) if m else None


def affected(*, report: str, run_at=None, universe_mode: str | None = None, set_: str | None = None,
             rule: str | None = None) -> bool:
    """True when a run rests on the 501-key view: point-in-time, a stock list (not SPY only), started before the
    fix. The run time is the report's `run_at`, else the time in its file name; a run with neither is affected
    when it is point-in-time (no evidence that it ran after the fix)."""
    if universe_mode not in ("point_in_time", "pit"):
        return False
    if (set_ or "") in SPY_ONLY_SETS or (rule or "") in SPY_ONLY_RULES or (rule or "").startswith(SPY_ONLY_PREFIX):
        return False
    name = report or ""
    if name.startswith("index_core_aggressive_") or name.startswith("spy"):
        return False  # the index core's own reports (SPY only) and the SPY scripts'
    t = _ts(run_at) or report_time(name)
    return t is None or t < FIX_MERGED


def replacement(report: str) -> Replacement:
    for prefix, r in REPLACEMENTS:
        if (report or "").startswith(prefix):
            return r
    return Replacement(None, None, "no re-run listed: report it on #870")


def mark(*, report: str, run_at=None, universe_mode: str | None = None, set_: str | None = None,
         rule: str | None = None, keys: int | None = None) -> dict | None:
    """None, or the stamp of an affected run: {"mark", "report", "replacement", "job", "url", "keys", "text"}."""
    if not affected(report=report, run_at=run_at, universe_mode=universe_mode, set_=set_, rule=rule):
        return None
    r = replacement(report)
    seen = f"{keys} stocks in its view" if isinstance(keys, int) else "about 500 of the 726 keys"
    text = (f"**{MARK}** (the 501-key point-in-time view; run before the fix of #{FIX_PR}, "
            f"{FIX_MERGED:%d %b %Y %H:%M} UTC; {seen}): {r.text()}.")
    return {"mark": MARK, "report": report, "replacement": r.text(), "job": r.job, "url": r.url,
            "keys": keys, "text": text}


def mark_row(row) -> dict | None:
    """`mark` for a `results.Row`."""
    m = row.meta or {}
    return mark(report=row.report, run_at=m.get("run_at"), universe_mode=m.get("universe_mode"), set_=row.set,
                rule=row.rule, keys=m.get("universe_keys"))


def page_mark(name: str, text: str) -> dict | None:
    """The stamp of a copied as-reported page, or None."""
    if name in STUDY_PAGES:
        r = STUDY_PAGES[name]
        return {"mark": MARK, "report": name, "replacement": r.text(), "job": None, "url": None, "keys": None,
                "text": f"**{MARK}** (the 501-key point-in-time view, before the fix of #{FIX_PR}): {r.text()}."}
    if name in PIT_SUMMARY_PAGES:
        old = sorted({m.group(0)[1:] for m in _STAMP.finditer(text)
                      if (t := report_time(m.group(0))) is not None and t < FIX_MERGED})
        if old:
            return {"mark": MARK, "report": name, "replacement": "the re-runs listed on #812", "job": None,
                    "url": None, "keys": None,
                    "text": f"**{MARK}** (the 501-key point-in-time view, before the fix of #{FIX_PR}): this page "
                            f"lists runs made before the fix ({', '.join(old[:6])}"
                            f"{', ...' if len(old) > 6 else ''}); each run's replacement is on its rule's page and "
                            f"on #{ISSUE}."}
    return None


def banner(stamp: dict) -> str:
    return f"> {stamp['text']}"
