"""M12 ticket 3.5 (#467): the weekly mutation run's configuration holds together (no mutmut needed here).

- every target names a module the ticket lists and tests that exist;
- the [tool.mutmut] section the runner writes is valid TOML and mutates only the target;
- every documented equivalent mutant has a reason and names a target's module;
- the report renders, and an equivalent survivor is not reported;
- #866: the decision, sizing, target and flatten modules are targets; a target's parts cover each function once,
  are balanced and stable; the summary folds the parts, reads an unreadable results file as no result, and
  `--strict` fails a run in which any target did not finish (after writing the report); the tests' temporary
  directory is pruned and a nearly full disk stops mutmut like the budget does.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("mutation_run", ROOT / "scripts" / "mutation_run.py")
mr = importlib.util.module_from_spec(_spec)
sys.modules["mutation_run"] = mr
_spec.loader.exec_module(mr)


def test_the_targets_are_the_tickets_modules_and_their_tests_exist():
    t = mr.load_targets()
    assert set(t) == {"ledger", "orders", "journal", "risk_caps", "reconcile", "lease", "watchdog",
                      "decision", "sizing", "targets", "flatten",  # these four: #866
                      "execution", "fence", "order_path", "failsafe",  # audit 6, T-4 (#1685)
                      "live_send",  # T6-4's second half: live_daily.py's send, gates and window, by function
                      "live_view"}  # and the store's availability check, in daily_view.py since the split
    assert t["decision"]["source"] == "src/kaibot/engine/daily.py"
    assert t["sizing"]["source"] == "src/kaibot/risk/portfolio.py"
    assert t["targets"]["source"] == "src/kaibot/engine/targets.py"
    assert t["flatten"]["source"] == "src/kaibot/engine/flatten.py"
    for name in ("execution", "fence", "order_path", "failsafe"):
        assert t[name]["source"] == f"src/kaibot/engine/{name}.py"
    for name, spec in t.items():
        assert (ROOT / spec["source"]).is_file(), name
        assert spec["tests"], name
        for p in spec["tests"]:  # a file, a folder or one test (`file::test`)
            path, _, test = p.partition("::")
            assert (ROOT / path).exists(), f"{name}: {p}"
            assert not test or f"def {test}(" in (ROOT / path).read_text(), f"{name}: {p}"


def test_the_written_config_mutates_only_the_target():
    for name, spec in mr.load_targets().items():
        cfg = tomllib.loads(mr.config(spec))["tool"]["mutmut"]
        assert cfg["only_mutate"] == [spec["source"]], name
        assert cfg["pytest_add_cli_args_test_selection"] == spec["tests"]
        assert cfg["source_paths"] == ["src/kaibot"] and cfg["mutate_only_covered_lines"] is True
    assert "[tool.mutmut]" not in (ROOT / "pyproject.toml").read_text(), "the runner writes it per target"


def test_every_equivalent_has_a_reason_and_names_a_target():
    sources = {Path(s["source"]).stem for s in mr.load_targets().values()}
    eq = mr.load_equivalent()
    assert eq
    for e in eq:
        assert len(e["reason"].strip()) > 20, e
        assert e["mutant"].split(".")[2] in sources, e


def test_the_report_lists_survivors_and_marks_a_spent_budget():
    rep = {"target": "lease", "source": "src/kaibot/engine/lease.py", "complete": False, "minutes": 40.0,
           "mutants": 10, "counts": {"killed": 6, "survived": 2, "not checked": 2}, "tried": 8, "score": 0.75,
           "equivalent": 1, "survivors": [{"mutant": "kaibot.engine.lease.x_holder_id__mutmut_10",
                                           "diff": "-a\n+b"}]}
    text = mr.summary([rep], expected={"lease": 1})
    assert "| lease |" in text and "budget spent" in text and "75%" in text
    assert "Not finished" in text and "lease: 2 mutants not tried" in text
    assert "x_holder_id__mutmut_10" in text and "```diff" in text


def test_an_unreadable_results_file_falls_back_to_the_last_whole_copy(tmp_path):
    """#561: the stop at the end of the budget landed while mutmut rewrote its results file (it was empty)."""
    meta = tmp_path / "mutants" / "src" / "kaibot" / "engine" / "lease.py.meta"
    meta.parent.mkdir(parents=True)
    meta.with_name(meta.name + ".good").write_text('{"exit_code_by_key": {"m_1": 1, "m_2": 0, "m_3": null}}')
    meta.write_text("")
    got = mr.results(tmp_path, "src/kaibot/engine/lease.py")
    assert got == {"m_1": "killed", "m_2": "survived", "m_3": "not checked"}


