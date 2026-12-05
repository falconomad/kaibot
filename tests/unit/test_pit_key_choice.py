"""#845 (audit 3, finding D-3): a company's bars are read from the key that reaches the days the view needs.

BNY, MRSH and VMRK were read through the plain keys BK, MMC and EQR, tickers the vendor retired in 2026: no bar of
the session, never bought, and nothing said so. `Membership.choose_key` now looks at the stored bars; the store
check fails on any current member whose chosen key lacks the last session. A view that ends while the retired key
was alive reads what it read before, so no research window on record changes."""

from __future__ import annotations

from datetime import date, timedelta

import pit_store_helpers as h
import pytest
import yaml

from kaibot.ingest import pit_store_check as psc
from kaibot.ingest import sp500_pit as pit

D = date
TODAY = D(2026, 11, 27)
BK_ENDS, MMC_ENDS, EQR_ENDS = D(2026, 5, 20), D(2026, 1, 13), D(2026, 8, 17)  # the last bars of the retired tickers

# ---------------------------------------------------------------- the rule, on a toy membership

LOG = [pit.Change(D(2016, 1, 1), ("BK", "AAL", "WBD", "ZZZ")),
       pit.Change(D(2024, 9, 23), (), ("AAL",)),          # left the index, still trades
       pit.Change(D(2026, 5, 21), ("BNY",), ("BK",)),     # a ticker change
       pit.Change(D(2026, 10, 6), (), ("WBD",))]          # acquired: both of its keys stop on 5 Oct
ALIASES = {"BK": [pit.Alias("BK", BK_ENDS, "BNY")]}
UNI = ["BK", "AAL", "WBD", "ZZZ"]  # the universe file still lists the retired ticker


@pytest.fixture(scope="module", autouse=True)
def _narrow_universe():
    """These tests read the narrow live view (`multi_day.live_universe: tickers`, #824/#845); the committed profile
    may name the full index (#849), whose view and check are tested in test_wide_universe_849.py."""
    from kaibot.risk import profiles

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(profiles, "live_universe", lambda path=None: "tickers")
        yield


def toy(today=TODAY) -> pit.Membership:
    return pit.Membership(LOG, ALIASES, UNI, today)


def test_the_acceptance_case_bk_ending_in_may_bny_dated_key_ending_today():
    m = toy()
    assert m.keys("BNY") == ["BK", "BNY@2026-11-05"]
    last = {"BK": BK_ENDS, "BNY@2026-11-05": TODAY}
    cols = ["BK", "BNY@2026-11-05"]
    assert m.choose_key("BNY", cols) == "BK"  # the preference order alone: the dead file (main before #845)
    assert m.choose_key("BNY", cols, last.get) == "BNY@2026-11-05"
    assert m.choose_key("BNY", cols, last.get, end=TODAY) == "BNY@2026-11-05"
    assert m.key_map(cols, last_bar=last.get, end=TODAY) == {"BNY": 1}
    assert m.key_map(cols) == {"BNY": 0}


@pytest.mark.parametrize("end, key", [
    (D(2024, 12, 31), "BK"),            # every research window on record: the retired key was alive, nothing moves
    (BK_ENDS, "BK"),                    # its last day
    (BK_ENDS + timedelta(days=pit.KEY_DEAD_DAYS), "BK"),       # holidays and a missed night are no death
    (BK_ENDS + timedelta(days=pit.KEY_DEAD_DAYS + 1), "BNY@2026-11-05"),
    (D(2026, 6, 30), "BNY@2026-11-05"),  # a run that reaches past the rename no longer closes the holding at -30%
    (TODAY, "BNY@2026-11-05"),
])
def test_a_view_reads_the_key_that_reaches_its_end(end, key):
    last = {"BK": BK_ENDS, "BNY@2026-11-05": TODAY}
    assert toy().choose_key("BNY", list(last), last.get, end) == key


@pytest.mark.parametrize("plain, dated", [(TODAY, TODAY - timedelta(days=1)), (TODAY - timedelta(days=1), TODAY),
                                          (TODAY - timedelta(days=4), TODAY), (TODAY, TODAY - timedelta(days=9))])
def test_keys_a_night_apart_never_swap(plain, dated):
    """A refresh that reached one key of a company and not yet the other (or a long weekend) is not a rename: the
    company stays in its column, or a held name would leave the view for an evening."""
    m = pit.Membership(LOG, {}, ["BNY"], TODAY)
    last = {"BNY": plain, "BNY@2026-11-05": dated}
    assert m.keys("BNY") == ["BNY", "BNY@2026-11-05"]
    assert m.choose_key("BNY", list(last), last.get, TODAY) == "BNY"


