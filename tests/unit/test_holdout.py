"""The hold-out window (M11 ticket 2.6, issue #457): a research run that reads it fails; an opening is the only
way in and every read under one is logged."""

from __future__ import annotations

import ast
import importlib
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import holdout as ho

SCRIPTS = ROOT / "scripts"
NOW = datetime(2027, 2, 1, 12, 0, tzinfo=UTC)
# gate_c_tracking: two reads allowed (#878: a final_check allows exactly one, tested below)
OPENING = {"id": "2027-02-01.my_rule.final", "rule": "my_rule", "purpose": "gate_c_tracking",
           "scripts": ["momentum_core.py"], "max_runs": 2, "decided_by": "Product", "decided_on": "2027-02-01",
           "reason": "passed gate v3 on the research window; the final check its pre-registration declared"}


def cfg(*openings, start="2025-01-01", end="2024-12-31") -> ho.Holdout:
    return ho.from_bytes(yaml.safe_dump({"version": 1, "holdout_from": start, "research_window_end": end,
                                         "openings": list(openings)}).encode())


def check(end, tmp_path, *, h=None, script="momentum_core.py", rule="my_rule", opening=None):
    return ho.check(end, script=script, rule=rule, data=tmp_path, opening=opening, holdout=h or cfg(OPENING), now=NOW,
                    argv=["--end", str(end)])


# ---------------------------------------------------------------- the committed window


# Every opening on record, each added by its own pull request, never with other work. #874 (M26 12.5, Product
# 30 Nov 2026): the weekly Gate C tracking replay of the paper experiment's sessions; it judges tracking, not a rule
OPENINGS_ON_RECORD = {"2026-11-30.trend_momentum.gate_c_tracking": ("trend_momentum", "gate_c_tracking",
                                                                     ("tracking_report.py",), 13),
                      # #1910 (M38 B6, Product 22 Dec 2026, with the owner's yes to #1945): side runs played forward
                      # from their own start; simulated, not tested, never evidence for a rule
                      "side_runs.forward": ("side_runs", "side_run", ("side_runs.py",), 65)}


def test_the_committed_window_is_18_to_24_months_and_has_only_the_openings_on_record():
    h = ho.load(ROOT)
    assert h.start == date(2025, 1, 1) and h.research_end == date(2024, 12, 31)
    months = (date(2026, 11, 20) - h.start).days / 30.44  # the history ends on 20 Nov 2026
    assert 18.0 <= months <= 24.0
    assert {o.id: (o.rule, o.purpose, o.scripts, o.max_runs) for o in h.openings} == OPENINGS_ON_RECORD, \
        "an opening is added by its own pull request, never with other work"
    assert all(o.purpose != "final_check" for o in h.openings), "no rule has passed: no final look is due"
    assert all((ROOT / "scripts" / s).is_file() or (ROOT / "src" / "kaibot" / "evaluation" / s).is_file()
               for o in h.openings for s in o.scripts)
    raw = (ROOT / "config" / "holdout.yaml").read_bytes()
    assert h.sha == __import__("hashlib").sha256(raw).hexdigest()


# ---------------------------------------------------------------- a research run that reads the hold-out fails


def test_a_run_inside_the_research_window_is_not_logged(tmp_path: Path):
    assert check("2024-12-31", tmp_path) is None
    assert check(date(2017, 5, 1), tmp_path) is None
    assert not (tmp_path / ho.ACCESS_LOG).exists()


@pytest.mark.parametrize("end", ["2025-01-01", "2026-11-06", "2099-12-31", None])
def test_a_run_that_reaches_the_hold_out_fails(tmp_path: Path, end, monkeypatch):
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    with pytest.raises(ho.HoldoutError, match="inside the hold-out") as e:
        check(end, tmp_path)
    assert "--end 2024-12-31" in str(e.value) and "--open-holdout" in str(e.value)
    assert not (tmp_path / ho.ACCESS_LOG).exists(), "a refused run reads nothing and logs nothing"


