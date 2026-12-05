"""M26 ticket 12.4 (#873; audit 3 S-9, S-14, O-8 second half): one rule for re-runs (decision 21).

- A re-run of the same configuration for a recorded defect replaces its row in the count: two rows count once.
- The old row stays in the file (the count changes, the file never does), and `push` copies rows as logged.
- One registry: the engine's and the runner's checkouts read one file; `trial_registry.py compare` says whether two
  copies hold the same trials and `union` makes them so, append-only."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import trials

sys.path.insert(0, str(ROOT / "scripts"))
import trial_registry  # noqa: E402

PRE = "a" * 64


def row(tag, label="trend_momentum_base_1x_cap100_hold", *, ts, strategy="trend_momentum", n=1, mode="point_in_time",
        **kw):
    return {"ts": ts, "trial_id": f"{tag}_{label}", "strategy": strategy, "n_trials": n, "universe_mode": mode,
            "prereg_sha256": PRE, **kw}


OLD = row("core_balanced_trend_momentum_pit_20261113T084508", ts="2026-11-13T08:45:08+00:00")
NEW = row("core_balanced_trend_momentum_pit_20261127T190910", ts="2026-11-27T19:09:10+00:00")


def test_two_rows_of_one_configuration_count_one():
    assert trials.count_configurations([OLD]) == 1
    assert trials.count_configurations([OLD, NEW]) == 1, "the re-run replaces its row in the count"
    counted = {r["trial_id"]: r for r in trials.apply_reruns(trials.merge([OLD, NEW]))}
    old = counted[OLD["trial_id"]]
    assert old["n_trials"] == 0 and old["n_trials_logged"] == 1 and old["superseded_by"] == NEW["trial_id"]
    assert counted[NEW["trial_id"]]["n_trials"] == 1 and "superseded_by" not in counted[NEW["trial_id"]]


def test_a_rerun_that_searched_a_grid_replaces_the_grid():
    """#708's walk-forward: the tuned row stands for grid x folds; its re-run stands for the same grid once."""
    tag0 = "balanced_wf_A_exp-control_20261112T112013"  # walk_forward.py: <level>_<tag>_<which>
    tag1 = "balanced_wf_A_exp-control_20261126T160000"
    a = row(tag0, "tuned", ts="2026-11-12T11:20:13+00:00", strategy="dip_reversal", n=4145, mode="today")
    b = row(tag1, "tuned", ts="2026-11-26T16:00:00+00:00", strategy="dip_reversal", n=4145, mode="today")
    assert trials.count_configurations([a, b]) == 4145


def test_708_covers_the_spy_rules_cost_rerun_by_its_report_family_only():
    st = "spy_" + "noise_band"  # (tests/unit/test_spy_noise_band.py keeps the name out of src/)
    a = row("spy_cost_rerun_balanced_20261121T100000", "v2idx", ts="2026-11-21T10:00:00+00:00", strategy=st,
            mode="point_in_time")
    b = row("spy_cost_rerun_balanced_20261126T170000", "v2idx", ts="2026-11-26T17:00:00+00:00", strategy=st,
            mode="point_in_time")
    assert trials.count_configurations([a, b]) == 1
    c = row("spy_balanced_x_20261113T084929", "base", ts="2026-11-13T08:49:29+00:00", strategy=st)
    d = row("spy_balanced_x_20261128T084929", "base", ts="2026-11-28T08:49:29+00:00", strategy=st)
    assert trials.count_configurations([c, d]) == 2, "SPY only: neither #708's family nor #812's scope"


def test_a_later_run_of_the_same_name_outside_the_defects_families_or_window_still_counts():
    """The case CI found: an ablation's version 2 (trial id `ablation_<time>`, strategy dip_reversal) after #708's
    fix is a new trial, not a re-run; and a re-run after a defect's window has closed counts again."""
    a = row("ablation_20261124T100000", "", ts="2026-11-24T10:00:00+00:00", strategy="dip_reversal", n=12,
            mode="today")
    b = row("ablation_20261130T100000", "", ts="2026-11-30T10:00:00+00:00", strategy="dip_reversal", n=12,
            mode="today")
    assert trials.count_configurations([a, b]) == 24
    late = row("core_balanced_trend_momentum_pit_20270115T000000", ts="2027-01-15T00:00:00+00:00")
    assert trials.count_configurations([OLD, late]) == 2


def test_the_old_row_stays_as_logged_and_push_copies_rows_as_logged():
    merged = trials.merge([OLD, NEW])
    assert all("superseded_by" not in r and r["n_trials"] == 1 for r in merged)


