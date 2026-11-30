"""#844: the in-between states of the PSKY -> SKYD rename, on the REAL live loader (`live_daily.StoreLoader`, the
integrity gate, `daily_report.load_store`, the committed membership) and a synthetic store shaped like the Mac's.

The membership files are read from the checkout at every evening's load, and the research runner (which follows
main) writes into the store the engine's pinned release reads. So between the merge and the day everything is in
step, two mixed states exist, in either order:

  (a) NEW membership (the company is SKYD) + OLD store (no SKYD@2026-11-05 yet; the 27 Nov job's hole marker for
      PSKY@2026-11-05, or a bar file under that key if a fetch ever wrote one);
  (b) OLD membership (the company is PSKY) + NEW store (the runner has fetched SKYD@2026-11-05).

Neither may stop the evening's decision: a view never stops for one member without a key. It holds that member back
(no column: never ranked, never bought) and says so by name. Each evening here ends in a decision of every rule.

  (c) the night fetch and `fetch_sp500_history.py` change no existing entry of the store, in every order of "merge
      -> runner fetch -> engine release", with the owner's rebuild of the fetch list done or forgotten."""

from __future__ import annotations

import itertools
import logging
import os
import shutil
from datetime import date
from pathlib import Path

import numpy as np
import pit_store_helpers as h
import pytest
from daily_helpers import START, FakeAlpaca, bars, load_script, run, sessions

from kaibot.engine import live_daily
from kaibot.engine.daily import decide_after_close
from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit
from kaibot.strategies.momentum import VERSIONS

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
    """The live loader's view of the store's last session, with `m` as the membership its checkout holds. Also asks
    the loader's start-of-path report where the release has one (#824's `not_tradable`): it must not raise either."""
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: m))
    loader = live_daily.StoreLoader(root, h.UNIVERSE)
    if hasattr(loader, "not_tradable"):
        loader.not_tradable()
    data = loader(h.LAST, h.NOW)
    decides(data)
    return data


# A Wednesday fill: the Friday view's own fill (Monday) is no decision day for any rule, so the decision core is
# asked as on a decision evening. Each rule ranks the view and returns its list; a held name is kept or sold by name
DECISION_FILL = date(2026, 12, 2)


def decides(data) -> None:
    k = len(data.dates) - 1
    for name, rule in VERSIONS.items():
        tl = decide_after_close(rule, data, k, DECISION_FILL, {"AAPL": 10.0})
        assert tl is not None and tl.features["ranked"] > 0, name
        assert "AAPL" in tl.features["keep"] or "AAPL" in tl.features["sell"], name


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
    # #846 (D-5) replaced the #812 mismatch: a member's key under another as-of date (one inside its spell) names
    # that member, so it is read, not a KeyMismatchError; the retired PSKY key still names nobody
    drifted = [k for k in db.store_keys(root / "daily") if k != "ACGL@2026-11-05"] + ["ACGL@2026-11-18"]
    km = m.key_map(drifted)  # not strict: SKYD has no key in this state (the test above)
    assert drifted[km["ACGL"]] == "ACGL@2026-11-18" and OLD_KEY not in {drifted[j] for j in km.values()}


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


# ---------------------------------------------------------------- every order of merge, runner fetch, engine release

STEPS = ("merge", "runner_fetch", "engine_release")


def _files(store: Path) -> dict[str, tuple[int, int, int]]:
    """Every bar file and hole marker of the store, by name: (inode, size, mtime_ns). A rewrite changes the inode
    (daily_bars writes a temporary file and replaces), so an equal entry is the same file, untouched."""
    out = {}
    for f in (store / "bars").glob("symbol=*"):
        st = f.stat()
        out[f.name] = (st.st_ino, st.st_size, st.st_mtime_ns)
    return out


@pytest.fixture(scope="module")
def views() -> dict:
    """The evening views of the ordering test, by state (engine has the new membership, store has the new key)."""
    return {}