def test_the_budget_stop_keeps_the_results_a_torn_write_would_lose(tmp_path, monkeypatch):
    """A stand-in for mutmut: writes its results, then on the interrupt empties the file (the torn write) and exits."""
    fake = tmp_path / "fake_mutmut.py"
    fake.write_text(
        "import json, signal, sys, time\n"
        "from pathlib import Path\n"
        "meta = Path('mutants/x.py.meta'); meta.parent.mkdir(parents=True, exist_ok=True)\n"
        "meta.write_text(json.dumps({'exit_code_by_key': {'a': 1, 'b': 0}}))\n"
        "def torn(*_):\n"
        "    meta.write_text(''); sys.exit(1)\n"
        "signal.signal(signal.SIGINT, torn)\n"
        "time.sleep(60)\n")
    monkeypatch.setattr(mr, "mutmut_bin", lambda: [sys.executable, str(fake)])
    monkeypatch.setattr(mr, "SNAPSHOT_S", 0.2)
    work = tmp_path / "work"
    work.mkdir()
    with open(tmp_path / "log", "w") as log:
        complete, took = mr.run_mutmut(work, 1.5 / 60, 1, log, work / "mutants" / "x.py.meta")
    assert not complete and took < 20
    assert (work / "mutants" / "x.py.meta").read_text() == ""  # the stop tore the file, as on the runner
    assert mr.results(work, "x.py") == {"a": "killed", "b": "survived"}


# ---- #866: the parts of a target, the summary of a run that must finish, the disk

def _rep(target, shard=(1, 1), complete=True, counts=None, survivors=(), stopped=None):
    counts = counts or {"killed": 9, "survived": 1}
    tried = sum(v for k, v in counts.items() if k != "not checked")
    return {"target": target, "source": f"src/kaibot/engine/{target}.py", "shard": list(shard), "complete": complete,
            "stopped": stopped, "minutes": 12.0, "mutants": sum(counts.values()), "counts": counts, "tried": tried,
            "score": round(counts.get("killed", 0) / tried, 3), "equivalent": 0,
            "survivors": [{"mutant": m, "diff": "-a\n+b"} for m in survivors]}


def test_the_plan_has_one_job_per_part_and_every_part_once():
    jobs = mr.plan()
    targets = mr.load_targets()
    assert len(jobs) == sum(mr.shards_of(t) for t in targets.values())
    assert len({j["id"] for j in jobs}) == len(jobs)
    for name, t in targets.items():
        n = mr.shards_of(t)
        assert sorted(j["shard"] for j in jobs if j["target"] == name) == [f"{i}/{n}" for i in range(1, n + 1)]
    json.dumps(jobs)  # the workflow reads it with fromJSON
    trial = mr.plan("lease, flatten")
    assert {j["target"] for j in trial} == {"lease", "flatten"}
    with pytest.raises(SystemExit):
        mr.plan("nope")


def test_the_parts_cover_each_function_once_and_are_balanced():
    weights = {f"x_f{i}": (i * 37) % 50 + 1 for i in range(40)} | {"xǁFlattenǁ_flatten_md": 316}
    for n in (1, 2, 3, 4):
        parts = mr.split(weights, n)
        assert len(parts) == n
        flat = [f for p in parts for f in p]
        assert sorted(flat) == sorted(weights) and len(flat) == len(set(flat))
        loads = [sum(weights[f] for f in p) for p in parts]
        assert max(loads) - min(loads) <= max(weights.values())  # greedy, largest first: never more apart
        assert mr.split(dict(reversed(list(weights.items()))), n) == parts  # stable: the order read does not matter
    loads = [sum(weights[f] for f in p) for p in mr.split(weights, 3)]
    assert max(loads) - min(loads) <= 2  # these weights split almost evenly