def test_a_company_that_left_the_index_keeps_its_key():
    m = toy()
    # still trading: the plain key is refreshed nightly, the dated key (asked inside its last spell) may be old
    last = {"AAL": TODAY, "AAL@2024-09-15": D(2025, 3, 3)}
    assert m.keys("AAL") == ["AAL", "AAL@2024-09-15"]
    assert m.choose_key("AAL", list(last), last.get, TODAY) == "AAL"
    assert m.choose_key("AAL", list(last), {**last, "AAL": D(2025, 3, 3), "AAL@2024-09-15": TODAY}.get) == "AAL"
    # delisted: both stop on its last day
    last = {"WBD": D(2026, 10, 5), "WBD@2026-09-28": D(2026, 10, 5)}
    assert m.choose_key("WBD", list(last), last.get, TODAY) == "WBD"


def test_a_key_without_bars_gives_way_and_one_key_is_never_second_guessed():
    m = toy()
    cols = ["BK", "BNY@2026-11-05", "ZZZ"]
    assert m.choose_key("BNY", cols, {"BNY@2026-11-05": TODAY}.get, TODAY) == "BNY@2026-11-05"  # BK: no file
    assert m.choose_key("BNY", cols, {"BK": BK_ENDS}.get, TODAY) == "BK"  # the only one with bars, dead or not
    assert m.choose_key("BNY", cols, {}.get, TODAY) == "BK"  # none has bars: the preference order, as before
    assert m.choose_key("ZZZ", cols, {}.get, TODAY) == "ZZZ" and m.choose_key("ZZZ", ["BK"]) is None
    calls = []
    assert m.choose_key("ZZZ", cols, lambda k: calls.append(k), TODAY) == "ZZZ" and calls == []  # nothing is read


def test_key_map_reads_a_key_under_another_date_and_strict_names_a_member_without_one():
    m = toy()
    last = {"BK": BK_ENDS, "AAL@2024-09-01": TODAY}
    # #846: the store's key of a company is its key whatever as-of date a first fetch would propose
    assert m.key_map(["BK", "AAL@2024-09-01"], last_bar=last.get, end=TODAY) == {"BNY": 0, "AAL": 1}
    with pytest.raises(pit.KeyMismatchError, match=r"ZZZ \(a first fetch asks ZZZ or ZZZ@2026-11-05\)"):
        m.key_map(["BK", "AAL"], strict=True, last_bar=last.get, end=TODAY)