def test_an_explicit_supersedes_names_the_replaced_row():
    a = row("x_20261201T100000", "k", ts="2026-12-01T10:00:00+00:00", mode="today")
    b = {**row("y_20261202T100000", "k2", ts="2026-12-02T10:00:00+00:00", mode="today"), "supersedes": [a["trial_id"]]}
    assert trials.count_configurations([a, b]) == 1


@pytest.mark.parametrize("other, why", [
    (row("index_core_trend_momentum_aggressive_pit_cap97_20261129T220133", "book_1x", ts="2026-11-29T22:01:33+00:00",
         strategy="index_core_trend_momentum"), "another cap is another configuration"),
    (row("core_balanced_trend_momentum_today_20261127T190910", ts="2026-11-27T19:09:10+00:00", mode="today"),
     "another universe"),
    (row("core_balanced_trend_momentum_pit_20261120T000000", ts="2026-11-20T00:00:00+00:00"),
     "a second run before the fix is not a re-run on corrected data"),
])
def test_what_is_not_a_rerun_still_counts(other, why):
    base = row("index_core_trend_momentum_aggressive_pit_cap80_20261126T154126", "book_1x",
               ts="2026-11-26T15:41:26+00:00", strategy="index_core_trend_momentum") \
        if other["strategy"] == "index_core_trend_momentum" else OLD
    assert trials.count_configurations([base, other]) == 2, why


def test_a_defect_covers_only_its_scope():
    """#812 is the point-in-time view of a stock list: the index core (SPY only) re-run after the fix counts."""
    a = row("index_core_aggressive_pit_20261124T205432", "core_1x", ts="2026-11-24T20:54:32+00:00",
            strategy="index_core")
    b = row("index_core_aggressive_pit_20261128T100000", "core_1x", ts="2026-11-28T10:00:00+00:00",
            strategy="index_core")
    assert trials.count_configurations([a, b]) == 2
    assert {d.id for d in trials.RERUN_DEFECTS} == {"708", "812", "876"}
    d812 = next(d for d in trials.RERUN_DEFECTS if d.id == "812")
    assert d812.fixed_at.isoformat() == "2026-11-27T18:22:00+00:00"


def test_the_registry_reports_runs_and_configurations_apart_and_drops_replaced_sharpes(tmp_path):
    f = tmp_path / "trials.jsonl"
    f.write_text("".join(json.dumps({**r, "metrics": {trials.ACTIVE_SHARPE: s, "daily_sharpe_ann": s}}) + "\n"
                         for r, s in ((OLD, 0.1), (NEW, 0.3))))
    reg = trials.load(None, f)
    s = reg.summary()
    assert s["runs"] == 2 and s["configurations"] == 1 and s["superseded_rows"] == 1
    assert s["configurations_replaced_by_reruns"] == 1 and reg.by_strategy() == {"trend_momentum": 1}
    assert len(reg.active_daily_sharpes()["trend_momentum"]) == 1, "a replaced run is not a trial of its own"
    assert f.read_text().count("\n") == 2, "the file is never rewritten"


def test_compare_and_union_make_the_two_copies_one(tmp_path, capsys):
    engine, runner = tmp_path / "engine.jsonl", tmp_path / "runner.jsonl"
    hand = row("engine_balanced_trend_momentum_pit_20261201T100000", ts="2026-12-01T10:00:00+00:00")
    engine.write_text(json.dumps(OLD) + "\n" + json.dumps(hand) + "\n")
    runner.write_text(json.dumps(OLD) + "\n" + json.dumps(NEW) + "\n" + json.dumps({"no": "id"}) + "\n")
    with pytest.raises(SystemExit) as e:
        trial_registry.main(["compare", str(engine), str(runner)])
    assert e.value.code == 1
    out = trial_registry.main(["union", "--into", str(engine), str(runner)])
    assert out["to_add"] == 2 and out["added"] == 0 and engine.read_text().count("\n") == 2  # dry run
    out = trial_registry.main(["union", "--into", str(engine), str(runner), "--yes"])
    assert out["added"] == 2
    out = trial_registry.main(["union", "--into", str(engine), str(runner), "--yes"])
    assert out["to_add"] == 0, "idempotent"
    # one way round they are now the same set (the runner lacks the hand run until it reads the engine's file)
    a, b = trial_registry._side(engine), trial_registry._side(runner)
    assert b["ids"] <= a["ids"] and a["configurations"] == trials.count_configurations(
        [*trials.read_jsonl(runner)[0], hand])
    capsys.readouterr()


