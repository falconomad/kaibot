"""CI sharding (#221): `KAIBOT_TEST_SHARD=k/n` runs only the k-th of n disjoint parts of the collected tests.

Every test lands in exactly one part (a stable CRC32 of its node id, modulo n), so the n CI jobs together run the
same tests as one plain `pytest` run; nothing is skipped or marked. Without the variable nothing changes.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest
from ci_shard import parse_shard, shard_of


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    value = os.environ.get("KAIBOT_TEST_SHARD")
    if not value:
        return
    k, n = parse_shard(value)
    keep = [it for it in items if shard_of(it.nodeid, n) == k]
    drop = [it for it in items if shard_of(it.nodeid, n) != k]
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep


def pytest_report_header(config: pytest.Config) -> str | None:
    value = os.environ.get("KAIBOT_TEST_SHARD")
    return f"KAIBOT_TEST_SHARD={value}: one part of the suite; the other CI jobs run the rest" if value else None


# ---------------------------------------------------------------- #256: the SQL tests' scratch Postgres, skip budget

_SCRATCH = None


def pytest_configure(config: pytest.Config) -> None:
    """KAIBOT_TEST_PG_AUTO=1 (CI): the SQL tests that need a scratch Postgres with the migrations applied
    (KAIBOT_TEST_PG) get one: a private local cluster with every migration (tests/pg_scratch.py), one database per
    xdist worker. Never Supabase. Without Postgres binaries, or with KAIBOT_TEST_PG set already, nothing changes."""
    global _SCRATCH
    import net_guard

    net_guard.install()  # #1440: a connection to a blocked host fails the test (see _no_real_supabase)
    from kaibot.engine import event_names

    event_names.STRICT = True  # M10 1.22 (#447): an event name the registry lacks fails the test that writes it
    # audit 2 7.6 (#716): the machine-wide rate-limit windows of this test process (and each xdist worker) live in a
    # temp folder of their own, never in the repo's data/ratelimit, and never shared with a running engine
    if not os.environ.get("KAIBOT_RATELIMIT_DIR"):
        import tempfile

        os.environ["KAIBOT_RATELIMIT_DIR"] = tempfile.mkdtemp(prefix="kaibot-ratelimit-")
    if os.environ.get("KAIBOT_TEST_PG_AUTO") != "1":
        return
    worker = getattr(config, "workerinput", None)
    if worker is not None:  # an xdist worker: its own copy of the template on the main process's cluster
        base = os.environ.get("KAIBOT_TEST_PG_BASE")
        if base and not os.environ.get("KAIBOT_TEST_PG"):
            from pg_scratch import attach

            os.environ["KAIBOT_TEST_PG"] = attach(base, f"kb_{worker['workerid']}")
        return
    if os.environ.get("KAIBOT_TEST_PG"):
        return
    from pg_scratch import ScratchPg

    try:
        _SCRATCH = ScratchPg()
    except (FileNotFoundError, OSError):
        return  # no binaries: the SQL tests stay skipped (and are counted)
    _SCRATCH.build_template()
    base = _SCRATCH.conn("postgres").rsplit(" -d ", 1)[0]
    os.environ["KAIBOT_TEST_PG_BASE"] = base  # the workers start after this and inherit it
    if not config.getoption("numprocesses", default=None):  # no xdist: this process runs the tests itself
        os.environ["KAIBOT_TEST_PG"] = _SCRATCH.copy("kb_main")


def pytest_unconfigure(config: pytest.Config) -> None:
    if _SCRATCH is not None and getattr(config, "workerinput", None) is None:
        _SCRATCH.stop()


# T6-13 (#1688): every Hypothesis search of the suite is derandomised, as the stateful machine already was (#494): a
# pull request is never turned red by a draw that another pull request did not get, and a failure is the same on every
# run (no example database: CI keeps none). `print_blob` prints the reproduce line. A test's own @settings still wins
# for what it sets. KAIBOT_HYPOTHESIS_RANDOM=1: a fresh random search (a weekly job, or by hand).
try:
    from hypothesis import settings as _hyp_settings
except ImportError:  # pragma: no cover (in the locked set)
    _hyp_settings = None
if _hyp_settings is not None:
    _hyp_settings.register_profile("kaibot", derandomize=True, database=None, print_blob=True)
    _hyp_settings.register_profile("kaibot-random", database=None, print_blob=True)
    _hyp_settings.load_profile("kaibot-random" if os.environ.get("KAIBOT_HYPOTHESIS_RANDOM") == "1" else "kaibot")


def documented_skips(text: str | None = None) -> set[str]:
    """T6-13 (#1688): the test ids of docs/ops/skipped_tests.md's "Skipped on purpose" table (`tests/...::name`)."""
    if text is None:
        text = (Path(__file__).resolve().parents[1] / "docs" / "ops" / "skipped_tests.md").read_text()
    part = text.split("## Skipped on purpose", 1)[-1].split("\n## ", 1)[0]
    return set(re.findall(r"`(tests/[^`:]+\.py::[A-Za-z0-9_]+)`", part))


def undocumented_skips(nodeids, documented: set[str]) -> list[str]:
    """The skipped tests (their ids, parameters dropped) that the table does not name."""
    return sorted({n.split("[", 1)[0] for n in nodeids} - documented)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """KAIBOT_MAX_SKIPPED (CI): more skipped tests than docs/ops/skipped_tests.md accounts for fails the run, so a
    new skip has to be written down there (and its reason is printed by `-rs`). T6-13 (#1688): and every skipped test
    must be NAMED in that table: the count alone is per part (two parts could skip twice the budget)."""
    limit = os.environ.get("KAIBOT_MAX_SKIPPED")
    if not limit or getattr(session.config, "workerinput", None) is not None:
        return
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    skipped = tr.stats.get("skipped", []) if tr is not None else []
    n = len(skipped)
    if n > int(limit):
        if tr is not None:
            tr.write_line(f"{n} tests skipped, more than the {limit} docs/ops/skipped_tests.md accounts for: "
                          "write the new skip down there (or make it run)", red=True)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    unnamed = undocumented_skips((getattr(r, "nodeid", "") for r in skipped), documented_skips())
    if unnamed:
        if tr is not None:
            tr.write_line("skipped tests not named in docs/ops/skipped_tests.md (\"Skipped on purpose\"): "
                          + ", ".join(unnamed), red=True)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


# ------------------------------------------------- #1440: no test reaches a real Supabase project or Nasdaq Trader


@pytest.fixture(autouse=True)
def _no_real_supabase():
    """#1440: tests/net_guard.py refuses every connection to a blocked host (audit 6 T-11: every host but this
    machine's own). The code under test may catch that error (it reads like an outage), so the attempt is also recorded
    and fails the test here, loudly."""
    import net_guard

    net_guard.take()
    yield
    tried = net_guard.take()
    if tried:
        pytest.fail("#1440: this test tried to reach a blocked host (use fakes and fixtures, never the network):\n"
                    + "\n".join(tried), pytrace=False)


# ---------------------------------------------------------------- M11 2.6: the hold-out and synthetic test data


@pytest.fixture(autouse=True)
def _synthetic_bars_have_no_holdout(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests run the research scripts on SYNTHETIC bars dated up to 2026. There is nothing to hold back in made-up
    data, so for them the guard lets every window through. This is a patch inside the test process only: the
    code has no switch, no environment variable and no flag that turns the guard off. `tests/unit/test_holdout.py`
    runs against the real `config/holdout.yaml` and is left alone."""
    if request.module.__name__.rsplit(".", 1)[-1] == "test_holdout":
        return
    from kaibot.evaluation import holdout

    monkeypatch.setattr(holdout, "check", lambda *args, **kwargs: None)


# ---------------------------------------------------------------- #837: the research runner's check gate


@pytest.fixture(autouse=True)
def _runner_commit_checks_green(monkeypatch: pytest.MonkeyPatch) -> None:
    """#837: a runner tick reads the GitHub check runs of its commit before its first job. Tests never ask GitHub:
    every commit's checks read green here. tests/unit/test_runner_checks_837.py tests the gate with its own reads
    (it keeps the real `commit_checks` from import time)."""
    rr = sys.modules.get("research_runner")
    if rr is not None and hasattr(rr, "commit_checks"):
        monkeypatch.setattr(rr, "commit_checks", lambda *a, **k: [
            {"name": "python", "status": "completed", "conclusion": "success"}])


# ---------------------------------------------------------------- #514: no environment variable leaks between tests


@pytest.fixture(autouse=True)
def _no_environment_leak():
    """`kaibot.engine.config.load_env_file` fills os.environ with `setdefault`, so a test that loads a `.env` (or
    any code that sets a variable) used to leave ALPACA_BASE_URL and the other keys set for every later test
    (QA on #499; decision 16 section 15, item 6). After each test, every variable it ADDED is removed again.
    Variables set before the test (the CI's own, pytest_configure's, a module fixture's) are left as they are."""
    before = set(os.environ)
    yield
    for key in set(os.environ) - before:
        os.environ.pop(key, None)


# ---------------------------------------------------------------- M10 1.23 (#448): the switches loaded at start


@pytest.fixture(autouse=True)
def _no_switches_loaded_between_tests():
    """`Settings.from_env` loads the KAIBOT_* switches once for the process (common/switches.start). A test that
    starts must not leave its switches for the next one: each test begins and ends with none loaded, so a reader
    answers from the environment as that test set it."""
    from kaibot.common import switches

    switches.reset()
    yield
    switches.reset()


# Audit 6, E36-2 / E36-7 (#1539, #1544): the fail-safes place a stop only for a rule pre-registered with one, and the
# watchdog's flatten sells shares no sleeve explains only with the intraday path on. Tests of that machinery (stops
# re-created, intraday shares sold) ask for these explicitly; the live defaults are tested in
# tests/test_audit6_e36_2_e36_7_failsafe_rule.py.
@pytest.fixture
def md_rule_has_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    """trend_momentum as if its pre-registration had a protective stop (the fail-safes then re-create one)."""
    from kaibot.engine import failsafe

    monkeypatch.setitem(failsafe.PREREG_STOP_ATR, "trend_momentum", 3.0)


@pytest.fixture
def intraday_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """config/profiles.yaml `intraday.enabled: true` for the watchdog (its flatten sells the intraday shares)."""
    import kaibot.risk.profiles as prof

    monkeypatch.setattr(prof, "intraday_enabled", lambda *a, **k: True)


@pytest.fixture
def failsafes_before_audit6(monkeypatch: pytest.MonkeyPatch, intraday_on) -> None:
    """The world a seed was found in before audit 6: the fail-safes put a stop on every multi-day sleeve (E36-2),
    the watchdog's flatten sells shares no sleeve explains (E36-7), and the engine cancels a fail-safe stop only in
    the send (not at every sync). For the soak seeds whose story is such a stop; the live rules keep their own
    pre-registration (no stop), so the live daily path builds as before."""
    from kaibot.engine import failsafe
    from kaibot.engine import live_daily as ld

    monkeypatch.setattr(failsafe, "wants_stop", lambda strategy: True)
    monkeypatch.setattr(ld.LiveDaily, "_release_failsafe_stops", lambda self: None)
