"""#844: the in-between states of the PSKY -> SKYD rename, on the REAL live loader (`live_daily.StoreLoader`, the
integrity gate, `daily_report.load_store`, the committed membership) and a synthetic store shaped like the Mac's.

The membership files are read from the checkout at every evening's load, and the research runner (which follows
main) writes into the store the engine's pinned release reads. So between the merge and the day everything is in
step, two mixed states exist, in either order:

  (a) NEW membership (the company is SKYD) + OLD store (no SKYD@2026-11-05 yet; the 27 Nov job's hole marker for
      PSKY@2026-11-05, or a bar file under that key if a fetch ever wrote one);
  (b) OLD membership (the company is PSKY) + NEW store (the runner has fetched SKYD@2026-11-05).

Neither may stop the evening's decision: a view never stops for one member without a key. It holds that member back
(no column: never ranked, never bought) and says so by name."""

from __future__ import annotations

import logging
import os
import shutil
from datetime import date
from pathlib import Path

import numpy as np
import pit_store_helpers as h
import pytest
from daily_helpers import START, FakeAlpaca, bars, run, sessions

from kaibot.engine import live_daily
from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit

OLD_KEY, NEW_KEY = "PSKY@2026-11-05", "SKYD@2026-11-05"
PSKY_ENDS = date(2026, 10, 5)  # the vendor's PSKY series as of 2026-11-05 stops here


def new_membership() -> pit.Membership:
    """The committed membership (built without `Membership.load`, which `evening` replaces)."""
    return pit.Membership(pit.read_changes(), pit.read_ticker_map(), pit.read_universe(), h.LAST)


def old_membership() -> pit.Membership:
    """The membership of a release cut before #844: the same log without the 6 Oct ticker change and its row."""
    log = [pit.Change(ch.date, tuple(t for t in ch.added if t != "SKYD"), tuple(t for t in ch.removed if t != "PSKY"),
                      ch.source) for ch in pit.read_changes()]
    aliases = {t: v for t, v in pit.read_ticker_map().items() if t != "PSKY"}
    return pit.Membership(log, aliases, pit.read_universe(), h.LAST)


@pytest.fixture(scope="module")
def old_store(tmp_path_factory) -> Path:
    """The Mac's store today: every key the 12 Nov fetch wrote (741 with bars) and, for PSKY@2026-11-05, the hole
    marker the 27 Nov job left ("asof_not_covered; Alpaca returned 2025-08-07..2026-10-05")."""
    root = tmp_path_factory.mktemp("old_store")
    old = old_membership()
    assert old.keys("PSKY") == [OLD_KEY] and "SKYD" not in old.spells
    store = h.build_store(root, [k for k in h.store_keys_as_fetched(old) if k != OLD_KEY])
    db._hole(store, db.Request("PSKY", date(2026, 11, 5)), "asof_not_covered", db.START, h.LAST, h.NOW,
             first="2025-08-07", last=str(PSKY_ENDS))
    db.write_holes(store)
    assert len(db.store_keys(store)) == 741
    return root


def variant(old_store: Path, tmp_path: Path, *, psky_file=False, skyd=False) -> Path:
    """A copy of the old store (hard links: nothing is rewritten) with the files a state adds."""
    root = tmp_path / "data"
    shutil.copytree(old_store, root, copy_function=os.link)
    if psky_file:  # as if a fetch had stored what the vendor returned for the retired ticker
        db.bars_path(root / "daily", OLD_KEY).with_suffix(".empty").unlink()
        h.build_store(root, {OLD_KEY: PSKY_ENDS})
    if skyd:
        h.build_store(root, [NEW_KEY])
    return root


def evening(root: Path, m: pit.Membership, monkeypatch):
    """The live loader's view of the store's last session, with `m` as the membership its checkout holds."""
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: m))
    return live_daily.StoreLoader(root, h.UNIVERSE)(h.LAST, h.NOW)


def test_a_new_membership_on_the_old_store_loads_and_names_the_member_it_holds_back(old_store, tmp_path,
                                                                                    monkeypatch, caplog):
    """State (a), as the Mac has it: from the release that contains #844 until the SKYD key is fetched."""
    before = evening(variant(old_store, tmp_path / "b"), old_membership(), monkeypatch)  # today: the baseline
    with caplog.at_level(logging.WARNING, logger="kaibot.engine.daily_report"):
        data = evening(variant(old_store, tmp_path / "a"), new_membership(), monkeypatch)
    assert data.dates[-1].astype(object) == h.LAST and list(data.symbols) == list(before.symbols)
    assert NEW_KEY not in data.symbols and OLD_KEY not in data.symbols and len(data.stocks) == 713
    assert data.notes["no_key"] == ["SKYD"] and before.notes["no_key"] == ["PSKY"]
    (said,) = [r.getMessage() for r in caplog.records if f"SKYD ({NEW_KEY})" in r.getMessage()]
    assert "1 current S&P 500 member has no key and is held back from this view (never ranked or bought)" in said


