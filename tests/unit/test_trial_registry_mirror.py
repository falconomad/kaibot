"""#1246 (audit 4 R-7): every trial row mirrored to kaibot.trial_registry through the helper (migration 0068).

A fake helper session stands in for the three SQL functions with their semantics (insert only, on conflict do
nothing, digest = sha256 of the code-point-sorted ids); tests/test_trial_registry_mirror_sql.py checks that the SQL
agrees with `trials.ids_sha256` on a scratch Postgres."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import trial_registry as tr  # noqa: E402

from kaibot.evaluation import trials  # noqa: E402


class FakeHelper:
    def __init__(self, have=None, fail=None):
        self.table = {r["trial_id"]: r for r in (have or [])}
        self.calls, self.fail = [], fail

    def rpc(self, fn, args):
        self.calls.append((fn, args))
        if self.fail:
            raise RuntimeError(self.fail)
        if fn == "kb_helper_trial_registry_missing":
            return sorted({i for i in args["p_ids"] if i not in self.table})
        if fn == "kb_helper_trial_registry_append":
            assert len(args["p_rows"]) <= 500
            added = 0
            for r in args["p_rows"]:
                if r["trial_id"] not in self.table:
                    self.table[r["trial_id"]] = r
                    added += 1
            return {"received": len(args["p_rows"]), "added": added, **self.digest()}
        if fn == "kb_helper_trial_registry_digest":
            return self.digest()
        raise AssertionError(fn)

    def digest(self):
        ids = sorted(self.table)
        return {"rows": len(ids), "configurations_logged": sum(r["n_trials"] for r in self.table.values()),
                "ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest()}


def _row(tid, n=1, **kw):
    return {"trial_id": tid, "strategy": "trend_momentum", "n_trials": n, "prereg_sha256": "ab", **kw}


def test_ids_sha256_is_order_free_and_code_point_sorted():
    assert trials.ids_sha256(["b", "a", "a"]) == hashlib.sha256(b"a\nb").hexdigest()
    assert trials.ids_sha256(["Z", "a"]) == hashlib.sha256(b"Z\na").hexdigest()  # upper case first, as collate "C"
    assert trials.ids_sha256([]) == hashlib.sha256(b"").hexdigest()


def test_the_first_mirror_is_the_backfill_and_the_second_adds_nothing():
    rows = [_row(f"t{i}", n=i % 3) for i in range(450)] + [{"strategy": "x", "n_trials": 2, "proposal_id": "p"}]
    h = FakeHelper()
    out = trials.mirror(h, rows)
    assert out["missing_before"] == 451 and out["added"] == 451 and out["match"]
    assert out["database_rows"] == out["file_trials"] == 451 and out["only_in_database"] == 0
    assert out["database_configurations_logged"] == out["file_configurations_logged"]
    assert sum(1 for fn, _ in h.calls if fn == "kb_helper_trial_registry_append") == 3  # batches of 200
    # the row without an id goes in under its content id, the same one `load` gives it
    assert any(k.startswith("sha256:") for k in h.table)
    again = trials.mirror(h, rows)
    assert again["missing_before"] == 0 and again["added"] == 0 and again["match"]


def test_a_row_only_in_the_table_is_a_mismatch_and_a_dry_run_writes_nothing():
    h = FakeHelper(have=[trials.db_row(_row("elsewhere"))])
    out = trials.mirror(h, [_row("a"), _row("b")], send=False)
    assert out["added"] == 0 and not out["match"] and out["missing_before"] == 2 and set(h.table) == {"elsewhere"}
    out = trials.mirror(h, [_row("a"), _row("b")])
    assert out["added"] == 2 and not out["match"] and out["only_in_database"] == 1


def _file(tmp_path, rows):
    d = tmp_path / "data"
    d.mkdir()
    (d / "trials.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
    return d


def test_the_script_says_match_mismatch_or_unverified_with_its_exit_code(tmp_path, capsys):
    d = _file(tmp_path, [_row("a"), _row("b")])
    h = FakeHelper()
    out = tr.main(["mirror", "--data", str(d)], helper_factory=lambda _f: (h, ""))
    assert out["status"] == "match" and out["added"] == 2 and out["unreadable_lines"] == 1
    assert json.loads(capsys.readouterr().out)["status"] == "match"
    h.table["stray"] = trials.db_row(_row("stray"))
    with pytest.raises(SystemExit) as e:
        tr.main(["mirror", "--data", str(d)], helper_factory=lambda _f: (h, ""))
    assert e.value.code == 1 and json.loads(capsys.readouterr().out)["status"] == "mismatch"
    with pytest.raises(SystemExit) as e:
        tr.main(["mirror", "--data", str(d)], helper_factory=lambda _f: (None, "no helper.env"))
    assert e.value.code == 2 and json.loads(capsys.readouterr().out) == {
        "file": "trials.jsonl", "present": True, "unreadable_lines": 1, "status": "unverified", "why": "no helper.env"}
    with pytest.raises(SystemExit) as e:  # 0068 not applied: PostgREST answers 404, said, never raised
        tr.main(["mirror", "--data", str(d)], helper_factory=lambda _f: (FakeHelper(fail="helper 404: no fn"), ""))
    assert e.value.code == 2 and "404" in json.loads(capsys.readouterr().out)["why"]


def test_the_mirror_never_reads_the_service_key():
    src = (ROOT / "scripts" / "trial_registry.py").read_text()
    body = src[src.index("def make_helper"):src.index("def main(")]
    assert "SERVICE" not in body and "make_store" not in body and "--env" not in body
    assert "helper_env(" in body
