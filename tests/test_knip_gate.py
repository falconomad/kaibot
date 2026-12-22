"""#1604 (audit 7 N7-5): the web job's knip gate fails on new dead code only (.github/scripts/knip_gate.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("knip_gate", ROOT / ".github/scripts/knip_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

REPORT = {"issues": [
    {"file": "src/lib/a.ts", "files": True, "exports": [], "types": []},
    {"file": "src/lib/b.ts", "exports": [{"name": "x", "line": 3}], "types": [{"name": "T", "line": 9}],
     "duplicates": [[{"name": "B"}, {"name": "A"}]]},
    {"file": "package.json", "dependencies": [{"name": "left-pad"}]},
]}


def test_findings_are_one_line_each_and_ignore_line_numbers():
    assert gate.findings(REPORT) == {"files src/lib/a.ts ", "exports src/lib/b.ts x", "types src/lib/b.ts T",
                                     "duplicates src/lib/b.ts A|B", "dependencies package.json left-pad"}
    moved = json.loads(json.dumps(REPORT))
    moved["issues"][1]["exports"][0]["line"] = 99
    assert gate.findings(moved) == gate.findings(REPORT)


def _run(tmp_path, report, baseline):
    r, b = tmp_path / "k.json", tmp_path / "base.json"
    r.write_text(json.dumps(report))
    b.write_text(json.dumps(sorted(baseline)))
    return gate.main(["knip_gate", str(r), str(b)])


def test_new_dead_code_fails_and_removed_dead_code_does_not(tmp_path, capsys):
    known = gate.findings(REPORT)
    assert _run(tmp_path, REPORT, known) == 0
    assert _run(tmp_path, REPORT, known - {"exports src/lib/b.ts x"}) == 1
    assert "new dead code in apps/web: exports src/lib/b.ts x" in capsys.readouterr().out
    assert _run(tmp_path, {"issues": []}, known) == 0  # frontend deleting dead code never turns it red
    assert "no longer dead" in capsys.readouterr().out


def test_the_committed_baseline_is_sorted_unique_lines():
    base = json.loads((ROOT / ".github/knip/web-baseline.json").read_text())
    assert base == sorted(set(base)) and all(isinstance(x, str) and x.count(" ") >= 2 for x in base)


def test_the_web_job_runs_the_gate_with_a_pinned_knip_before_the_build():
    steps = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]["web"]["steps"]
    runs = [s.get("run", "") for s in steps]
    i = next(n for n, r in enumerate(runs) if "knip" in r)
    assert "knip@6.56.2" in runs[i] and "--production" in runs[i] and "knip_gate.py" in runs[i]
    assert "--write" not in runs[i]
    assert i < next(n for n, r in enumerate(runs) if r.startswith("npm run build"))
