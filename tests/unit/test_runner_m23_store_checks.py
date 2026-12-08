"""M23 (audit 3; #843, #845, #846, #847): the production checks of the point-in-time store as research runner jobs.
The allow-list entry of scripts/check_pit_store.py is read-only (no keys, no writes, no path flag) and each ticket's
job is queued to need the SKYD key job (#844) and posts on its own ticket."""

from __future__ import annotations

import sys

import pytest

from kaibot.engine.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import research_runner as rr  # noqa: E402

CHECK = "scripts/check_pit_store.py"


def _jobs(prefix: str) -> list:
    cfg = rr.load_allowed()
    return [rr.check_job(j, cfg) for j in rr.load_queue() if j["id"].startswith(prefix)]


def test_843_the_store_check_is_allowed_read_only():
    spec = rr.load_allowed().specs[CHECK]
    assert {"--json", "--complete"} <= set(spec.flags)
    # every flag is a switch, except #849's --universe, which takes one of the two universe names only
    assert all(v is None for k, v in spec.flags.items() if k != "--universe")
    assert spec.flags["--universe"].pattern == "tickers|full_index"
    assert not spec.env and not spec.writes and not spec.sec and spec.heavy and spec.timeout_min <= 15
    assert not spec.holdout_opening and not spec.engine_journal
    for args in ([], ["--json"], ["--complete"], ["--json", "--complete"]):
        assert rr.check_args(spec, args) is not None


@pytest.mark.parametrize("args", [["--data", "/"], ["--universe-file", "x.yaml"], ["--env", "x"], ["--json=1"],
                                  ["--complete", "x"], ["--d", "/"], ["--univ", "x"], ["--json", "--json"]])
def test_843_the_store_check_takes_no_path_and_no_value(args):
    with pytest.raises(rr.JobError):
        rr.check_args(rr.load_allowed().specs[CHECK], args)


def test_843_the_check_job_runs_after_the_skyd_key_and_posts_on_843():
    ids = [j["id"] for j in rr.load_queue()]
    (j,) = _jobs("pit-store-check-843-")
    assert j.spec.target == CHECK and j.args == () and j.issue == 843
    assert j.needs == ("daily-key-skyd-2026-12-05",)
    assert ids.index(j.id) > ids.index("daily-key-skyd-2026-12-05")


def test_845_the_check_job_needs_the_skyd_key_and_posts_on_845():
    ids = [j["id"] for j in rr.load_queue()]
    (j,) = _jobs("pit-store-check-845-")
    assert j.spec.target == CHECK and j.args == () and j.issue == 845
    assert j.needs == ("daily-key-skyd-2026-12-05",)
    assert ids.index(j.id) > ids.index("daily-key-skyd-2026-12-05")


def test_846_the_manifest_flag_is_allowed_and_the_job_needs_the_download_that_writes_the_manifest():
    spec = rr.load_allowed().specs[CHECK]
    assert spec.flags["--manifest"] is None and rr.check_args(spec, ["--manifest"]) == ("--manifest",)
    with pytest.raises(rr.JobError):
        rr.check_args(spec, ["--manifest", "keys.csv"])
    (j,) = _jobs("pit-store-check-846-")
    assert j.spec.target == CHECK and j.args == ("--manifest",) and j.issue == 846
    assert j.needs == ("daily-key-skyd-2026-12-05",)


def test_847_the_check_job_needs_the_skyd_key_and_posts_on_847():
    (j,) = _jobs("pit-store-check-847-2026-12-04")
    assert j.spec.target == CHECK and j.args == () and j.issue == 847
    assert j.needs == ("daily-key-skyd-2026-12-05",)


def test_847_the_december_changes_queue_their_key_jobs_and_the_next_check():
    """The pull request that enters the December 2026 changes queues the keys in force (SN, RKT) and #847's check."""
    (sn,) = _jobs("daily-key-sn-")
    (rkt,) = _jobs("daily-key-rkt-")
    assert sn.args == ("--key", "SN@2026-12-02", "--retry-holes", "--per-min", "40") and sn.issue == 847
    assert rkt.args == ("--key", "RKT@2026-12-04", "--retry-holes", "--per-min", "40") and rkt.issue == 847
    (j,) = _jobs("pit-store-check-847-dec-")
    assert j.spec.target == CHECK and j.args == () and j.issue == 847
    assert j.needs == (sn.id, rkt.id)


def test_830_the_check_job_after_the_restart_needs_nothing_and_posts_on_830():
    """#830 (10A.6): the store check's last line, read after the restart without the owner: no `needs`, so it runs on
    the next tick whatever the SKYD key job did."""
    (j,) = _jobs("pit-store-check-830-")
    assert j.spec.target == CHECK and j.args == () and j.issue == 830
    assert j.needs == ()


def test_849_the_full_index_check_is_queued_again_after_the_december_changes():
    """#849: the 5 Dec full-index job failed on AES and TECH only; both left the index (#1079). The same read-only
    check on the full-index view runs again after #847's December key jobs and posts on #847."""
    ids = [j["id"] for j in rr.load_queue()]
    (j,) = _jobs("pit-store-check-849-full-index-2026-12-08")
    assert j.spec.target == CHECK and j.args == ("--universe", "full_index") and j.issue == 847
    assert j.needs == ()
    assert ids.index(j.id) > ids.index("pit-store-check-847-dec-changes-2026-12-07")


def test_1124_the_frozen_sn_and_rkt_keys_are_fetched_again_before_a_new_full_index_check():
    """#1124: the 8 Dec night fetch ran on the release before #1079 and left SN and RKT at their bars of 4 Dec. Both
    keys are asked again (exactly those keys), then the full-index check runs once more and posts on #847."""
    ids = [j["id"] for j in rr.load_queue()]
    (sn,) = _jobs("key-refetch-sn-1124-")
    (rkt,) = _jobs("key-refetch-rkt-1124-")
    assert sn.args == ("--key", "SN@2026-12-02", "--per-min", "40") and sn.issue == 847
    assert rkt.args == ("--key", "RKT@2026-12-04", "--per-min", "40") and rkt.issue == 847
    (j,) = _jobs("pit-store-check-849-full-index-1124-")
    assert j.spec.target == CHECK and j.args == ("--universe", "full_index") and j.issue == 847
    assert j.needs == (sn.id, rkt.id) and ids.index(j.id) > max(ids.index(sn.id), ids.index(rkt.id))