def test_mutant_names_map_to_their_function_and_module():
    assert mr.module_of("src/kaibot/engine/flatten.py") == "kaibot.engine.flatten"
    assert mr.module_of("src/kaibot/risk/portfolio.py") == "kaibot.risk.portfolio"
    assert mr.function_of("kaibot.engine.flatten.xǁFlattenǁ_md_stops__mutmut_3") == "xǁFlattenǁ_md_stops"
    assert mr.function_of("kaibot.engine.targets.x_reconcile_targets__mutmut_120") == "x_reconcile_targets"
    assert mr.parse_shard(None) == (1, 1) and mr.parse_shard("2/3") == (2, 3)
    with pytest.raises(ValueError):
        mr.parse_shard("4/3")


def test_the_summary_folds_the_parts_and_strict_wants_every_target_finished():
    expected = {"journal": 2, "lease": 1}
    reps = [_rep("journal", (1, 2), survivors=["a"]), _rep("journal", (2, 2), survivors=["b"]), _rep("lease")]
    assert mr.unfinished(reps, expected) == []
    folded = {r["target"]: r for r in mr.fold(reps)}
    assert folded["journal"]["mutants"] == 20 and folded["journal"]["counts"]["killed"] == 18
    assert [s["mutant"] for s in folded["journal"]["survivors"]] == ["a", "b"]
    text = mr.summary(reps, expected=expected)
    assert "| journal |" in text and "2 of 2 parts" in text and "Not finished" not in text
    # a part missing, a part out of time, a target with no result at all, an unreadable file
    assert mr.unfinished(reps[:1] + reps[2:], expected) == ["journal: 1 of 2 parts reported"]
    one = mr.summary(reps[:1], expected={})  # one part's own report (the job's summary): not "budget spent"
    assert "1 of 2 parts" in one and "budget spent" not in one
    late = [reps[0], _rep("journal", (2, 2), complete=False, counts={"killed": 3, "not checked": 7},
                          stopped="disk"), reps[2]]
    assert mr.unfinished(late, expected) == ["journal: 7 mutants not tried (disk)"]
    assert "disk nearly full" in mr.summary(late, expected=expected)
    assert mr.unfinished(reps[:2], expected) == ["lease: no result"]
    assert "| lease | `src/kaibot/engine/lease.py` | - |" in mr.summary(reps[:2], expected=expected)
    assert mr.unfinished(reps, expected, broken=["all/x/lease.json"])[0].startswith("unreadable results file")


def test_an_empty_results_file_is_no_result_and_strict_fails_after_writing(tmp_path, monkeypatch, capsys):
    """29 Nov 2026: the journal's job died with a full disk while writing its JSON; `summary` then raised on the
    empty file and no score was posted for any target."""
    monkeypatch.setattr(mr, "load_targets", lambda: {"journal": {"source": "src/kaibot/engine/journal.py"},
                                                     "lease": {"source": "src/kaibot/engine/lease.py"}})
    (tmp_path / "mutation-journal").mkdir()
    (tmp_path / "mutation-journal" / "journal.json").write_text("")
    (tmp_path / "mutation-lease").mkdir()
    (tmp_path / "mutation-lease" / "lease.json").write_text(json.dumps(_rep("lease")))
    out = tmp_path / "summary.md"
    assert mr.main(["summary", str(tmp_path), "--out", str(out)]) == 0
    text = out.read_text()
    assert "| lease |" in text and "| journal |" in text and "no result" in text and "unreadable" in text
    out.unlink()
    assert mr.main(["summary", str(tmp_path), "--out", str(out), "--strict"]) == 1
    assert out.exists()  # the report is written before the run is failed
    (tmp_path / "mutation-journal" / "journal.json").write_text(json.dumps(_rep("journal")))
    assert mr.main(["summary", str(tmp_path), "--strict"]) == 0
    # a trial run of one target (the workflow's `only`): the others are not expected
    (tmp_path / "mutation-journal" / "journal.json").unlink()
    assert mr.main(["summary", str(tmp_path), "--strict", "--only", "lease"]) == 0
    assert mr.main(["summary", str(tmp_path), "--strict", "--only", "journal"]) == 1


def test_the_tests_temporary_directory_is_pruned(tmp_path):
    tmp = tmp_path / ".tmp"
    tmp.mkdir()
    old, new, f = tmp / "kb-crash-old", tmp / "kb-crash-new", tmp / "stray.sqlite"
    for d in (old, new):
        d.mkdir()
        (d / "journal.sqlite").write_bytes(b"x" * 100)
    f.write_bytes(b"y")
    t = time.time() - 3600
    for p in (old, f):
        os.utime(p, (t, t))
    assert mr.prune(tmp, age_s=600) == 2
    assert not old.exists() and not f.exists() and new.exists()


