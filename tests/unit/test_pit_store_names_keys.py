"""#846 (audit 3, findings D-5 and D-6): the store names its keys; nothing recomputes a key it holds.

Before: a member's SYMBOL@ASOF key was recomputed at every load from `sp500_pit.STORE_DAY` and from today's date.
A removal or a rename of a member changed the key the code expected, the store still held the old one, and
KeyMismatchError stopped every rule's decision until the store was fetched again by hand (a rename could not even be
fetched again); a row entered before its date made keys drift daily; a clock before the store day mismatched 225
keys. The auditor's probes B, C and E and the two D-6 probes are replayed here on the committed universe."""

from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pit_store_helpers as h
import pytest
import yaml
from daily_helpers import ROOT, START, FakeAlpaca, api, bars, load_script, run, sessions

from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit

D = date
CHANGE = D(2026, 12, 21)  # the next quarterly index change (announced about 4 Dec)
KEY = "ACGL@2026-11-05"  # a current member outside the universe file, as the Mac's store keys it


TODAY = D(2026, 11, 30)


def membership(extra_changes=(), extra_aliases=(), today=TODAY, store_day=pit.STORE_DAY) -> pit.Membership:
    """The committed membership as the Mac's store was fetched from it (its rows up to the store day; the real
    changes after it are `test_the_december_2026_changes_...` below) with rows planted after its last one (never
    written to the committed files)."""
    aliases = pit.read_ticker_map()
    for a in extra_aliases:
        aliases.setdefault(a.ticker, []).append(a)
    log = [ch for ch in pit.read_changes() if ch.date <= pit.STORE_DAY]
    return pit.Membership([*log, *extra_changes], aliases, pit.read_universe(), today, store_day)


@pytest.fixture(scope="module")
def mac_keys() -> list[str]:
    """The keys the Mac's store holds: written by the fetch of 12 Nov 2026 from the committed membership."""
    return h.store_keys_as_fetched()


def cand(keys) -> list[str]:
    """The columns `daily_report.load_store` offers the key map (mode "pit")."""
    cfg = yaml.safe_load(h.UNIVERSE.read_text())
    stocks = [s for syms in cfg["sectors"].values() for s in syms]
    return [*stocks, *sorted(set(keys) - set(stocks) - set(cfg["sectors"]) - {cfg["market"]})]


def columns_of(m: pit.Membership, keys) -> dict[str, str]:
    c = cand(keys)
    return {company: c[j] for company, j in m.key_map(c, strict=True).items()}


# ---------------------------------------------------------------- a first fetch proposes main's keys, on any day


def test_the_proposal_of_a_first_fetch_is_the_key_the_macs_store_holds():
    """So a store built from nothing (another machine) gets the Mac's keys, and the runner's queued key jobs stay
    valid. The old rule, written out: as of 7 days before the last membership day, or before the store day."""
    m = membership(today=pit.STORE_DAY)
    for c, sps in m.spells.items():
        sp = sps[-1]
        last = sp.last_day or pit.STORE_DAY
        assert m.proposal(c) == (sp.tickers[-1], max(sp.start, pit.START, last - timedelta(days=7))), c
    assert len(m.former_members()) == 442 and len(m.spells) == 714


@pytest.mark.parametrize("today", [D(2026, 11, 5), D(2026, 11, 12), D(2026, 11, 13), D(2026, 12, 25), D(2027, 3, 1),
                                   D(2030, 1, 1)])
def test_no_run_date_changes_a_key(mac_keys, today):
    """D-6: `today` before the store day (a wrong clock, a replay "as of" an earlier day) used to mismatch 225 keys,
    and #812 was the same drift after it. Keys do not read today's date at all."""
    base, m = membership(today=pit.STORE_DAY), membership(today=today)
    assert m.former_members() == base.former_members()
    assert {c: m.keys(c) for c in m.spells} == {c: base.keys(c) for c in base.spells}
    assert columns_of(m, mac_keys) == columns_of(base, mac_keys) and len(columns_of(m, mac_keys)) == 714