def test_enforce_exits_non_zero_so_a_refused_run_is_a_failed_command(tmp_path: Path, monkeypatch):
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    with pytest.raises(SystemExit) as e:
        ho.enforce(script="scripts/momentum_core.py", end="2026-11-06", rule="trend_momentum", data=tmp_path, root=ROOT)
    assert str(e.value.code).startswith("hold-out: ") and e.value.code != 0
    assert ho.enforce(script="scripts/momentum_core.py", end="2024-12-31", rule="trend_momentum", data=tmp_path,
                      root=ROOT) is None


def test_an_unreadable_end_date_is_refused_not_passed(tmp_path: Path):
    with pytest.raises(ho.HoldoutError, match="not a date"):
        check("soon", tmp_path)


# ---------------------------------------------------------------- an opening, and its log


def test_an_opening_lets_the_run_read_and_logs_it(tmp_path: Path, capsys):
    row = check("2026-11-06", tmp_path, opening=OPENING["id"])
    assert row["opening"] == OPENING["id"] and row["rule"] == "my_rule" and row["script"] == "momentum_core.py"
    assert row["end"] == "2026-11-06" and row["holdout_from"] == "2025-01-01" and row["read"] == 1
    assert row["ts"] == NOW.isoformat(timespec="seconds") and row["argv"] == ["--end", "2026-11-06"]
    assert len(row["holdout_sha256"]) == 64
    assert ho.read_log(tmp_path) == [row]
    assert "HOLD-OUT OPENED" in capsys.readouterr().err
    stamp = ho.stamp(row, cfg(OPENING))
    assert stamp["read"] is True and stamp["opening"] == OPENING["id"] and stamp["purpose"] == "gate_c_tracking"
    assert ho.stamp(None, cfg(OPENING)) == {"holdout_from": "2025-01-01", "holdout_sha256": cfg(OPENING).sha,
                                            "read": False}


def test_the_opening_can_come_from_the_environment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv(ho.ENV_OPENING, OPENING["id"])
    assert check("2026-11-06", tmp_path)["opening"] == OPENING["id"]


def test_an_opening_counts_its_reads_and_stops_at_its_limit(tmp_path: Path):
    assert check("2026-11-06", tmp_path, opening=OPENING["id"])["read"] == 1
    assert check(None, tmp_path, opening=OPENING["id"])["read"] == 2
    with pytest.raises(ho.HoldoutError, match="allows 2 reads and 2 are logged"):
        check("2026-11-06", tmp_path, opening=OPENING["id"])
    assert len(ho.read_log(tmp_path)) == 2
    # a line that cannot be read still counts as a read: the log cannot be spoiled into more reads
    other = tmp_path / "other"
    other.mkdir()
    (other / ho.ACCESS_LOG).write_text("not json\nnot json either\n")
    with pytest.raises(ho.HoldoutError, match="2 are logged"):
        check("2026-11-06", other, opening=OPENING["id"])


@pytest.mark.parametrize("kw, why", [
    ({"opening": "2027-02-01.other"}, "is not in config"),
    ({"opening": OPENING["id"], "rule": "other_rule"}, "is for the rule 'my_rule'"),
    ({"opening": OPENING["id"], "rule": None}, "is for the rule 'my_rule'"),
    ({"opening": OPENING["id"], "script": "scripts/oneshots.py"}, "not this script"),
])
def test_an_opening_is_for_one_rule_and_its_scripts_only(tmp_path: Path, kw, why):
    with pytest.raises(ho.HoldoutError, match=why):
        check("2026-11-06", tmp_path, **kw)
    assert ho.read_log(tmp_path) == []


def test_a_read_that_cannot_be_logged_does_not_happen(tmp_path: Path):
    blocked = tmp_path / "file"
    blocked.write_text("")  # the data "directory" is a file: the log cannot be created
    with pytest.raises(ho.HoldoutError, match="could not be logged"):
        check("2026-11-06", blocked, opening=OPENING["id"])


# ---------------------------------------------------------------- the config fails loudly