def test_a_nearly_full_disk_stops_mutmut_like_the_budget(tmp_path, monkeypatch):
    fake = tmp_path / "fake_mutmut.py"
    fake.write_text(
        "import json, os, signal, sys, time\n"
        "from pathlib import Path\n"
        "meta = Path('mutants/x.py.meta'); meta.parent.mkdir(parents=True, exist_ok=True)\n"
        "meta.write_text(json.dumps({'exit_code_by_key': {'a': 1, 'b': None}}))\n"
        "Path(os.environ['TMPDIR'], 'seen').write_text(' '.join(sys.argv[1:]))\n"
        "signal.signal(signal.SIGINT, lambda *_: sys.exit(1))\n"
        "time.sleep(60)\n")
    monkeypatch.setattr(mr, "mutmut_bin", lambda: [sys.executable, str(fake)])
    monkeypatch.setattr(mr, "SNAPSHOT_S", 0.2)
    monkeypatch.setattr(mr, "free_gb", lambda _p: 0.5)
    work = tmp_path / "work"
    work.mkdir()
    stopped: dict = {}
    with open(tmp_path / "log", "w") as log:
        complete, took = mr.run_mutmut(work, 10, 1, log, work / "mutants" / "x.py.meta",
                                       ["kaibot.engine.x.x_f__mutmut_*"], stopped)
    assert not complete and took < 20 and stopped == {"why": "disk"}
    assert (work / ".tmp" / "seen").read_text().endswith("kaibot.engine.x.x_f__mutmut_*")  # the part's names
    assert mr.results(work, "x.py") == {"a": "killed", "b": "not checked"}


def test_the_workflow_runs_the_plan_and_fails_an_unfinished_run():
    import yaml

    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "mutation.yml").read_text())
    jobs = wf["jobs"]
    assert "mutation_run.py plan" in jobs["plan"]["steps"][-1]["run"]
    assert jobs["module"]["strategy"]["matrix"]["part"] == "${{ fromJSON(needs.plan.outputs.parts) }}"
    run = next(s["run"] for s in jobs["module"]["steps"] if s.get("name") == "mutmut within the budget")
    assert '--shard "$SHARD"' in run
    steps = jobs["summarize"]["steps"]
    strict = [i for i, s in enumerate(steps) if "--strict" in str(s.get("run", ""))]
    uploads = [i for i, s in enumerate(steps) if "upload-artifact" in str(s.get("uses", ""))]
    assert strict and uploads and max(uploads) < strict[0], "the summary is uploaded before the run is failed"
    assert "needs.summarize.result != 'skipped'" in jobs["report"]["if"]


def test_the_scheduled_run_posts_its_scores():
    """#866: run 47654169044 (6 Dec 2026) finished every target and posted nothing. `inputs` is empty on a schedule,
    and in GitHub's expressions `null != false` is false (null and false both coerce to 0), so a condition on
    `inputs.post != false` skips the report of every scheduled run. The report is gated on the event instead."""
    import yaml

    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "mutation.yml").read_text())
    cond = " ".join(wf["jobs"]["report"]["if"].split())
    assert "inputs.post != false" not in cond and "inputs.post == false" not in cond
    assert "(github.event_name != 'workflow_dispatch' || inputs.post)" in cond


def test_a_file_the_tests_write_cannot_grow_without_end(tmp_path, monkeypatch):
    """#866's trial: a journal mutant's crash-world WAL grew 7 GB in two minutes. mutmut's process (and every test it
    forks) runs under RLIMIT_FSIZE: the write past it fails with EFBIG (Python ignores SIGXFSZ)."""
    fake = tmp_path / "fake_mutmut.py"
    fake.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "meta = Path('mutants/x.py.meta'); meta.parent.mkdir(parents=True, exist_ok=True)\n"
        "try:\n"
        "    Path('big').write_bytes(b'x' * (3 * 2 ** 20))\n"
        "    code = 0\n"
        "except OSError:\n"
        "    code = 1\n"
        "meta.write_text(json.dumps({'exit_code_by_key': {'a': code}}))\n")
    monkeypatch.setattr(mr, "mutmut_bin", lambda: [sys.executable, str(fake)])
    monkeypatch.setattr(mr, "MAX_FILE_BYTES", 2 ** 20)
    work = tmp_path / "work"
    work.mkdir()
    with open(tmp_path / "log", "w") as log:
        complete, _ = mr.run_mutmut(work, 1, 1, log, work / "mutants" / "x.py.meta")
    assert complete
    assert mr.results(work, "x.py") == {"a": "killed"}  # the write failed: the "test" failed
    assert (work / "big").stat().st_size <= 2 ** 20
    assert mr.status_of(-25) == "suspicious"  # an exit code mutmut does not name is not an exception here


