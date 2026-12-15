"""M26 ticket 12.1 (#870; audit 3 S-1, D-12): no committed results file shows a run on the 501-key point-in-time
view of #812 without the "Superseded by #812" stamp and its replacement, and decisions 18 and 19 say which of their
figures are 501-key ones.

The check reads only the committed files under docs/research/results/ and docs/decisions/ (no data, no report)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import supersede as sp

RESULTS = ROOT / "docs" / "research" / "results"
REPORT_LINE = re.compile(r"^Report `(?P<report>[^`]+)`, run (?P<run_at>\S+) at code .*?Universe: (?P<uni>[a-z_]+)\.")
TITLE = re.compile(r"^## (?P<run>.+?)(?: \(version (?P<version>[a-z0-9_]+)\))?$")


def _sections(md: str):
    """(rule or version, report, run_at, universe, the lines that follow up to the next section)."""
    lines = md.split("\n")
    page_rule = lines[0].split(":")[0].lstrip("# ").strip()
    version = page_rule
    for i, line in enumerate(lines):
        if t := TITLE.match(line):
            version = t.group("version") or page_rule
        if m := REPORT_LINE.match(line):
            j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
            yield version, m.group("report"), m.group("run_at"), m.group("uni"), lines[i + 1:j]


def _pages():
    return sorted(p for p in RESULTS.glob("*.md") if p.name not in ("README.md", "HOW_TO.md", "gate_v3_rescore.md",
                                                                     "index_cost_calibration.md"))


def test_the_rule_names_the_fix_and_spares_spy_only_runs():
    before, after = "2026-11-27T18:21:59+00:00", "2026-11-27T18:22:00+00:00"
    pit = dict(universe_mode="point_in_time")
    assert sp.affected(report="core_balanced_trend_momentum_pit_20261113T084508.json", run_at=before, **pit)
    assert not sp.affected(report="core_balanced_trend_momentum_pit_20261127T190910.json", run_at=after, **pit)
    assert not sp.affected(report="oneshots_orb_stocks_in_play_20261113T085035.json", universe_mode="today")
    assert not sp.affected(report="spy_engine_balanced_20261121T172654.json", set_="spy_engine", **pit)
    assert not sp.affected(report="index_core_aggressive_pit_cap80_20261125T180328.json", rule="index_core", **pit)
    # no run_at: the file name's time decides; neither: affected (no evidence it ran after the fix)
    assert sp.affected(report="index_core_trend_momentum_aggressive_pit_cap80_20261126T154126.json", **pit)
    assert not sp.affected(report="index_core_trend_momentum_aggressive_pit_cap97_20261129T220133.json", **pit)
    assert sp.affected(report="some_pit_report.json", **pit)
    assert datetime(2026, 11, 27, 18, 22, tzinfo=UTC) == sp.FIX_MERGED


def test_every_listed_replacement_is_a_queued_or_posted_job_or_says_why():
    ids = {j["id"] for j in yaml.safe_load((ROOT / "ops" / "runner" / "queue.yaml").read_text())["jobs"]}
    for prefix, r in sp.REPLACEMENTS:
        assert r.job in ids or (r.job is None and r.note), prefix
        assert r.url is None or r.url.startswith(sp._C) or r.url == sp.C5_POST
    for name, r in sp.STUDY_PAGES.items():
        assert r.note and "#870" in r.note, name


@pytest.mark.parametrize("page", _pages(), ids=lambda p: p.name)
def test_no_page_shows_a_501_key_run_without_the_stamp(page):
    md = page.read_text()
    stale = 0
    for rule, report, run_at, uni, body in _sections(md):
        if not sp.affected(report=report, run_at=run_at, universe_mode=uni, rule=rule):
            continue
        stale += 1
        stamp = next((ln for ln in body if ln.startswith(f"> **{sp.MARK}**")), None)
        assert stamp, f"{page.name}: {report} ({rule}) rests on the 501-key view and has no stamp"
        assert sp.replacement(report).text() in stamp, f"{page.name}: {report}: the stamp must name its replacement"
    if stale:
        assert f"- **{sp.MARK}:** {stale} of the" in md, f"{page.name}: the page's own line is missing"
        js = json.loads(page.with_suffix(".json").read_text())
        assert sum(bool(r.get("superseded")) for r in js["runs"]) == stale, f"{page.with_suffix('.json').name}"


def test_the_index_marks_every_superseded_headline():
    rows = [ln for ln in (RESULTS / "README.md").read_text().split("\n") if ln.startswith("| [")]
    for ln in rows:
        rule = ln.split("]")[0][3:]
        page = RESULTS / f"{rule}.json"
        runs = json.loads(page.read_text()).get("runs") if page.exists() else None
        if runs and runs[0].get("superseded"):
            assert "superseded by #812" in ln, rule


def test_copied_pages_of_501_key_runs_carry_the_stamp():
    for f in sorted((RESULTS / "as_reported").glob("*.md")):
        text = f.read_text()
        body = text.split("\n", 2)[2] if text.startswith(f"> **{sp.MARK}**") else text
        if sp.page_mark(f.name, body):
            assert text.startswith(f"> **{sp.MARK}**"), f.name


def _pending_rescores() -> set[str]:
    """Previous gate hashes whose re-score is queued: a decision record that pins the current gate's hash and names
    `previous config/gate_v3.yaml sha256` and a `re-score job` that is a gate_v3_rescore job of the runner's queue."""
    current = g3.GateV3.load(ROOT).sha
    queue = yaml.safe_load((ROOT / "ops" / "runner" / "queue.yaml").read_text())
    jobs = {j["id"] for j in queue.get("jobs") or [] if j.get("script") == "scripts/gate_v3_rescore.py"}
    out = set()
    for f in sorted((ROOT / "docs" / "decisions").glob("*.md")):
        text = f.read_text()
        prev = re.findall(r"^previous config/gate_v3\.yaml sha256: `([0-9a-f]{64})`$", text, re.M)
        job = re.findall(r"^re-score job: `([^`]+)`$", text, re.M)
        if prev and job and f"config/gate_v3.yaml sha256: `{current}`" in text and job[0] in jobs:
            out.add(prev[0])
    return out