@pytest.mark.parametrize("change, why", [
    (lambda o: o.pop("reason"), "lacks reason"),
    (lambda o: o.update(purpose="research"), "purpose must be one of"),
    (lambda o: o.update(max_runs=0), "max_runs"),
    (lambda o: o.update(max_runs=True), "max_runs"),
    (lambda o: o.update(purpose="final_check"), "a final_check allows exactly one read"),  # #878: max_runs 2
    (lambda o: o.update(scripts=[]), "needs its scripts"),
    (lambda o: o.update(decided_on="soon"), "not a date"),
])
def test_a_malformed_opening_is_an_error(change, why):
    o = dict(OPENING)
    change(o)
    with pytest.raises(ho.HoldoutError, match=why):
        cfg(o)


def test_config_errors():
    with pytest.raises(ho.HoldoutError, match="listed twice"):
        cfg(OPENING, OPENING)
    with pytest.raises(ho.HoldoutError, match="must be before"):
        cfg(start="2025-01-01", end="2025-01-01")
    with pytest.raises(ho.HoldoutError, match="`holdout_from` is missing"):
        ho.from_bytes(b"version: 1\nopenings: []\nresearch_window_end: 2024-12-31\n")


# ---------------------------------------------------------------- every research script is guarded

# Scripts that read price history or run a rule but are not research runs, each with its reason. A new script
# that imports the replay or the research runner must call holdout.enforce or be added here with a reason.
EXEMPT = {
    "run_config_replays.py": "the dashboard's what-if replays of the owner's settings: not a research run (each is "
                             "logged as a config trial); S6-9: its window is clamped to end before the hold-out "
                             "and each read is logged (kaibot.replay.config_replay.research_window)",
    "bench_scan.py": "a speed benchmark of the scan; prints timings only",
    "experiments_summary.py": "reads reports that guarded runs already wrote",
    "fetch_daily.py": "data collection; reads the store only to check its splits before the marker "
                      "(R1-QUANT-3); no rule result",
    "fetch_earnings_dates.py": "data collection and its coverage report; no rule result",
    "fetch_minute_pit.py": "data collection (#794): reads only the store's keys; refuses an --end in the hold-out "
                           "itself and its coverage report gives no rule result",
    "fetch_spinoffs.py": "data collection; no rule result",
    "fetch_sec_fundamentals.py": "data collection (SEC company facts into the fundamentals store); no rule result",
    "fetch_spread_calibration.py": "plans and summarises a quote sample; no rule result",
    "news_coverage.py": "counts stored headlines",
    "spinoff_exposure_check.py": "a data check on corporate actions",
}
# #878 (audit 3 D-16): also the point-in-time loader (engine.daily_report), the research data package and the
# point-in-time stores a script can read history through
RESEARCH_IMPORTS = ("kaibot.replay", "kaibot.engine.runner", "kaibot.engine.daily", "kaibot.engine.shadow",
                    "kaibot.ingest.daily_store", "kaibot.engine.daily_report", "kaibot.data",
                    "kaibot.ingest.minute_pit", "kaibot.ingest.earnings_pit", "kaibot.ingest.filings_pit",
                    "kaibot.ingest.sec_fundamentals")


def _imports(tree: ast.AST) -> set[str]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
            out.update(f"{node.module}.{n.name}" for n in node.names)
        elif isinstance(node, ast.Import):
            out.update(n.name for n in node.names)
    return out


def _calls_enforce(tree: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "enforce"
               and isinstance(n.func.value, ast.Name) and n.func.value.id == "holdout" for n in ast.walk(tree))


def _scan(folder: Path) -> tuple[list[str], list[str]]:
    """(unguarded, guarded): the scripts of `folder` that import a research module, without and with the guard."""
    unguarded, guarded = [], []
    for f in sorted(folder.glob("*.py")):
        tree = ast.parse(f.read_text())
        reads = any(i == m or i.startswith(m + ".") for i in _imports(tree) for m in RESEARCH_IMPORTS)
        if _calls_enforce(tree):
            guarded.append(f.name)
        elif reads and f.name not in EXEMPT:
            unguarded.append(f.name)
    return unguarded, guarded