def test_a_large_function_is_split_by_the_last_digit_and_every_mutant_is_in_one_part():
    """#866's trial: reconcile's `compare` (187 mutants) alone spent a 40-minute part. A function larger than half a
    part's share goes into ten pieces by the last digit of its mutants' numbers; each mutant matches one pattern."""
    from fnmatch import fnmatchcase

    weights = {"x_compare": 187, "x_small": 10, "xǁReconcilerǁcheck": 66}
    u = mr.units(weights, 4)
    assert "x_compare" not in u and len([k for k in u if k.startswith("x_compare|")]) == 10
    assert "x_small" in u and abs(sum(u.values()) - sum(weights.values())) < 1e-9
    parts = mr.split(u, 4)
    pats = [[mr.unit_pattern("kaibot.engine.reconcile", x) for x in p] for p in parts]
    for f, w in weights.items():
        for k in range(1, w + 1):
            key = f"kaibot.engine.reconcile.{f}__mutmut_{k}"
            assert sum(any(fnmatchcase(key, q) for q in ps) for ps in pats) == 1, key
    assert all("*" in q for ps in pats for q in ps)
    assert mr.units(weights, 1) == weights


def test_equivalent_entries_are_read_from_the_file_and_the_folder(tmp_path, monkeypatch):
    main = tmp_path / "equivalent.toml"
    main.write_text('[[equivalent]]\nmutant = "a"\nreason = "one"\n')
    folder = tmp_path / "equivalent"
    folder.mkdir()
    (folder / "b.toml").write_text('[[equivalent]]\nmutant = "c"\nreason = "three"\n')
    (folder / "a.toml").write_text('[[equivalent]]\nmutant = "b"\nreason = "two"\n')
    (folder / "notes.txt").write_text("not read")
    monkeypatch.setattr(mr, "EQUIVALENT", main)
    monkeypatch.setattr(mr, "EQUIVALENT_DIR", folder)
    assert [e["mutant"] for e in mr.load_equivalent()] == ["a", "b", "c"]  # the file, then the folder by name
    (folder / "c.toml").write_text('[[equivalent]]\nmutant = "d"\nreason = " "\n')
    with pytest.raises(ValueError, match="c.toml: every"):
        mr.load_equivalent()
    main.unlink()
    (folder / "c.toml").unlink()
    monkeypatch.setattr(mr, "EQUIVALENT_DIR", tmp_path / "none")
    assert mr.load_equivalent() == []


def test_no_mutant_is_documented_twice():
    names = [e["mutant"] for e in mr.load_equivalent()]
    assert len(names) == len(set(names)), sorted({n for n in names if names.count(n) > 1})


# ---- #1155: an equivalent entry names its mutant by number and by what it changes

DIFF_A = ("# m: survived\n--- a.py\n+++ a.py\n@@ -3,4 +3,4 @@\n     x = 1\n-    return room / total\n"
          "+    return room * total\n")
DIFF_B = "# m: survived\n--- a.py\n+++ a.py\n@@ -9,4 +9,4 @@\n     x = 1\n-    if total > 0:\n+    if total >= 0:\n"


def test_the_diff_hash_reads_only_the_changed_lines():
    h = mr.diff_hash(DIFF_A)
    assert h and len(h) == 12 and int(h, 16) >= 0
    moved = DIFF_A.replace("@@ -3,4 +3,4 @@", "@@ -30,4 +30,4 @@").replace("# m:", "# other_name:")
    assert mr.diff_hash(moved) == h  # line numbers, header and name do not count
    assert mr.diff_hash(DIFF_B) != h
    assert mr.diff_hash("(no diff: timeout)") is None and mr.diff_hash("") is None