def test_the_store_day_decides_no_key_the_store_holds(mac_keys):
    """Probe E: moving STORE_DAY used to mismatch 225 keys ("refetch after it")."""
    base = membership()
    moved = membership(store_day=D(2027, 2, 1))
    assert moved.proposal("ACGL") == ("ACGL", D(2027, 1, 25))  # only what a first fetch would ask moves
    assert columns_of(moved, mac_keys) == columns_of(base, mac_keys)
    moved.attach(mac_keys)
    assert moved.keys("ACGL") == [KEY] and moved.request("ACGL") == ("ACGL", D(2026, 11, 5))
    assert moved.former_members() == base.former_members()  # the next fetch asks the same 442 keys: no re-fetch


# ---------------------------------------------------------------- probes B and C: a removal, a rename


REMOVAL = pit.Change(CHANGE, (), ("ACGL",), "planted")
RENAME = (pit.Change(CHANGE, ("ACGX",), ("ACGL",), "planted"),
          pit.Alias("ACGL", CHANGE - timedelta(days=1), "ACGX", "rename", "planted"))


@pytest.mark.parametrize("today", [CHANGE - timedelta(days=20), CHANGE - timedelta(days=1), CHANGE,
                                   CHANGE + timedelta(days=20)])
def test_probe_b_a_removed_member_keeps_its_key_and_only_its_spell_closes(mac_keys, today):
    base = membership()
    m = membership([REMOVAL], today=today)
    cols = columns_of(m, mac_keys)  # no KeyMismatchError (main: "expects ACGL@2026-12-13, the columns hold ...")
    assert cols == columns_of(base, mac_keys) and cols["ACGL"] == KEY
    m.attach(mac_keys)
    assert m.keys("ACGL") == [KEY] and m.request("ACGL") == ("ACGL", D(2026, 11, 5))
    assert m.former_members() == base.former_members()  # and no re-fetch: the fetch list is the same
    gone = today >= CHANGE
    assert ("ACGL" in m.current()) is (not gone) and [ch.date for ch in m.pending] == ([] if gone else [CHANGE])
    days = [CHANGE - timedelta(days=3), CHANGE]
    mask = m.mask(days, cand(mac_keys))[:, cand(mac_keys).index(KEY)].tolist()
    assert mask == ([True, False] if gone else [True, True])  # (before its date the row changes nothing at all)


@pytest.mark.parametrize("today", [CHANGE - timedelta(days=20), CHANGE, CHANGE + timedelta(days=20)])
def test_probe_c_a_renamed_member_keeps_its_key(mac_keys, today):
    base = membership()
    m = membership([RENAME[0]], [RENAME[1]], today=today)
    assert "ACGL" not in m.spells and len(m.spells) == 714
    assert m.spells["ACGX"][-1].tickers == (("ACGL", "ACGX") if today >= CHANGE else ("ACGL",))
    cols = columns_of(m, mac_keys)  # main: "ACGX: expects ACGX@2026-11-05, the columns hold ACGL@2026-11-05"
    assert cols["ACGX"] == KEY and {c: k for c, k in cols.items() if c != "ACGX"} == \
        {c: k for c, k in columns_of(base, mac_keys).items() if c != "ACGL"}
    m.attach(mac_keys)
    assert m.keys("ACGX") == [KEY] and m.request("ACGX") == ("ACGL", D(2026, 11, 5))
    assert m.former_members() == base.former_members()  # asked again under the key it has: no new key, no hole
    assert "ACGX" in m.current()


def test_a_row_entered_before_its_date_changes_nothing_until_that_date(mac_keys):
    """D-6's probe: a removal and an addition dated 21 Dec, committed on 5 Dec. Main: the removed member's key was
    ACGL@2026-12-05, then @2026-12-06, ... (a new full-history key every night, KeyMismatchError every evening) and
    the added one's key was NEWCO@<today>."""
    row = pit.Change(CHANGE, ("NEWCO",), ("ACGL",), "planted")
    base = membership()
    seen = {}
    for today in (CHANGE - timedelta(days=20), CHANGE - timedelta(days=16), CHANGE - timedelta(days=1), CHANGE,
                  CHANGE + timedelta(days=20)):
        m = membership([row], today=today).attach(mac_keys)
        seen[today] = (m.keys("ACGL"), m.keys("NEWCO") if "NEWCO" in m.spells else None)
        columns_of_others = m.key_map(cand(mac_keys))  # not strict: NEWCO has no key yet from its date on
        assert len(columns_of_others) == 714
        if today < CHANGE:
            assert m.spells == base.spells and m.former_members() == base.former_members()
            assert [ch.date for ch in m.pending] == [CHANGE]
    assert {v[0][0] for v in seen.values()} == {KEY}
    assert [v[1] for v in seen.values()] == [None, None, None, ["NEWCO@2026-12-21"], ["NEWCO@2026-12-21"]]
    late = membership([row], today=CHANGE).attach(mac_keys)
    with pytest.raises(pit.KeyMismatchError, match=r"1 current S&P 500 members have no key in the daily store.*"
                                                   r"NEWCO \(a first fetch asks NEWCO@2026-12-21\)"):
        late.key_map(cand(mac_keys), strict=True)
    assert ("NEWCO", CHANGE) in late.former_members()  # the one new line of the fetch list, from its date