def test_a_linked_registry_takes_the_lock_beside_the_real_file(tmp_path):
    real = tmp_path / "engine" / "trials.jsonl"
    real.parent.mkdir()
    real.write_text("")
    link = tmp_path / "runner" / "trials.jsonl"
    link.parent.mkdir()
    link.symlink_to(real)
    trials.append(link, NEW)
    assert (real.parent / "trials.jsonl.lock").exists() and not (link.parent / "trials.jsonl.lock").exists()
    assert trials.count_file(real) == 1 and trials.count_file(link) == 1, "both sides read the same rows"


def test_install_runner_links_the_registry_and_never_copies_it():
    text = (ROOT / "scripts" / "install_runner.sh").read_text()
    own = next(ln for ln in text.splitlines() if ln.startswith("OWN="))
    assert "trials.jsonl" not in own
    assert "trial_registry.py compare" in text and "union --into" in text
    r = subprocess.run(["bash", "-n", str(ROOT / "scripts" / "install_runner.sh")], capture_output=True)
    assert r.returncode == 0


def test_decision_21_is_on_record():
    text = (ROOT / "docs" / "decisions" / "21_reruns.md").read_text()
    for phrase in ("All or none", "replaces", "superseded_by", "RERUN_DEFECTS", "#812", "#708", "#266",
                   "invalid, not re-run", "one registry"):
        assert phrase in text, phrase


def test_876_the_owners_spy_engine_rerun_replaces_the_21_nov_run():
    """#876 (S-7): the engine-path SPY run of 21 Nov had no intraday exposure; its re-run after #931 replaces it in
    the count and in S4's trial Sharpes. Another script's SPY rows and a run after the window are untouched."""
    lab = "spy_noise_band_0.5"
    old = row("spy_engine_balanced_20261121T172654", lab, ts="2026-11-21T17:26:54+00:00", strategy="spy_noise_band",
              n=0, mode="point_in_time")
    new = row("spy_engine_balanced_20261210T090000", lab, ts="2026-12-10T09:00:00+00:00", strategy="spy_noise_band",
              n=0, mode="point_in_time")
    out = {r["trial_id"]: r for r in trials.apply_reruns([old, new])}
    assert out[old["trial_id"]]["superseded_by"] == new["trial_id"]
    assert out[new["trial_id"]].get("superseded_by") is None
    late = row("spy_engine_balanced_20270205T090000", lab, ts="2027-02-05T09:00:00+00:00", strategy="spy_noise_band",
               n=0)
    assert all(r.get("superseded_by") is None for r in trials.apply_reruns([old, late])), "after the window"
    harness = row("spy_balanced_spy_noise_band_20261113T084923", lab, ts="2026-11-13T08:49:23+00:00",
                  strategy="spy_noise_band")
    again = row("spy_balanced_spy_noise_band_20261210T090000", lab, ts="2026-12-10T09:00:00+00:00",
                strategy="spy_noise_band")
    assert trials.count_configurations([harness, again]) == 2, "the harness is not this defect's family"
    d = next(d for d in trials.RERUN_DEFECTS if d.id == "876")
    assert d.fixed_at.isoformat() == "2026-11-30T09:20:04+00:00" and d.families == ("spy_engine_", "spy_cost_rerun_")


def test_876_the_cost_reruns_intraday_rerun_replaces_the_26_nov_row():
    """#876: spy_cost_rerun's daily rows now carry exposure_intraday; the runner's re-run after #931 replaces the
    26 Nov run (itself #708's re-run of the earlier one), so the cost re-run stays one configuration."""
    lab = "spy_noise_band_v2idx"
    first = row("spy_cost_rerun_balanced_20261121T100000", lab, ts="2026-11-21T10:00:00+00:00",
                strategy="spy_noise_band", mode="point_in_time")
    nov26 = row("spy_cost_rerun_balanced_20261126T153719", lab, ts="2026-11-26T15:37:19+00:00",
                strategy="spy_noise_band", mode="point_in_time")
    dec = row("spy_cost_rerun_balanced_20261207T100000", lab, ts="2026-12-07T10:00:00+00:00",
              strategy="spy_noise_band", mode="point_in_time")
    assert trials.count_configurations([first, nov26, dec]) == 1
    out = {r["trial_id"]: r for r in trials.apply_reruns([first, nov26, dec])}
    assert out[nov26["trial_id"]]["superseded_by"] == dec["trial_id"]
