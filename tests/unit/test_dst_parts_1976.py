"""#1976: the `dst` workflow's per-change search runs in parallel parts, and one job named `seeds` (the required check
of main and of the release gate) says whether all of it is green: no test of tests/dst in no part, a red, cancelled or
missing part never green, and what the seeds reached judged over all parts together."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/dst"))
import reach  # noqa: E402

JOBS = yaml.safe_load((ROOT / ".github/workflows/dst.yml").read_text())["jobs"]
SHARDS, SEEDS = JOBS["seed-shards"], JOBS["seeds"]
PARTS = SHARDS["strategy"]["matrix"]["part"]
SIM = [p for p in PARTS if p != "crash"]


def step(job: dict, has: str) -> dict:
    return next(s for s in job["steps"] if has in s.get("name", ""))


def test_the_required_check_waits_for_every_part_and_is_never_skipped():
    assert "name" not in SEEDS and SEEDS["needs"] == "seed-shards"
    assert SEEDS["if"] == f"always() && ({SHARDS['if']})"  # a skipped required check counts as passed
    assert SHARDS["strategy"]["fail-fast"] is False
    assert [f"{k}/{len(SIM)}" for k in range(1, len(SIM) + 1)] == SIM and PARTS[len(SIM):] == ["crash"]
    assert step(SEEDS, "all parts reached")["env"]["PARTS"] == str(len(SIM))
    runs = [s for s in SHARDS["steps"] if "pytest" in s.get("run", "")]
    assert [(s["if"], s["run"].split()[3]) for s in runs] == [
        ("matrix.part != 'crash'", "tests/dst"),
        ("matrix.part == 'crash'", "tests/crash/test_engine_crash_points.py"),
        ("matrix.part == 'crash'", "tests/crash/test_engine_crash_matrix.py")]
    assert runs[0]["env"]["KAIBOT_TEST_SHARD"] == "${{ matrix.part }}"


@pytest.mark.parametrize("result", ["success", "failure", "cancelled", "skipped", ""])
def test_only_all_green_parts_are_green(result):
    r = subprocess.run(["bash", "-e", "-c", step(SEEDS, "every part is green")["run"]], capture_output=True,
                       env={"RESULT": result, "PATH": os.environ["PATH"]})
    assert (r.returncode == 0) is (result == "success")


def test_every_simulation_test_is_in_exactly_one_part_with_the_workflows_budget():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_DST_", "KAIBOT_TEST_"))}
    env |= {k: v for k, v in step(SHARDS, "200 seeds")["env"].items() if k.endswith("_SEEDS")}
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), env.get("PYTHONPATH", "")])

    def collected(part: str | None) -> list[str]:
        out = subprocess.run([sys.executable, "-m", "pytest", "tests/dst", "--collect-only", "-q", "-p",
                              "no:cacheprovider"], cwd=ROOT, capture_output=True, text=True, check=True,
                             env=env | ({"KAIBOT_TEST_SHARD": part} if part else {})).stdout
        return [x for x in out.splitlines() if "::" in x]

    whole, parts = collected(None), [collected(p) for p in SIM]
    assert sorted(x for p in parts for x in p) == sorted(whole) and len(whole) > 900
    assert min(map(len, parts)) > len(whole) / len(SIM) * 0.8  # roughly even


@pytest.mark.parametrize(("case", "ok"), [("all", True), ("a part is missing", False), ("a path is missing", False),
                                          ("an empty part", False)])
def test_what_the_seeds_reached_is_judged_over_all_parts_together(tmp_path, case, ok):
    """No part reaches every path by itself; together they do."""
    need = [n for n in reach.REQUIRED if n not in reach.NOT_REQUIRED]
    if case == "a path is missing":
        need = need[1:]
    for k in range(len(SIM) - (case == "a part is missing")):
        d = tmp_path / "reach-parts" / f"dst-reach-{k + 1}"
        d.mkdir(parents=True)
        if case == "an empty part" and k == 0:
            continue
        rows = need if case in ("a part is missing", "an empty part") else need[k::len(SIM)]
        (d / f"seed-{k}.json").write_text(json.dumps({"seed": k, "reached": rows, "week": "summer"}))
    (tmp_path / "tests").symlink_to(ROOT / "tests")
    r = subprocess.run(["bash", "-e", "-c", step(SEEDS, "all parts reached")["run"]], cwd=tmp_path, capture_output=True,
                       text=True, env={"PARTS": str(len(SIM)), "PATH": os.environ["PATH"],
                                       "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")})
    assert (r.returncode == 0) is ok, (r.stdout, r.stderr)
    if ok:
        assert f"Reach of the {len(SIM)} seed runs" in (tmp_path / "summary.md").read_text()