@pytest.mark.parametrize("today", [D(2026, 11, 30), D(2026, 12, 7), D(2026, 12, 21), D(2027, 1, 5)])
def test_the_december_2026_changes_keep_every_stored_key_and_add_one_line_per_addition(mac_keys, today):
    """The committed rows of 2 Dec (SN for AES), 4 Dec (RKT for TECH) and 21 Dec 2026 (LNG and ROIV for ARE and MOS),
    entered on 7 Dec: the removed members keep the store's keys, every column of the store stays its company's, and
    the fetch list gains only the additions in force (and MOS, a departed universe-file name, its dated second
    chance), each from its date."""
    base = membership(today=pit.STORE_DAY).attach(mac_keys)
    m = pit.Membership.load(today=today).attach(mac_keys)
    assert m.key_map(cand(mac_keys)) == base.key_map(cand(mac_keys), strict=True)
    assert {c: m.keys(c) for c in ("AES", "TECH", "ARE")} == {c: [f"{c}@2026-11-05"] for c in ("AES", "TECH", "ARE")}
    new = {("SN", D(2026, 12, 2)), ("RKT", D(2026, 12, 4)), ("LNG", D(2026, 12, 21)), ("ROIV", D(2026, 12, 21)),
           ("MOS", D(2026, 12, 13))}
    want = {k for k in new if k[0] in m.spells and (k[0] != "MOS" or today >= CHANGE)}
    assert set(m.former_members()) - set(base.former_members()) == want
    assert set(base.former_members()) <= set(m.former_members()) and len(m.current()) == 500


def test_a_renamed_member_whose_ticker_changed_after_the_store_day_is_asked_as_of_its_new_ticker():
    """A first fetch of a current member asks its last ticker as of a date on which it had that ticker."""
    m = membership([RENAME[0]], [RENAME[1]], today=CHANGE)
    assert m.spells["ACGX"][-1].since == CHANGE and m.proposal("ACGX") == ("ACGX", CHANGE)
    assert m.spells["AAPL"][-1].since == m.spells["AAPL"][-1].start and m.proposal("META")[1] == D(2026, 11, 5)


def test_a_log_with_no_row_in_force_is_refused():
    with pytest.raises(ValueError, match="no row of the change log is in force on 2015-06-01"):
        pit.Membership([pit.Change(D(2016, 1, 1), ("A",))], {}, [], D(2015, 6, 1))


# ---------------------------------------------------------------- which key denotes which company


def test_a_key_denotes_the_company_that_had_the_ticker_on_that_date():
    m = membership()
    assert m.company_of_key(KEY) == "ACGL" and m.company_of_key("AAPL") is None  # a plain key names nobody here
    assert m.company_of_key("DOW@2017-08-24") == "DOW#2017" and m.company_of_key("DOW@2026-11-05") == "DOW"
    assert m.company_of_key("DOW@2018-06-01") is None  # between the two companies: nobody's
    assert m.company_of_key("FB@2020-01-02") == "META" and m.company_of_key("BK@2026-01-02") == "BNY"
    assert m.company_of_key("NBIS@2026-11-05") is None and m.company_of_key("ACGL@soon") is None
    assert m.company_of_key("SIVB@2023-03-08") == "SIVB" and m.company_of_key("SIVB@2024-01-02") is None