@pytest.mark.parametrize("rebuild", [True, False], ids=["list_rebuilt", "list_not_rebuilt"])
@pytest.mark.parametrize("order", list(itertools.permutations(STEPS)), ids="-".join)
def test_any_order_of_merge_runner_fetch_and_release_keeps_every_entry_and_every_evening_decides(
        old_store, views, tmp_path, monkeypatch, order, rebuild):
    """(c) on the Mac's store, in every order of the three events, with a night fetch and an evening after each:

    - merge: the checkout (the runner's, and the owner's after `git pull`) holds the new membership; with
      `list_rebuilt` the owner also runs `fetch_sp500_history.py` (data/universe/former_members.csv: SKYD, not PSKY);
    - runner_fetch: the runner's job `fetch_daily.py --key SKYD@2026-11-05 --retry-holes` from its checkout (before
      the merge that checkout does not know the key and refuses it, writing nothing);
    - engine_release: the engine's pinned checkout holds the new membership.

    After every step: no bar file or hole marker that existed is changed or removed (the 741 keys and the PSKY
    marker), the evening view loads, ends on the last session, never loses a column it had, names any member it
    holds back, and every rule decides."""
    root = variant(old_store, tmp_path)
    store = root / "daily"
    universe = root / "universe"
    pit.write_symbols_file(old_membership().former_members(), universe / "former_members.csv")
    hist = load_script("fetch_sp500_history")

    days = h.nyse_sessions.sessions(date(2024, 1, 1), h.LAST)[-h.SESSIONS:]
    start = db.START.isoformat()  # the night fetch's own start, as the store's files record it: they are all fresh
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    fake.add("SKYD", bars(days, [8.0 + i * 0.01 for i in range(len(days))]), asof="2026-11-05")

    state = {"checkout": old_membership(), "engine": old_membership()}

    def as_checkout(m):
        monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: m))

    def night():
        as_checkout(state["checkout"])
        assert run(root.parent, "--symbols-file", str(universe / "former_members.csv"), "--no-actions",
                   now=h.NOW, start=start) == 0

    def evening_view():
        # one load per state for all twelve orders: every file but the new key's is asserted untouched after each
        # step, and the new key's file is the same vendor answer in every order, so equal states read equal stores
        key = ("SKYD" in state["engine"].spells, f"symbol={NEW_KEY}.parquet" in _files(store))
        if key not in views:
            views[key] = evening(root, state["engine"], monkeypatch)
        return views[key]

    before = _files(store)
    cols = set(evening_view().symbols)
    assert len(before) == 742 and f"symbol={OLD_KEY}.empty" in before
    for step in order:
        if step == "merge":
            state["checkout"] = new_membership()
            if rebuild:
                assert hist.build(state["checkout"], universe) == 0
        elif step == "runner_fetch":
            as_checkout(state["checkout"])
            if "SKYD" in state["checkout"].spells:
                assert run(root.parent, "--key", NEW_KEY, "--retry-holes", "--no-actions", "--per-min", "40",
                           now=h.NOW, start=start) == 0
            else:  # the runner's checkout before the merge: the key is not one the membership names
                n = len(fake.requests)
                with pytest.raises(SystemExit, match="not a key of the point-in-time universe"):
                    run(root.parent, "--key", NEW_KEY, "--retry-holes", "--no-actions", now=h.NOW, start=start)
                assert len(fake.requests) == n
        else:
            state["engine"] = new_membership()
        night()
        after = _files(store)
        assert {f: after.get(f) for f in before} == before, f"after {step}: an existing entry changed"
        assert set(after) - set(before) <= {f"symbol={NEW_KEY}.parquet"}
        before = after
        data = evening_view()
        assert data.dates[-1].astype(object) == h.LAST
        assert cols <= set(data.symbols), f"after {step}: the view lost {sorted(cols - set(data.symbols))}"
        cols = set(data.symbols)
        held_back = data.notes["no_key"]
        assert held_back == (["SKYD"] if "SKYD" in state["engine"].spells else ["PSKY"]) or held_back == []
        assert (held_back == []) == (NEW_KEY in data.symbols)
    # in step at the end, unless the list was never rebuilt and the runner asked before the merge: then the member
    # is still held back and named, and the next `fetch_sp500_history.py` (or --key job) fills it
    stuck = not rebuild and order.index("runner_fetch") < order.index("merge")
    assert evening_view().notes["no_key"] == (["SKYD"] if stuck else [])
    assert all(r[0].endswith("/SKYD/bars") for r in fake.requests)  # nothing but the new key was ever asked