def test_an_entry_counts_only_when_its_diff_hash_is_the_survivors():
    res = {"k.m.x_f__mutmut_1": "survived", "k.m.x_f__mutmut_2": "survived", "k.m.x_f__mutmut_3": "survived",
           "k.m.x_f__mutmut_4": "killed", "k.m.x_g__mutmut_1": "survived"}
    diffs = {"k.m.x_f__mutmut_1": DIFF_A, "k.m.x_f__mutmut_2": DIFF_B, "k.m.x_f__mutmut_3": DIFF_A,
             "k.m.x_g__mutmut_1": DIFF_B}
    eq = [{"mutant": "k.m.x_f__mutmut_1", "reason": "r", "diff": mr.diff_hash(DIFF_A)},  # matches
          {"mutant": "k.m.x_f__mutmut_2", "reason": "r", "diff": mr.diff_hash(DIFF_A)},  # renumbered: stale
          {"mutant": "k.m.x_f__mutmut_3", "reason": "r"},  # no hash yet: counted, warn-only
          {"mutant": "k.m.x_f__mutmut_4", "reason": "r", "diff": "0" * 12}]  # killed now: nothing to say
    survivors, got = mr.classify(res, eq, diffs.__getitem__)
    assert [s["mutant"] for s in survivors] == ["k.m.x_f__mutmut_2", "k.m.x_g__mutmut_1"]
    assert survivors[0]["diff"] == DIFF_B
    assert got["equivalent"] == 2 and got["unhashed"] == 1
    assert got["stale"] == [{"entry": "k.m.x_f__mutmut_2", "mutant": "k.m.x_f__mutmut_2",
                             "want": mr.diff_hash(DIFF_A), "got": mr.diff_hash(DIFF_B)}]


def test_the_weekly_report_lists_stale_entries_and_unhashed_ones():
    a = _rep("orders", shard=(1, 2), survivors=["kaibot.engine.orders.x_f__mutmut_2"])
    a["stale"] = [{"entry": "kaibot.engine.orders.x_f__mutmut_2", "mutant": "kaibot.engine.orders.x_f__mutmut_2",
                   "want": "aaaaaaaaaaaa", "got": "bbbbbbbbbbbb"}]
    a["unhashed"] = 3
    b = _rep("orders", shard=(2, 2))
    b["unhashed"] = 4
    folded = mr.fold([a, b])[0]
    assert len(folded["stale"]) == 1 and folded["unhashed"] == 7
    text = mr.summary([a, b], expected={"orders": 2})
    assert "**Stale equivalent entries** (1; #1155)" in text
    assert "orders: `kaibot.engine.orders.x_f__mutmut_2` (entry aaaaaaaaaaaa, now bbbbbbbbbbbb)" in text
    assert "Warning: 7 survivors were counted equivalent by name only" in text
    assert "Stale" not in mr.summary([_rep("lease")], expected={"lease": 1})  # old reports read as none


def test_apply_hashes_writes_each_hash_beside_its_mutant(tmp_path):
    f = tmp_path / "x.toml"
    f.write_text('# c\n\n[[equivalent]]\nmutant = "k.m.a__mutmut_1"\nreason = "ra ra ra ra ra ra ra ra ra"\n\n'
                 '[[equivalent]]\nmutant = "k.m.b__mutmut_2"\ndiff = "000000000000"\nreason = "rb"\n\n'
                 '[[equivalent]]\nmutant = "k.m.c__mutmut_3"\nreason = "rc"\n')
    d = tmp_path / "res"
    d.mkdir()
    (d / "m-hashes.json").write_text(json.dumps({"k.m.a__mutmut_1": {"hash": "abcdefabcdef", "diff": ""},
                                                 "k.m.b__mutmut_2": {"hash": "123456123456", "diff": ""},
                                                 "k.m.c__mutmut_3": None}))
    got = mr.apply_hashes([str(d)], [f])
    assert got == {"written": 2, "missing": 1}
    es = tomllib.loads(f.read_text())["equivalent"]
    assert [e.get("diff") for e in es] == ["abcdefabcdef", "123456123456", None]
    assert [e["reason"] for e in es][1:] == ["rb", "rc"] and f.read_text().startswith("# c\n")


