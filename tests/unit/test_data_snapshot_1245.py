"""#1245 (audit 4 R-6): every research report of the gate's scripts records the data snapshot it read (a manifest
hash of the daily store and the universe files, with the store's key count), and the re-score prints it per report."""

from __future__ import annotations

import re

from kaibot.engine.config import ROOT
from kaibot.evaluation import results, snapshot

SCRIPTS = ("index_core_book", "trend_momentum_gbm", "screen_batch", "near_close_1550_rerun", "index_core",
           "trend_momentum_band", "trend_momentum_ensemble", "trend_momentum_overlay", "low_beta_sleeve",
           "earnings_surprise_drift")


def store(tmp, files):
    for rel, raw in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    return tmp


def test_the_id_changes_with_one_byte_and_counts_the_keys(tmp_path):
    a = store(tmp_path / "a", {"daily/bars/symbol=AAA.parquet": b"x" * 10, "daily/bars/symbol=BBB.parquet": b"y",
                               "daily/keys.csv": b"k\n"})
    s1 = snapshot.store_snapshot(a, repo=ROOT)
    assert s1["id"].startswith("sha256:") and s1["keys"] == 2 and s1["files"] >= 3
    assert snapshot.store_snapshot(a, repo=ROOT) == s1  # same bytes, same id
    (a / "daily/bars/symbol=BBB.parquet").write_bytes(b"z")
    assert snapshot.store_snapshot(a, repo=ROOT)["id"] != s1["id"]
    none = snapshot.store_snapshot(tmp_path / "empty", repo=ROOT)
    assert none["id"] is None and none["keys"] == 0 and "not recorded" in snapshot.text(none)
    assert re.match(r"Data snapshot `sha256:[0-9a-f]{12}…` \(2 store keys", snapshot.text(s1))


def test_every_gate_script_writes_it_and_the_reader_keeps_it(tmp_path):
    for name in SCRIPTS:
        src = (ROOT / "scripts" / f"{name}.py").read_text()
        assert '"data_snapshot": snapshot.store_snapshot(data_dir)' in src, name
    meta = results._meta(tmp_path / "core_x.json", {"set": "core", "data_snapshot": {"id": "sha256:ab", "keys": 716}})
    assert meta["data_snapshot"] == {"id": "sha256:ab", "keys": 716}
    assert results._meta(tmp_path / "core_x.json", {"set": "core"})["data_snapshot"] is None
    rescore = (ROOT / "scripts" / "gate_v3_rescore.py").read_text()
    assert "## The data each row read (#1245)" in rescore and "snapshot.text(v)" in rescore