def test_attach_takes_the_stores_keys_in_the_order_it_named_them():
    m = membership()
    m.attach(["AAPL", "ACGL@2026-11-19", KEY, "NBIS@2026-11-05", "ACGL@2026-11-19"])
    assert m.stored == {"ACGL": ["ACGL@2026-11-19", KEY]}  # the first named is the company's key
    assert m.keys("ACGL") == ["ACGL@2026-11-19", KEY] and m.request("ACGL") == ("ACGL", D(2026, 11, 19))
    assert m.keys("AAPL") == ["AAPL", "AAPL@2026-11-05"]  # a plain key first, the proposal while none is stored
    # a store read without its manifest names its companies all the same, the earlier as-of first
    plain = membership()
    assert plain.candidates("ACGL", {"ACGL@2026-11-19", KEY, "AAPL"}) == [KEY, "ACGL@2026-11-19"]
    last = {KEY: D(2026, 11, 12), "ACGL@2026-11-19": D(2026, 11, 27)}  # (#845: and the live one is read)
    assert plain.choose_key("ACGL", set(last), last.get, D(2026, 11, 27)) == "ACGL@2026-11-19"


# ---------------------------------------------------------------- the manifest


def test_the_manifest_lists_the_store_from_its_own_files_and_never_touches_a_bar_file(tmp_path):
    store = h.build_store(tmp_path, ["SPY", "AAPL", KEY, "DOW@2017-08-24"])
    hole = db.bars_path(store, "OLD@2019-03-25").with_suffix(".empty")
    db._hole(store, db.Request("OLD", D(2019, 3, 25)), "asof_not_covered", D(2016, 1, 1), h.LAST, h.NOW)
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (store / "bars").iterdir()}
    assert db.read_manifest(store) == [] and db.named_keys(store) == sorted(["SPY", "AAPL", KEY, "DOW@2017-08-24",
                                                                             "OLD@2019-03-25"])
    t0 = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    info = db.write_manifest(store, t0)
    assert info["rows"] == 5 and info["bars"] == 4 and info["holes"] == 1 and len(info["added"]) == 5
    rows = db.read_manifest(store)
    assert list(rows[0]) == db.MANIFEST_COLUMNS
    by = {r["key"]: r for r in rows}
    assert by[KEY] == {"key": KEY, "symbol": "ACGL", "asof": "2026-11-05", "status": "bars",
                       "first": by[KEY]["first"], "last": str(h.LAST), "rows": str(h.SESSIONS),
                       "written": "2026-11-30T09:00:00+00:00"}
    assert by["AAPL"]["asof"] == "" and by["OLD@2019-03-25"]["status"] == "hole" and hole.exists()
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (store / "bars").iterdir()} == before
    assert sorted(p.name for p in store.iterdir()) == ["bars", "corporate_actions.parquet", "keys.csv"]  # no .tmp

    # a later night: a new key is appended, a key keeps its place and its first-written time, a gone key leaves
    h.build_store(tmp_path, ["AAA@2020-01-02"])
    db.bars_path(store, "DOW@2017-08-24").unlink()
    info = db.write_manifest(store, t0 + timedelta(days=1))
    assert info["added"] == ["AAA@2020-01-02"] and info["removed"] == ["DOW@2017-08-24"]
    rows2 = db.read_manifest(store)
    assert [r["key"] for r in rows2] == [r["key"] for r in rows if r["key"] != "DOW@2017-08-24"] + ["AAA@2020-01-02"]
    assert {r["written"] for r in rows2[:-1]} == {"2026-11-30T09:00:00+00:00"}
    assert rows2[-1]["written"] == "2026-12-01T09:00:00+00:00"
    assert db.named_keys(store) == [r["key"] for r in rows2]
    h.build_store(tmp_path, ["ZZZ@2021-01-04"])  # written by a checkout that knows no manifest
    assert db.named_keys(store) == [*[r["key"] for r in rows2], "ZZZ@2021-01-04"]