def test_every_diff_hash_in_the_entries_is_twelve_hex_digits():
    for e in mr.load_equivalent():
        if "diff" in e:
            assert isinstance(e["diff"], str) and len(e["diff"]) == 12 and int(e["diff"], 16) >= 0, e


def test_every_equivalent_entry_names_one_mutant_and_carries_its_diff_hash():
    """Audit 4, T-5 (#1213): an entry counts as equivalent only when the survivor's own diff has its hash (#1155). An
    entry without `diff` matched by name alone, and a name can come to mean another mutant when the code above it
    changes, so a new entry must come with its hash (`mutation_run.py hashes TARGET` then `apply-hashes`). A pattern
    (`*`, `?`, `[`) can carry no single hash: one entry per mutant."""
    bad = [e["mutant"] for e in mr.load_equivalent()
           if any(c in e["mutant"] for c in "*?[") or not str(e.get("diff") or "").strip()]
    assert not bad, f"{len(bad)} equivalent entries without a diff hash (or a pattern): {bad[:10]}"


# Audit 6 T6-4 (#1685): a target of a large file names the functions it mutates.
def test_t6_4_functions_choose_the_mutants_and_a_pattern_that_matches_nothing_fails():
    weights = {"xǁLiveDailyǁsend": 40, "xǁLiveDailyǁ_gate_check": 90, "xǁ_Gateǁ__init__": 5, "xǁ_Gateǁcheck": 30,
               "xǁLiveDailyǁ_carry": 300, "x_helper": 7}
    assert mr.chosen(weights, None) == weights
    got = mr.chosen(weights, ["xǁLiveDailyǁsend", "xǁ_Gateǁ*", "xǁLiveDailyǁ_gate_check"])
    assert set(got) == {"xǁLiveDailyǁsend", "xǁ_Gateǁ__init__", "xǁ_Gateǁcheck", "xǁLiveDailyǁ_gate_check"}
    with pytest.raises(SystemExit, match="renamed"):
        mr.chosen(weights, ["xǁLiveDailyǁsend", "xǁLiveDailyǁgone"])


def test_t6_4_a_target_with_functions_gives_mutmut_only_their_names(monkeypatch):
    weights = {"xǁLiveDailyǁsend": 40, "xǁLiveDailyǁ_carry": 300, "xǁ_Gateǁcheck": 30}
    monkeypatch.setattr(mr, "function_weights", lambda _src: weights)
    t = {"source": "src/kaibot/engine/live_daily.py", "functions": ["xǁLiveDailyǁsend", "xǁ_Gateǁ*"]}
    units, names = mr.part_names(t, 1, 1)
    assert units == {"xǁLiveDailyǁsend", "xǁ_Gateǁcheck"}
    assert sorted(names) == ["kaibot.engine.live_daily.xǁLiveDailyǁsend__mutmut_*",
                             "kaibot.engine.live_daily.xǁ_Gateǁcheck__mutmut_*"]
    parts = [mr.part_names({**t, "shards": 2}, i, 2)[0] for i in (1, 2)]  # units: a function, or a tenth of one
    assert {u.partition("|")[0] for u in parts[0] | parts[1]} == {"xǁLiveDailyǁsend", "xǁ_Gateǁcheck"}
    assert not parts[0] & parts[1]
    assert mr.part_names({"source": t["source"]}, 1, 1) == (set(), [])  # no functions, one part: the whole file


@pytest.mark.parametrize(("target", "module", "functions"), [
    ("live_send", "live_daily", ("xǁLiveDailyǁsend", "xǁLiveDailyǁ_gate_check", "xǁ_Gateǁ*", "xǁLiveDailyǁin_window")),
    ("live_view", "daily_view", ("xǁStoreLoaderǁavailable", "xǁStoreLoaderǁ_missing"))])
def test_t6_4_the_live_send_target_names_the_audits_functions(target, module, functions):
    t = mr.load_targets()[target]
    assert t["source"] == f"src/kaibot/engine/{module}.py"
    for f in functions:
        assert f in t["functions"], f
    src = (ROOT / t["source"]).read_text()
    for f in t["functions"]:  # each still names a def in the file (mutmut's own check is in `chosen`)
        cls, _, name = f.removeprefix("x").partition("ǁ")[2].partition("ǁ") if "ǁ" in f else ("", "", f[2:])
        if name != "*":
            assert f"def {name}(" in src, f
        if cls:
            assert f"class {cls}" in src, f