@pytest.mark.parametrize("module", ["kaibot.engine.daily_report", "kaibot.data.fundamentals",
                                    "kaibot.ingest.minute_pit", "kaibot.ingest.earnings_pit"])
def test_a_dummy_script_that_imports_a_loader_without_the_guard_fails_the_scan(tmp_path, module):
    """#878's check (D-16): the scan sees a script that reads history only through the point-in-time loader."""
    (tmp_path / "dummy_study.py").write_text(f"from {module} import something\nprint(something)\n")
    (tmp_path / "guarded_study.py").write_text(f"from {module} import something\nfrom kaibot.evaluation import "
                                               "holdout\nholdout.enforce(script=__file__, end='2024-12-31', "
                                               "rule='r', opening=None, data='data')\n")
    assert _scan(tmp_path) == (["dummy_study.py"], ["guarded_study.py"])


def test_every_script_that_reads_history_is_guarded_or_exempt_with_a_reason():
    unguarded, guarded = _scan(SCRIPTS)
    assert unguarded == [], f"research scripts without holdout.enforce: {unguarded}"
    assert {"momentum_core.py", "oneshots.py", "spy_engine.py", "spy_trend.py", "spy_noise_band.py",
            "walk_forward.py", "walk_forward_multiday.py", "run_replay.py", "run_shadow_replay.py",
            "run_spy_momentum_replay.py", "filing_flags_study.py", "market_alarm_report.py"} <= set(guarded)
    assert not set(EXEMPT) & set(guarded), "a guarded script needs no exemption"
    assert all((SCRIPTS / name).is_file() for name in EXEMPT), "an exemption for a script that is gone"
    stale = [n for n in EXEMPT if not any(i == m or i.startswith(m + ".") for m in RESEARCH_IMPORTS
                                          for i in _imports(ast.parse((SCRIPTS / n).read_text())))]
    assert stale == [], f"exemptions no longer needed: {stale}"


def test_the_experiment_runner_ends_before_the_hold_out():
    sh = (SCRIPTS / "run_experiments.sh").read_text()
    h = ho.load(ROOT)
    assert f'END="${{KAIBOT_EXP_END:-{h.research_end}}}"' in sh


# ---------------------------------------------------------------- a real script, end to end


def test_a_research_script_asked_for_the_hold_out_fails_before_it_reads_anything(tmp_path: Path, monkeypatch):
    """The ticket's check: a research run that reads the hold-out fails. The data directory is empty, so a run
    that got past the guard would fail on missing bars with another message."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import spy_trend

    with pytest.raises(SystemExit) as e:
        spy_trend.main(["--data", str(tmp_path), "--end", "2026-11-06"])
    assert str(e.value.code).startswith("hold-out: spy_trend.py would read to 2026-11-06, inside the hold-out")
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(SystemExit) as e:  # inside the research window the guard is silent: the run gets to the data
        spy_trend.main(["--data", str(tmp_path), "--end", "2024-12-31"])
    assert "hold-out" not in str(e.value.code)
    with pytest.raises(SystemExit) as e:
        spy_trend.main(["--data", str(tmp_path), "--end", "2026-11-06", "--open-holdout", "no-such-opening"])
    assert "is not in config" in str(e.value.code)
    import filing_flags_study

    with pytest.raises(SystemExit) as e:  # no --end: it reads to the newest bar
        filing_flags_study.main(["--data", str(tmp_path)])
    assert "would read to the newest bar, inside the hold-out" in str(e.value.code)
    assert json.dumps(ho.read_log(tmp_path)) == "[]"


def test_the_engine_research_command_on_the_store_is_guarded_too(tmp_path: Path, monkeypatch):
    """`python -m kaibot.engine.research --universe today|pit` is the go/no-go run of a multi-day rule (decision
    15) and is not a file in scripts/, so the scan above does not see it. Without --end it reads to today."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    from kaibot.engine import research

    for extra in ([], ["--end", "2026-11-06"], ["--end", "2025-01-01"]):
        with pytest.raises(SystemExit) as e:
            research.main(["--strategy", "trend_momentum", "--universe", "pit", "--data", str(tmp_path), *extra])
        assert str(e.value.code).startswith("hold-out: research.py would read to "), e.value.code
    assert list(tmp_path.iterdir()) == []
    with pytest.raises((SystemExit, Exception)) as e:  # inside the research window the guard is silent: no store
        research.main(["--strategy", "trend_momentum", "--universe", "pit", "--data", str(tmp_path),
                       "--end", "2024-12-31"])
    assert "hold-out" not in str(getattr(e.value, "code", e.value))


