"""T6-13 (#1688, audit 6): small things in the test harness.

- The skip budget: every skipped test must be NAMED in docs/ops/skipped_tests.md ("Skipped on purpose"); the count
  `KAIBOT_MAX_SKIPPED` is per part, and CI runs two parts (tests/conftest.py `pytest_sessionfinish`).
- Hypothesis: every search is derandomised (tests/conftest.py's `kaibot` profile) unless KAIBOT_HYPOTHESIS_RANDOM=1.
- The soak's hunt (`tests/dst/soak.py:_hunt_run`) fails a seed that tried a blocked host, as `_run` does (#1440).
"""

from __future__ import annotations

import ast
import contextlib
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_conftest():
    """tests/conftest.py itself, by its path: a bare `import conftest` takes whichever conftest module pytest put in
    sys.modules first (tests/candidates/conftest.py on some xdist workers), so its functions were missing there."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("kaibot_tests_conftest", ROOT / "tests" / "conftest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


conftest = _load_conftest()


def test_t6_13_the_documented_skips_are_read_from_the_table_and_each_names_a_real_test():
    named = conftest.documented_skips()
    assert "tests/dst/test_dst_two_host_seeds.py::test_the_invariants_hold_with_two_hosts_under_seed" in named
    assert "tests/test_engine.py::test_live_matches_replay_on_a_real_day" in named
    assert len(named) == 4
    for nodeid in named:  # the table names tests that exist (a renamed test would leave a stale line)
        path, name = nodeid.split("::")
        tree = ast.parse((ROOT / path).read_text())
        assert any(isinstance(n, ast.FunctionDef) and n.name == name for n in ast.walk(tree)), nodeid
    # the budget in ci.yml is the table's count
    assert 'KAIBOT_MAX_SKIPPED: "4"' in (ROOT / ".github" / "workflows" / "ci.yml").read_text()


def test_t6_13_a_skip_the_table_does_not_name_is_found_whatever_its_parameters():
    named = {"tests/a.py::test_x"}
    assert conftest.undocumented_skips(["tests/a.py::test_x[seed0]", "tests/a.py::test_x"], named) == []
    assert conftest.undocumented_skips(["tests/a.py::test_y", "tests/b.py::test_x[1]"], named) == [
        "tests/a.py::test_y", "tests/b.py::test_x"]
    # only the "Skipped on purpose" section counts: the "Run in CI" table above it names tests that must run
    text = "## Run in CI\n| `tests/a.py::test_run` |\n## Skipped on purpose: 1\n| `tests/a.py::test_x` |\n## Other\n"
    assert conftest.documented_skips(text) == {"tests/a.py::test_x"}


def test_t6_13_hypothesis_is_derandomised_in_the_suite():
    from hypothesis import settings

    assert settings().derandomize is True and settings().database is None


def test_t6_13_a_hunted_seed_that_tries_a_blocked_host_fails(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tests" / "dst"))
    import net_guard
    import soak
    import world

    class Ok:
        ok, violations = True, []

    def run_seed(seed, **kw):
        with contextlib.suppress(OSError):  # swallowed, as an outage
            socket.getaddrinfo("abcdefgh.supabase.co", 443)
        return Ok()

    monkeypatch.setattr(world, "run_seed", run_seed)
    seed, ok, violations = soak._hunt_run(7)
    assert (seed, ok) == (7, False) and any("#1440" in v and "abcdefgh.supabase.co" in v for v in violations)
    assert net_guard.take() == []
    monkeypatch.setattr(world, "run_seed", lambda seed, **kw: Ok())
    assert soak._hunt_run(8) == (8, True, [])



def test_t6_13_a_run_with_a_skip_the_table_does_not_name_fails(tmp_path):
    """The hook itself, in a child pytest with the suite's conftest: one undocumented skip, under the count budget."""
    import os
    import subprocess
    import sys

    case = tmp_path / "test_case.py"
    case.write_text("import pytest\n\n\n@pytest.mark.skip(reason='nobody wrote it down')\ndef test_new_skip():\n"
                    "    pass\n\n\ndef test_ok():\n    pass\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "tests"), str(ROOT / "src")]),
           "KAIBOT_MAX_SKIPPED": "9"}
    for k in ("KAIBOT_TEST_SHARD", "KAIBOT_TEST_PG_AUTO"):
        env.pop(k, None)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-p", "no:xdist", "-p", "no:randomly", str(case)],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=300)
    out = r.stdout + r.stderr
    assert r.returncode == 1 and "not named in docs/ops/skipped_tests.md" in out and "test_new_skip" in out, out