def test_store_last_bar_reads_the_footer_or_the_dates(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    store = h.build_store(tmp_path, {"BK": BK_ENDS, "BNY@2026-11-05": None})
    (store / "bars").joinpath("symbol=RAW.parquet").unlink(missing_ok=True)
    pq.write_table(pa.table({"date": pa.array([D(2026, 1, 2), D(2026, 1, 5)], pa.date32())}),
                   store / "bars" / "symbol=RAW.parquet")  # a file the fetch did not write: no footer
    (store / "bars" / "symbol=BAD.parquet").write_bytes(b"not parquet")
    last = pit.store_last_bar(store)
    assert last("BK") == BK_ENDS and last("BNY@2026-11-05") == h.LAST
    assert last("RAW") == D(2026, 1, 5) and last("NOFILE") is None and last("BAD") is None


def test_the_hole_log_reads_the_key_the_view_reads(tmp_path):
    """The retired key's early end was a false `ends_early` hole (and a -30% close in any run reaching 2026)."""
    m = toy()
    store = h.build_store(tmp_path, {"BK": BK_ENDS, "BNY@2026-11-05": None, "AAL": None, "WBD": D(2026, 10, 5),
                                     "ZZZ": None}, sessions=2800)
    rows = {r["company"]: r for r in pit.hole_log(m, store)}
    assert "BNY" not in rows and "AAL" not in rows and "WBD" not in rows and "ZZZ" not in rows


# ---------------------------------------------------------------- the committed universe on a store like the Mac's


@pytest.fixture(scope="module")
def mac(tmp_path_factory):
    """Every key the 12 Nov fetch wrote (by the committed membership), with invented bars to the last session, and
    the three retired tickers' files stopping where the vendor's stop."""
    root = tmp_path_factory.mktemp("mac")
    keys = dict.fromkeys(h.store_keys_as_fetched())
    keys.update({"BK": BK_ENDS, "MMC": MMC_ENDS, "EQR": EQR_ENDS})
    h.build_store(root, keys)
    return root


RENAMED = {"BNY": ("BK", "BNY@2026-11-05"), "MRSH": ("MMC", "MRSH@2026-11-05"), "VMRK": ("EQR", "VMRK@2026-11-05")}


def _cand(root) -> tuple[list[str], dict]:
    """The columns `daily_report.load_store` offers the key map (mode "pit")."""
    from kaibot.ingest.daily_store import DailyStore

    cfg = yaml.safe_load(h.UNIVERSE.read_text())
    stocks = [s for syms in cfg["sectors"].values() for s in syms]
    have = set(DailyStore(root / "daily").keys())
    return [*stocks, *sorted(have - set(stocks) - set(cfg["sectors"]) - {cfg["market"]})], cfg


def test_the_live_view_reads_the_three_renamed_members_from_their_live_keys(mac):
    m = pit.Membership.load(today=h.LAST)
    cand, _ = _cand(mac)
    last = pit.store_last_bar(mac / "daily")
    assert {c: m.keys(c) for c in RENAMED} == {c: list(v) for c, v in RENAMED.items()}
    before, after = m.key_map(cand), m.key_map(cand, last_bar=last, end=h.LAST)
    assert {c: cand[before[c]] for c in RENAMED} == {c: v[0] for c, v in RENAMED.items()}  # main: the dead files
    assert {c: cand[after[c]] for c in RENAMED} == {c: v[1] for c, v in RENAMED.items()}
    moved = {c for c in m.spells if before.get(c) != after.get(c)}
    assert moved == set(RENAMED) and len(after) == len(before) == len(m.spells)  # nobody else moves, nobody is lost


@pytest.mark.parametrize("end", [D(2024, 12, 31), D(2025, 12, 31), MMC_ENDS])
def test_no_research_window_on_record_reads_another_key(mac, end):
    """Every result on record ends on 2024-12-31. Until the first of the three tickers was retired (13 Jan 2026) the
    key map of a view is, company by company, the one main returns."""
    m = pit.Membership.load(today=h.LAST)
    cand, _ = _cand(mac)
    assert m.key_map(cand, last_bar=pit.store_last_bar(mac / "daily"), end=end) == m.key_map(cand)


def test_the_store_check_fails_on_the_old_choice_and_passes_on_the_new_one(mac, monkeypatch):
    """The planted bug is main's choice (the first preferred key present). The check, as it is now, names the three
    members read through a dead file and fails; with the choice by the stored bars nobody is stale."""
    m = pit.Membership.load(today=h.LAST)
    cand, cfg = _cand(mac)
    from kaibot.ingest.daily_store import DailyStore

    keys = DailyStore(mac / "daily").keys()
    last = pit.store_last_bar(mac / "daily")
    rep = psc.key_report(m, keys, cfg, last)
    assert rep["last_session"] == str(h.LAST) and rep["stale_current"] == [] and not rep["missing_current"]

    def first_present(self, company, present, last_bar=None, end=None, named=None):
        return next((k for k in self.keys(company) if k in present), None)

    monkeypatch.setattr(pit.Membership, "choose_key", first_present)
    rep = psc.key_report(m, keys, cfg, last)
    assert rep["stale_current"] == [{"company": "BNY", "key": "BK", "last_bar": str(BK_ENDS)},
                                    {"company": "MRSH", "key": "MMC", "last_bar": str(MMC_ENDS)},
                                    {"company": "VMRK", "key": "EQR", "last_bar": str(EQR_ENDS)}]
    ok, verdict = psc.verdict({**rep, "live": {"tradable": 497}})
    assert not ok and verdict == ("FAIL: live path would trade only 497 stocks — 3 current members have no bar of "
                                  f"{h.LAST} under the key the view reads")


def test_the_whole_check_on_the_mac_like_store(mac):
    """The live loader itself (StoreLoader, the integrity gate, the committed membership): the three members are
    columns with a bar of the last session, named by their dated keys (not tradable until those are mapped to
    tickers, audit 3 E-1, and said so), and the check is green."""
    rep = psc.check(mac, h.UNIVERSE, now=h.NOW)
    live = rep["live"]
    assert "error" not in live, live
    assert rep["stale_current"] == [] and live["no_bar"] == [] and live["members"] == 500
    assert {v[1] for v in RENAMED.values()} <= set(live["not_tradable"])
    assert not {v[0] for v in RENAMED.values()} & set(live["not_tradable"])
    assert rep["ok"] and rep["verdict"].startswith("OK: live path would trade ")


def test_845_one_store_check_shows_which_key_each_renamed_member_is_read_from(mac):
    """#845's production check in one run (a runner job posts it): BNY, MRSH and VMRK are listed as read from their
    dated keys, each with its last bar, and the retired tickers BK, MMC and EQR with theirs."""
    rep = psc.check(mac, h.UNIVERSE, now=h.NOW)
    two = {r["company"]: r for r in rep["two_keys"]}
    assert set(RENAMED) <= set(two)
    for c, (plain, dated) in RENAMED.items():
        assert two[c]["key"] == dated and two[c]["last_bar"] == str(h.LAST)
        assert {"key": plain, "last_bar": str({"BK": BK_ENDS, "MMC": MMC_ENDS, "EQR": EQR_ENDS}[plain])} \
            in two[c]["others"]
    text = psc.render(rep).splitlines()
    assert any(ln.startswith("Current members with more than one key in the store: ") for ln in text)
    assert f"  - BNY: reads BNY@2026-11-05 (last bar {h.LAST}), not BK (last bar {BK_ENDS})" in text
    assert not any("without a bar of" in ln for ln in text) and rep["ok"]


def test_845_a_member_read_through_a_dead_file_is_listed_and_fails(mac, monkeypatch):
    """The planted bug (main's choice before #845, the first preferred key present): the list says BNY reads BK,
    and the check fails on the stale key."""
    def first_present(self, company, present, last_bar=None, end=None, named=None):
        return next((k for k in self.keys(company) if k in present), None)

    monkeypatch.setattr(pit.Membership, "choose_key", first_present)
    rep = psc.check(mac, h.UNIVERSE, now=h.NOW)
    two = {r["company"]: r for r in rep["two_keys"]}
    assert two["BNY"]["key"] == "BK" and two["BNY"]["last_bar"] == str(BK_ENDS)
    assert not rep["ok"]


# ---------------------------------------------------------------- the new code on the store the Mac holds today


@pytest.fixture(scope="module")
def old_store(tmp_path_factory):
    """The Mac's store as it is before #845 reaches it: the 12 Nov fetch's keys (by the membership before #844, so
    PSKY@2026-11-05 is the 27 Nov job's hole marker and SKYD@2026-11-05 is not fetched yet), the three retired
    tickers' plain files stopping where the vendor's stop, and their dated keys reaching the last session."""
    from test_pit_rename_states import OLD_KEY, PSKY_ENDS, old_membership

    from kaibot.ingest import daily_bars as db

    root = tmp_path_factory.mktemp("old_store_845")
    keys = dict.fromkeys(k for k in h.store_keys_as_fetched(old_membership()) if k != OLD_KEY)
    keys.update({"BK": BK_ENDS, "MMC": MMC_ENDS, "EQR": EQR_ENDS})
    store = h.build_store(root, keys)
    db._hole(store, db.Request("PSKY", D(2026, 11, 5)), "asof_not_covered", db.START, h.LAST, h.NOW,
             first="2025-08-07", last=str(PSKY_ENDS))
    db.write_holes(store)
    return root


def test_the_new_code_on_the_old_store_loads_decides_and_reads_the_renamed_members_from_their_live_keys(
        old_store, monkeypatch):
    """#845 released onto the store as it is (main's membership with SKYD, the SKYD key not fetched yet): the
    real live loader loads the evening, every rule decides, BNY, MRSH and VMRK are columns read from their dated
    keys with a bar of the session (held out of trading until those keys are mapped to tickers, E-1), and SKYD is
    held back and named. Nothing stops the evening."""
    from test_pit_rename_states import evening, new_membership

    data = evening(old_store, new_membership(), monkeypatch)
    assert data.dates[-1].astype(object) == h.LAST and data.notes["no_key"] == ["SKYD"]
    for plain, dated in RENAMED.values():
        assert dated in data.symbols and plain not in data.symbols  # one column per company: the live key
        assert data.raw_c[-1, data.col(dated)] == data.raw_c[-1, data.col(dated)]  # a bar of the last session
    assert set(data.notes["live_universe"]["not_mapped"]) >= {v[1] for v in RENAMED.values()}
    m = new_membership()
    cand, _ = _cand(old_store)
    km = m.key_map(cand, last_bar=pit.store_last_bar(old_store / "daily"), end=h.LAST)
    assert {c: cand[km[c]] for c in RENAMED} == {c: v[1] for c, v in RENAMED.items()}


def test_the_store_check_on_the_old_store_names_only_the_member_without_a_key(old_store):
    """Before the SKYD key job has run, the check names SKYD as the one current member without a key (#844's
    job fills it) and no member as stale: the three renamed ones are read through their live keys."""
    rep = psc.check(old_store, h.UNIVERSE, now=h.NOW)
    assert "error" not in rep["live"], rep["live"]
    assert rep["stale_current"] == [] and [r["company"] for r in rep["missing_current"]] == ["SKYD"]
    assert not rep["ok"] and "1 current members have no key in the store" in rep["verdict"]