def test_a_bar_file_under_the_retired_key_does_not_stop_the_evening(old_store, tmp_path, monkeypatch):
    """State (a) if a fetch had written a file under PSKY@2026-11-05. Before the fix in this PR the new membership
    called that file "the store holds the member under another key" and raised KeyMismatchError: DataNotReady, no
    rule decides, new sales included. The key is nobody's: on 5 Nov the company's ticker was SKYD."""
    root = variant(old_store, tmp_path, psky_file=True)
    assert OLD_KEY in db.store_keys(root / "daily")
    m = new_membership()
    assert m.company_of("PSKY", date(2026, 11, 5)) == "PSKY" and "PSKY" not in m.spells
    data = evening(root, m, monkeypatch)
    assert data.dates[-1].astype(object) == h.LAST and OLD_KEY not in data.symbols and len(data.stocks) == 713
    assert data.notes["no_key"] == ["SKYD"]
    # the #812 protection is intact: the member's key under another as-of date is still a loud mismatch
    drifted = [k for k in db.store_keys(root / "daily") if k != "ACGL@2026-11-05"] + ["ACGL@2026-11-18"]
    with pytest.raises(pit.KeyMismatchError, match="ACGL: expects ACGL@2026-11-05, the columns hold ACGL@2026-11-18"):
        m.key_map(drifted)


def test_an_old_membership_on_the_new_store_loads_exactly_as_before(old_store, tmp_path, monkeypatch):
    """State (b): the runner (on main) has fetched SKYD@2026-11-05 into the store a pinned, older engine reads."""
    before = evening(variant(old_store, tmp_path / "b"), old_membership(), monkeypatch)
    data = evening(variant(old_store, tmp_path / "n", skyd=True), old_membership(), monkeypatch)
    assert list(data.symbols) == list(before.symbols) and NEW_KEY not in data.symbols  # the unknown key is not read
    assert data.notes["no_key"] == ["PSKY"] and len(data.stocks) == 713
    assert np.array_equal(data.raw_c, before.raw_c, equal_nan=True) and np.array_equal(data.ok, before.ok)


def test_in_step_the_member_is_a_column_and_nobody_is_held_back(old_store, tmp_path, monkeypatch):
    data = evening(variant(old_store, tmp_path, skyd=True), new_membership(), monkeypatch)
    assert NEW_KEY in data.symbols and len(data.stocks) == 714 and data.notes["no_key"] == []


# ---------------------------------------------------------------- (c) nothing destroys the old entry


def test_the_night_fetch_leaves_the_retired_key_alone_and_fetches_the_new_one(tmp_path, monkeypatch, capsys):
    """With the fetch list rebuilt (SKYD,2026-11-05) or not (still PSKY,2026-11-05), whichever checkout runs it."""
    days = sessions(START)
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    fake.add("SPY", bars(days, [600.0] * len(days)))
    fake.add("SKYD", bars(days, [8.0 + i * 0.01 for i in range(len(days))]), asof="2026-11-05")
    store = tmp_path / "data" / "daily"
    marker = db.bars_path(store, OLD_KEY).with_suffix(".empty")
    db._hole(store, db.Request("PSKY", date(2026, 11, 5)), "asof_not_covered", db.START, h.LAST, h.NOW)
    kept = marker.read_bytes()
    csv_old, csv_new = tmp_path / "old.csv", tmp_path / "new.csv"
    csv_old.write_text("symbol,asof_date\nPSKY,2026-11-05\n")
    csv_new.write_text("symbol,asof_date\nSKYD,2026-11-05\n")

    assert run(tmp_path, "--no-universe", "--symbols-file", str(csv_old), "--no-actions") == 0  # the list not rebuilt
    assert fake.requests == [] and marker.read_bytes() == kept and db.store_keys(store) == []  # a known hole: not asked
    assert run(tmp_path, "--no-universe", "--symbols-file", str(csv_new), "--no-actions") == 0
    assert db.store_keys(store) == [NEW_KEY] and marker.read_bytes() == kept  # the old entry is still there
    assert {s for s, _ in fake.bar_requests()} == {"SKYD"}
    n = len(fake.requests)
    assert run(tmp_path, "--no-universe", "--symbols-file", str(csv_old), "--no-actions") == 0  # an older checkout
    assert len(fake.requests) == n and db.store_keys(store) == [NEW_KEY] and marker.read_bytes() == kept


def test_rebuilding_the_fetch_list_writes_two_files_and_swaps_one_line(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("fetch_sp500_history", h.ROOT / "scripts" / "fetch_sp500_history.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "universe"
    assert mod.build(new_membership(), out) == 0
    assert sorted(p.name for p in out.iterdir()) == ["former_members.csv", "spells.csv"]  # nothing else is touched
    new = set((out / "former_members.csv").read_text().splitlines())
    pit.write_symbols_file(old_membership().former_members(), tmp_path / "old.csv")
    old = set((tmp_path / "old.csv").read_text().splitlines())
    assert new - old == {"SKYD,2026-11-05"} and old - new == {"PSKY,2026-11-05"} and len(new) == len(old) == 443