def test_a_gate_change_names_its_previous_hash_and_a_queued_rescore():
    """Decision 24 (#731 A1, the owner's B2 of 8 Dec 2026) changed config/gate_v3.yaml; then #1248 (decision 23's
    implementation record, the dated cash convention). The table's old hash is accepted only through the newest."""
    assert "be5a43495e7c61f6c9361de804f017bfe57d78282149454d7e43863c3e44b013" in _pending_rescores()


def test_the_gate_table_on_main_is_current_or_stamped():
    """Done when (#870): the re-score on main carries the current gate hash. Until the complete after-#812 re-score
    is merged, the older table carries the stamp; a table without it must be on today's gate and mark each row it
    scored from a 501-key report."""
    md = (RESULTS / "gate_v3_rescore.md").read_text()
    js = json.loads((RESULTS / "gate_v3_rescore.json").read_text())
    if (js.get("superseded") or {}).get("mark") == sp.MARK:
        assert md.split("\n")[2].startswith(f"> **{sp.MARK}**")
        return
    if js["gate_sha"] != g3.GateV3.load(ROOT).sha:
        # One gate change may be in flight: a decision record names the gate it replaced and the runner job that
        # re-scores the table under the new one (decision 24, #731 A1). Only that previous hash, and only while that
        # job is queued, is accepted; the runner's results PR brings the table onto the current gate.
        assert js["gate_sha"] in _pending_rescores(), "main's gate table must be scored on the current gate"
    for r in [*js.get("rows", []), *js.get("books", [])]:
        src = (r.get("gate_v3") or {}).get("source") or {}
        uni = r.get("universe") or src.get("universe_mode") or ("point_in_time" if "point_in_time" in
                                                                str(r.get("run", "")) else None)
        if sp.affected(report=r["report"], run_at=r.get("run_at") or src.get("run_at"), universe_mode=uni,
                       rule=r.get("rule") or r.get("book")):
            assert r.get("superseded"), r["report"]


@pytest.mark.parametrize("name", ["18_gate_v3_1.md", "19_near_close_fill.md"])
def test_decisions_18_and_19_mark_their_501_key_figures(name):
    text = (ROOT / "docs" / "decisions" / name).read_text()
    assert f"**{sp.MARK}**" in text and "#817" in text
    assert "issuecomment-" in text, "the note links the replacement"


def test_every_runner_rerun_of_812_that_posted_links_its_result():
    """#870: the runner posted every queued re-run of #812 by 30 Nov, and the engine run (owner step C5, a runner job
    since #1136) on 9 Dec: nothing is pending and every replacement is a runner job."""
    pending = [(prefix, r.job) for prefix, r in sp.REPLACEMENTS if r.job and not r.url]
    assert pending == []
    assert [prefix for prefix, r in sp.REPLACEMENTS if not r.job] == []


def test_the_alarm_study_rerun_is_queued_after_the_engine_run():
    """#870: the alarm study's M2 reads the newest engine run in the runner's reports, so its re-run is queued after
    the C5 run posted; then the results pages are exported again with it."""
    jobs = {j["id"]: j for j in yaml.safe_load((ROOT / "ops" / "runner" / "queue.yaml").read_text())["jobs"]}
    r = sp.STUDY_PAGES["market_alarm_backfill.md"]
    alarm = jobs[r.job]
    assert alarm["script"] == "scripts/market_alarm_report.py" and alarm["posts_to_issue"] == 870
    assert alarm["args"] == ["--start", "2016-01-01", "--end", "2024-12-31"]
    export = [j for j in jobs.values() if j["script"] == "scripts/export_results.py" and r.job in j.get("needs", [])]
    assert len(export) == 1 and export[0]["posts_to_issue"] == 870