def test_load_reads_the_manifest_and_a_store_without_one_is_read_from_its_files(tmp_path):
    store = h.build_store(tmp_path, ["SPY", "ACGL@2026-11-19"])
    db.write_manifest(store, h.NOW)
    h.build_store(tmp_path, [KEY])  # a second key of the company, written later: it sorts first, it is named second
    db.write_manifest(store, h.NOW + timedelta(days=1))
    for root in (tmp_path, store):  # the data root or the store itself
        assert pit.Membership.load(today=D(2026, 11, 30), store=root).keys("ACGL") == ["ACGL@2026-11-19", KEY]
    db.manifest_path(store).unlink()
    assert pit.Membership.load(today=D(2026, 11, 30), store=tmp_path).keys("ACGL") == [KEY, "ACGL@2026-11-19"]
    db.manifest_path(store).write_text("not,a,manifest\n1,2,3\n")  # unreadable as one: the files name the keys
    assert pit.Membership.load(today=D(2026, 11, 30), store=tmp_path).keys("ACGL") == [KEY, "ACGL@2026-11-19"]


# ---------------------------------------------------------------- the fetch writes it; the one-time command


DAYS = sessions(START)


@pytest.fixture
def alpaca(monkeypatch):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    fake.add("SPY", bars(DAYS, [600.0] * len(DAYS)))
    fake.add("ACGL", bars(DAYS, [90.0 + i * 0.01 for i in range(len(DAYS))]), asof="2026-11-05")
    fake.add("ACGL", bars(DAYS, [90.0 + i * 0.01 for i in range(len(DAYS))]), asof="2026-10-29")
    return fake


def test_every_download_writes_the_manifest_and_the_stores_key_is_the_only_key_of_its_company(tmp_path, alpaca):
    store = tmp_path / "data" / "daily"
    assert run(tmp_path, "--key", KEY, "--no-actions") == 0
    (row,) = db.read_manifest(store)
    assert row["key"] == KEY and row["status"] == "bars" and row["last"] == str(DAYS[-1])
    n = len(alpaca.requests)
    with pytest.raises(SystemExit) as e:  # a member's key never changes once written: no second key under another date
        run(tmp_path, "--key", "ACGL@2026-10-29")
    assert "not a key of the point-in-time universe" in str(e.value.code) and len(alpaca.requests) == n
    assert run(tmp_path, "--key", KEY, "--no-actions") == 0 and len(alpaca.requests) == n  # complete: nothing asked


def test_a_store_keyed_on_another_day_is_refreshed_under_its_own_key(tmp_path, alpaca):
    """The Mac's store if it had been fetched a week later: the key it holds is the one a --key job may ask."""
    store = tmp_path / "data" / "daily"
    # behind: the fetch has work to do. The file holds only sessions the fake Alpaca has too (from START): a stored
    # history longer than the answer would be a shorter answer, which #848 refuses (test_fetch_complete_848.py)
    behind = sum(d <= D(2026, 11, 6) for d in h.nyse_sessions.sessions(DAYS[0], D(2026, 11, 6)))
    h.build_store(tmp_path / "data", ["ACGL@2026-10-29"], last=D(2026, 11, 6), sessions=behind)
    assert "ACGL@2026-10-29" in load_script().pit_keys(store) and KEY not in load_script().pit_keys(store)
    assert KEY in load_script().pit_keys() and KEY in load_script().pit_keys(tmp_path / "nowhere")
    assert run(tmp_path, "--key", "ACGL@2026-10-29", "--no-actions") == 0
    assert [(s, q.get("asof")) for s, q in alpaca.bar_requests()][0] == ("ACGL", "2026-10-29")
    assert [r["key"] for r in db.read_manifest(store)] == ["ACGL@2026-10-29"]


def test_write_manifest_is_the_one_time_command_for_a_store_filled_before(tmp_path, alpaca, capsys):
    data = tmp_path / "data"
    store = h.build_store(data, ["SPY", "AAPL", KEY])
    before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in store.rglob("*") if p.is_file()}
    assert run(tmp_path, "--write-manifest") == 0
    out = capsys.readouterr().out
    assert "keys.csv: 3 keys (3 with bars, 0 holes); 3 new since the last manifest (0 rows before), 0 gone" in out
    assert "No bar file was changed." in out and alpaca.requests == []
    assert {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in store.rglob("*") if p.is_file()
            and p.name != "keys.csv"} == before
    assert [r["key"] for r in db.read_manifest(store)] == ["AAPL", KEY, "SPY"]
    first = db.manifest_path(store).read_text()
    assert run(tmp_path, "--write-manifest") == 0 and db.manifest_path(store).read_text() == first  # idempotent
    assert "0 new since the last manifest (3 rows before)" in capsys.readouterr().out
    assert run(tmp_path, "--status") == 0 and "Manifest (keys.csv): 3 keys listed\n" in capsys.readouterr().out