def _never_run(*a, **k):
    raise AssertionError("bars were read")


def test_s6_2_the_intraday_research_path_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """S6-2 (#1566): `--strategy <intraday> --bars <dir>` read any folder and any dates. Now the last day of --days
    (or of the folder's meta.json) passes the hold-out guard before a bar is read, and nothing is logged."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    from kaibot.engine import research

    monkeypatch.setattr(research, "run", _never_run)
    bars = tmp_path / "spine_2026"
    bars.mkdir()
    (bars / "meta.json").write_text(json.dumps({"sessions": ["2024-12-30", "2026-03-02"]}))
    for extra in (["--days", "2024-12-30", "2026-03-02"], [], ["--days", "2025-01-02"]):
        with pytest.raises(SystemExit) as e:
            research.main(["--strategy", "orb_stocks_in_play", "--bars", str(bars), "--data", str(tmp_path / "d"),
                           *extra])
        assert str(e.value.code).startswith("hold-out: research.py would read to 20"), e.value.code
    (bars / "meta.json").unlink()  # a folder that names no session reads "to the newest bar"
    with pytest.raises(SystemExit) as e:
        research.main(["--strategy", "orb_stocks_in_play", "--bars", str(bars), "--data", str(tmp_path / "d")])
    assert "would read to the newest bar" in str(e.value.code)
    assert not (tmp_path / "d").exists()


def test_s6_2_the_intraday_path_inside_the_research_window_runs_and_logs_its_trial(tmp_path: Path, monkeypatch):
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    from kaibot.engine import research

    monkeypatch.setattr(research, "run", lambda *a, **k: {"ok": True})
    research.main(["--strategy", "orb_stocks_in_play", "--bars", str(tmp_path), "--data", str(tmp_path),
                   "--days", "2024-12-31", "2024-12-30"])
    rows = [json.loads(x) for x in (tmp_path / "trials.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["window"] == ["2024-12-30", "2024-12-31"]
    assert rows[0]["holdout"]["read"] is False
    assert ho.read_log(tmp_path) == []


def test_s6_2_the_committed_intraday_fixture_needs_no_guard(tmp_path: Path, monkeypatch):
    """The committed engine-spine fixture is synthetic (dated 2026) and logs no trial: it stays open."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    from kaibot.engine import research

    monkeypatch.setattr(research, "run", lambda *a, **k: {"ok": True})
    assert research.main(["--strategy", "orb_stocks_in_play", "--data", str(tmp_path)]) == 0
    assert list(tmp_path.iterdir()) == []


def test_s6_2_universe_fixture_reads_only_the_committed_fixture(tmp_path: Path, monkeypatch):
    """S6-2 (#1566): `--universe fixture --bars <dir>` loaded any folder with a fixture.json, with no guard and no
    trial row. Any folder but the committed one is refused before it is read."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    from kaibot.engine import daily_report as dr
    from kaibot.engine import research

    monkeypatch.setattr(dr, "load_fixture", _never_run)
    (tmp_path / "fixture.json").write_text("{}")
    with pytest.raises(SystemExit) as e:
        research.main(["--strategy", "trend_momentum", "--bars", str(tmp_path)])
    assert "--universe fixture reads only the committed fixture" in str(e.value.code)


def test_the_momentum_band_run_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """#460: scripts/trend_momentum_band.py never reads 2025 on."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import trend_momentum_band

    with pytest.raises(SystemExit) as e:
        trend_momentum_band.main(["--data", str(tmp_path), "--end", "2025-02-28"])
    assert str(e.value.code).startswith("hold-out: trend_momentum_band.py would read to 2025-02-28")