def test_write_manifest_needs_a_store_and_waits_for_a_running_fetch(tmp_path, alpaca, capsys):
    import fcntl

    assert run(tmp_path, "--write-manifest") == 1 and "nothing to list" in capsys.readouterr().out
    store = h.build_store(tmp_path / "data", ["SPY"])
    fd = os.open(tmp_path / "data" / "fetch_daily.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert load_script().main(["--data", str(tmp_path / "data"), "--write-manifest"], api=api()) == 1
    finally:
        os.close(fd)
    assert "Another daily fetch is running" in capsys.readouterr().out and not db.manifest_path(store).exists()
    wrapper = (ROOT / "scripts" / "fetch_daily.sh").read_text()
    assert "--write-manifest) exec .venv/bin/python scripts/fetch_daily.py --write-manifest ;;" in wrapper


# ---------------------------------------------------------------- the live view on the evening of a change


@pytest.fixture(scope="module")
def mac(tmp_path_factory, mac_keys):
    root = tmp_path_factory.mktemp("mac846")
    h.build_store(root, mac_keys)
    return root


def _live(mac, monkeypatch, changes=(), aliases=()):
    """The live loader's view of the store's last session with rows planted in the membership it loads, read on
    that session's evening (the loader's own clock is the wall clock: pinned here to the session). Returns the
    view and the `store` argument the loader gave `Membership.load`."""
    from kaibot.engine import live_daily

    asked = []

    def load(cls, *a, universe=pit.UNIVERSE, store=None, **k):
        asked.append(store)
        m = membership(changes, aliases, today=h.LAST)
        return m.attach(db.named_keys(store)) if store is not None else m

    monkeypatch.setattr(pit.Membership, "load", classmethod(load))
    return live_daily.StoreLoader(mac, h.UNIVERSE)(h.LAST, h.NOW), asked


def _members(data) -> tuple[int, list[str]]:
    """Index members at the view's last row, and the ones among them the live path names by a store key (audit 3,
    E-1: those are held back from trading, and listed)."""
    from kaibot.engine import live_daily

    uni = live_daily.universe_counts(data)
    return uni["members"], uni["not_mapped"]


def test_the_evening_of_a_deletion_still_decides_and_stops_ranking_the_removed_name(mac, monkeypatch):
    """Main (and #845): `DataNotReady: daily store unreadable: 1 S&P 500 members have no matching store key ...
    ACGL: expects ACGL@2026-11-20, the columns hold ACGL@2026-11-05`, so no rule decided, new sales included."""
    data, asked = _live(mac, monkeypatch)
    assert asked == [mac / "daily"]  # the loader reads the keys the store names
    members, keyed = _members(data)
    assert members == 500 and KEY in keyed
    data, _ = _live(mac, monkeypatch, [pit.Change(h.LAST, (), ("ACGL",), "planted")])
    assert data.dates[-1].astype(object) == h.LAST  # the view loads: the evening decides
    members, keyed = _members(data)
    assert members == 499 and KEY not in keyed  # and the removed company is no member of its last row
    assert KEY in data.symbols and not bool(data.ok[-1, data.col(KEY)])  # its column stays; never ranked or bought


def test_the_evening_of_a_rename_keeps_the_member_in_its_column(mac, monkeypatch):
    data, _ = _live(mac, monkeypatch, [pit.Change(h.LAST, ("ACGX",), ("ACGL",), "planted")],
                    [pit.Alias("ACGL", h.LAST - timedelta(days=1), "ACGX", "rename", "planted")])
    members, keyed = _members(data)
    assert members == 500 and KEY in keyed and "ACGX@2026-11-05" not in data.symbols


# ---------------------------------------------------------------- old and new side by side; the owner's command live


def test_the_new_engine_reads_a_store_without_a_manifest_exactly_as_one_with_it(mac, tmp_path, monkeypatch):
    """A store the old fetch filled (no keys.csv) is read by this release exactly as after the owner's one-time
    `--write-manifest`: nothing has to be downloaded or written first, and the command changes no view."""
    import shutil

    from kaibot.engine import live_daily

    root = tmp_path / "data"
    shutil.copytree(mac, root, copy_function=os.link)
    store = root / "daily"
    monkeypatch.setattr(pit.Membership, "load", classmethod(
        lambda cls, *a, store=None, **k: membership(today=h.LAST).attach(db.named_keys(store)) if store else
        membership(today=h.LAST)))
    assert not db.manifest_path(store).exists()
    old = live_daily.StoreLoader(root, h.UNIVERSE)(h.LAST, h.NOW)
    db.write_manifest(store, h.NOW)
    new = live_daily.StoreLoader(root, h.UNIVERSE)(h.LAST, h.NOW)
    assert list(new.symbols) == list(old.symbols) and len(new.stocks) == len(old.stocks) == 714
    for f in ("raw_c", "ok", "member"):
        assert np.array_equal(getattr(new, f), getattr(old, f), equal_nan=True), f


def test_an_older_release_finds_nothing_new_in_a_store_with_a_manifest(mac, tmp_path):
    """keys.csv sits beside bars/, never in it: every reader an older release has (the bar and hole globs, the
    store's key list, its status) sees the same store with or without it. (Run against main and #845's code too:
    see the pull request.)"""
    import shutil

    from kaibot.ingest.daily_store import DailyStore

    root = tmp_path / "data"
    shutil.copytree(mac, root, copy_function=os.link)
    store = root / "daily"
    before = (db.store_keys(store), db.hole_keys(store), DailyStore(store).keys(), db.store_status(store).keys)
    db.write_manifest(store, h.NOW)
    assert db.manifest_path(store).parent == store and not list((store / "bars").glob("*.csv"))
    assert (db.store_keys(store), db.hole_keys(store), DailyStore(store).keys(), db.store_status(store).keys) == before


def test_the_manifest_can_be_written_while_the_engine_reads_the_store(tmp_path):
    """The owner's one-time command may run while the engine loads its evening view: keys.csv is replaced in one
    step (a temporary file, then rename), so a reader sees the old list or the new one, never a part of it."""
    import threading

    keys = ["SPY", *[f"K{chr(65 + i // 26)}{chr(65 + i % 26)}@2020-01-02" for i in range(150)]]
    store = h.build_store(tmp_path, keys, sessions=5)
    db.write_manifest(store, h.NOW)
    stop, seen, errors = threading.Event(), set(), []

    def reader():
        while not stop.is_set():
            try:
                got = db.named_keys(store)
                seen.add(len(db.read_manifest(store)))
                if sorted(got) != sorted(keys):
                    errors.append(len(got))
            except Exception as e:  # noqa: BLE001 - any failure of a read is the finding
                errors.append(repr(e))

    t = threading.Thread(target=reader)
    t.start()
    try:
        for i in range(200):
            db.write_manifest(store, h.NOW + timedelta(seconds=i))
    finally:
        stop.set()
        t.join()
    assert errors == [] and seen == {len(keys)}


def test_the_night_fetch_list_asks_a_renamed_member_under_the_key_the_store_holds(mac_keys, monkeypatch, tmp_path):
    """#847's night list (`fetch_daily.py --pit-universe`, `pit_requests`) on a store #846 attaches: after the rename
    of 21 Dec the member is asked under the key it already has, never under a new proposal (a second key, a hole)."""
    (tmp_path / "daily").mkdir()
    real_changes, real_map = pit.read_changes, pit.read_ticker_map
    monkeypatch.setattr(pit, "read_changes", lambda *a, **k: [*real_changes(*a, **k), RENAME[0]])

    def ticker_map(*a, **k):
        m = real_map(*a, **k)
        m.setdefault(RENAME[1].ticker, []).append(RENAME[1])
        return m

    monkeypatch.setattr(pit, "read_ticker_map", ticker_map)
    monkeypatch.setattr(db, "named_keys", lambda root: list(mac_keys))
    fd = load_script()
    after = CHANGE + timedelta(days=20)
    attached = {r.key for r in fd.pit_requests(db.START, after, tmp_path)}
    proposed = {r.key for r in fd.pit_requests(db.START, after)}
    assert KEY in attached and not any(k.startswith("ACGX@") for k in attached)
    assert KEY not in proposed and any(k.startswith("ACGX@") for k in proposed)  # what the list asked before