def test_the_ensemble_run_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """scripts/trend_momentum_ensemble.py never reads 2025 on."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import trend_momentum_ensemble

    with pytest.raises(SystemExit) as e:
        trend_momentum_ensemble.main(["--data", str(tmp_path), "--end", "2025-01-01"])
    assert str(e.value.code).startswith("hold-out: trend_momentum_ensemble.py would read to 2025-01-01")
    assert list(tmp_path.iterdir()) == []


def test_the_momentum_overlay_run_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """Engine audit A1 section 8: scripts/trend_momentum_overlay.py never reads 2025 on."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import trend_momentum_overlay

    for rule in trend_momentum_overlay.RULES:
        with pytest.raises(SystemExit) as e:
            trend_momentum_overlay.main(["--rule", rule, "--data", str(tmp_path), "--end", "2025-02-28"])
        assert str(e.value.code).startswith("hold-out: trend_momentum_overlay.py would read to 2025-02-28")


def test_the_screen_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """#462: scripts/screen_batch.py never reads 2025 on."""
    import yaml

    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import screen_batch

    f = tmp_path / "b.yaml"
    f.write_text(yaml.safe_dump({"id": "h", "date": "2026-11-22", "family": "cross_sectional_momentum",
                                 "candidates": [{"name": "screen_x", "signal": "momentum"}]}))
    with pytest.raises(SystemExit) as e:
        screen_batch.main(["--batch", str(f), "--data", str(tmp_path / "d"), "--end", "2025-06-30"])
    assert str(e.value.code).startswith("hold-out: screen_batch.py would read to 2025-06-30")


def test_the_gbm_overlay_run_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """#474: scripts/trend_momentum_gbm.py never reads 2025 on."""
    pytest.importorskip("sklearn")
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import trend_momentum_gbm

    with pytest.raises(SystemExit) as e:
        trend_momentum_gbm.main(["--data", str(tmp_path), "--end", "2025-03-31"])
    assert str(e.value.code).startswith("hold-out: trend_momentum_gbm.py would read to 2025-03-31")

def test_the_index_core_run_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """#458: scripts/index_core.py (the pre-registered engine run of the index core) never reads 2025 on."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import index_core

    with pytest.raises(SystemExit) as e:
        index_core.main(["--data", str(tmp_path), "--end", "2025-06-30"])
    assert str(e.value.code).startswith("hold-out: index_core.py would read to 2025-06-30, inside the hold-out")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name, more", [("low_beta_sleeve", []),
                                        ("earnings_surprise_drift", ["--variant", "no_buy_before_report"])])
def test_the_december_research_runs_refuse_the_hold_out(tmp_path: Path, monkeypatch, name, more):
    """Audit candidates 6 and 8: neither December 2026 script ever reads 2025 on."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    mod = importlib.import_module(name)
    with pytest.raises(SystemExit) as e:
        mod.main(["--data", str(tmp_path), "--end", "2025-06-30", *more])
    assert str(e.value.code).startswith(f"hold-out: {name}.py would read to 2025-06-30, inside the hold-out")
    assert list(tmp_path.iterdir()) == []


def test_the_combined_book_run_refuses_the_hold_out(tmp_path: Path, monkeypatch):
    """#459: scripts/index_core_book.py never reads 2025 on."""
    monkeypatch.delenv(ho.ENV_OPENING, raising=False)
    sys.path.insert(0, str(SCRIPTS))
    import index_core_book

    with pytest.raises(SystemExit) as e:
        index_core_book.main(["--data", str(tmp_path), "--end", "2025-03-31"])
    assert str(e.value.code).startswith("hold-out: index_core_book.py would read to 2025-03-31")
    assert list(tmp_path.iterdir()) == []
