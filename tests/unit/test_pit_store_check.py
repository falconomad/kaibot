"""#812: the read-only pit store check (`scripts/check_pit_store.sh`): keys expected, matched, missing, the verdict."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from kaibot.engine import daily_report as dr
from kaibot.ingest import nyse_sessions
from kaibot.ingest import pit_store_check as psc
from kaibot.ingest import sp500_pit as pit
from kaibot.ingest.daily_bars import COMPLETE_AT

ROOT = Path(__file__).resolve().parents[2]
NY = ZoneInfo("America/New_York")
OUTSIDE = "P29"  # a current member outside the universe file: stored as SYMBOL@ASOF
KEY = f"{OUTSIDE}@2026-11-05"  # STORE_DAY - 7 days


def _store(tmp_path: Path, key: str | None) -> tuple[Path, list[str]]:
    """The committed fixture store, NYSE sessions only and stamped available at 20:15 ET (as fetch_daily writes it);
    OUTSIDE's file renamed to `key` (None: removed)."""
    shutil.copytree(dr.FIXTURE, tmp_path / "daily")
    meta = json.loads((dr.FIXTURE / "fixture.json").read_text())
    for sym in meta["symbols"]:
        f = tmp_path / "daily" / "bars" / f"symbol={sym}.parquet"
        t = pq.read_table(f)
        days = t.column("date").to_pylist()
        cal = set(nyse_sessions.sessions(min(days), max(days)))
        t = t.filter(pa.array([d in cal for d in days]))
        ts = [datetime.combine(d, COMPLETE_AT, NY).astimezone(UTC) for d in t.column("date").to_pylist()]
        pq.write_table(t.append_column("available_ts", pa.array(ts, pa.timestamp("s", tz="UTC"))), f)
    src = tmp_path / "daily" / "bars" / f"symbol={OUTSIDE}.parquet"
    if key is None:
        src.unlink()
    else:
        src.rename(src.with_name(f"symbol={key}.parquet"))
    listed = [s for s in meta["stocks"] if s != OUTSIDE]
    uni = tmp_path / "universe.yaml"
    uni.write_text(json.dumps({"sectors": {"XLK": listed}, "market": "SPY"}))
    return uni, meta["stocks"]


STOPPED = "P28"  # the fixture's delisting: its last NYSE session is 2024-01-12, the store's is 2024-02-23
LEFT = pit.Change(date(2024, 1, 16), (), (STOPPED,))  # ... and it left the index the day after its last bar


@pytest.fixture
def world(tmp_path, monkeypatch):
    def make(key, today=date(2026, 11, 27), stopped_left=True):
        """`stopped_left` False: the company whose bars stopped is still a member in the change log (#845)."""
        uni, stocks = _store(tmp_path, key)
        listed = [s for s in stocks if s != OUTSIDE]
        log = [pit.Change(date(2016, 1, 1), tuple(stocks)), *([LEFT] if stopped_left else [])]
        ms = pit.Membership(log, {}, listed, today)
        monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
        return uni, ms
    return make


def test_ok_when_the_store_holds_every_key(world, tmp_path):
    uni, ms = world(KEY)
    assert ms.keys(OUTSIDE) == [KEY]
    rep = psc.check(tmp_path, uni)
    assert rep["companies_expected"] == rep["companies_matched"] == 30 and rep["keys_expected"] == 32
    # the fixture store has no sector ETF: XLK is reported, the live view loads without it
    assert rep["keys_matched"] == 31 and rep["missing_plain"] == ["XLK"]
    assert not rep["missing_current"] and rep["mismatch"] is None
    live = rep["live"]
    assert "error" not in live and live["stocks"] == 30 and live["tradable"] > 0
    # audit 3, E-1: the member the store holds under a key is not tradable yet (the venue knows no such asset): it
    # is counted apart, never among the stocks the live path would trade (29 before, with the key among them)
    assert live["members"] == 29 and live["tradable"] == 28 and live["not_tradable"] == [KEY]
    assert live["no_bar"] == []  # the company whose bars stopped left the index with them
    assert rep["last_session"] == "2024-02-23" and rep["stale_current"] == []
    assert rep["ok"] and rep["verdict"] == ("OK: live path would trade 28 stocks; 1 member not tradable yet: "
                                           "store key not mapped")
    text = psc.render(rep).splitlines()
    assert text[-1] == rep["verdict"]
    assert f"  1 member not tradable yet: store key not mapped ({KEY})" in text
    assert not any("with no bar of" in ln or "without a bar of" in ln for ln in text)


def test_fail_when_a_current_member_s_key_has_no_bar_of_the_last_session(world, tmp_path):
    """#845 (audit 3, D-3): a company the change log still calls a member whose bars stopped (a ticker the vendor
    retired, a refresh that missed the key) is not tradable that evening. The check names it with its key and last
    bar and fails; before, it was a line under an OK verdict at best."""
    uni, _ = world(KEY, stopped_left=False)
    rep = psc.check(tmp_path, uni)
    assert rep["stale_current"] == [{"company": STOPPED, "key": STOPPED, "last_bar": "2024-01-12"}]
    assert not rep["ok"] and rep["verdict"] == ("FAIL: live path would trade only 28 stocks — 1 current members have "
                                               "no bar of 2024-02-23 under the key the view reads")
    text = psc.render(rep).splitlines()
    assert text[-1] == rep["verdict"]
    assert "Current members without a bar of 2024-02-23 under the key the view reads: 1" in text
    assert f"  - {STOPPED}: key {STOPPED}, last bar 2024-01-12" in text
    assert rep["live"]["no_bar"] == [STOPPED]  # the live view's own count (audit 3, E-1) agrees
    w = psc.engine_warning(tmp_path, uni)
    assert isinstance(w, str) and w.startswith("WARNING: FAIL: live path would trade only 28 stocks") \
        and "FAILED" not in w


def test_ok_without_a_keyed_member_says_nothing_about_keys(world, tmp_path, monkeypatch):
    """Every member under its plain ticker (the universe file lists all 30): the verdict is the plain OK line."""
    uni, _ = world(KEY)
    (tmp_path / "daily" / "bars" / f"symbol={KEY}.parquet").rename(
        tmp_path / "daily" / "bars" / f"symbol={OUTSIDE}.parquet")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    uni.write_text(json.dumps({"sectors": {"XLK": stocks}, "market": "SPY"}))
    ms = pit.Membership([pit.Change(date(2016, 1, 1), tuple(stocks)), LEFT], {}, stocks, date(2026, 11, 27))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    rep = psc.check(tmp_path, uni)
    assert rep["live"]["not_tradable"] == [] and rep["live"]["tradable"] == 29
    assert rep["ok"] and rep["verdict"] == "OK: live path would trade 29 stocks"
    assert "not tradable yet" not in psc.render(rep)
    assert psc.engine_warning(tmp_path, uni)["not_tradable"] is None


def test_the_key_is_the_same_on_a_later_run_date(world, tmp_path):
    uni, _ = world(KEY, today=date(2027, 4, 1))
    assert psc.check(tmp_path, uni)["ok"]


def test_a_member_under_a_key_written_on_another_day_is_read(world, tmp_path):
    """#846 (audit 3, D-5): the #812 drift (a key under another as-of date) used to stop the live path, "missing
    keys", until the store was fetched again. The store names its keys: the key is the member's, and it is read."""
    drifted = f"{OUTSIDE}@2026-11-19"
    uni, ms = world(drifted)
    rep = psc.check(tmp_path, uni)
    assert rep["ok"] and rep["companies_matched"] == 30 and not rep["missing_current"] and rep["mismatch"] is None
    assert rep["live"]["not_tradable"] == [drifted] and "error" not in rep["live"]
    assert ms.keys(OUTSIDE) == [KEY]  # the proposal of a first fetch, for a membership without the store's keys
    assert ms.attach(["P00", drifted, "NOPE@2026-11-19"]).keys(OUTSIDE) == [drifted]  # the store's key wins
    assert ms.request(OUTSIDE) == (OUTSIDE, date(2026, 11, 19))  # and is what the next fetch asks again


def test_fail_when_a_current_member_has_no_key_at_all(world, tmp_path):
    uni, _ = world(None)
    rep = psc.check(tmp_path, uni)
    assert not rep["ok"] and rep["companies_matched"] == 29 and len(rep["missing_current"]) == 1
    assert rep["verdict"] == (f"FAIL: live path would trade only {rep['live']['tradable']} stocks — "
                              "1 current members have no key in the store")


def test_a_missing_member_whose_key_came_back_empty_is_said_to_be_a_hole(world, tmp_path):
    """The PSKY case (#844): the key was asked and the vendor had nothing usable for it."""
    from kaibot.ingest import daily_bars as db

    uni, ms = world(None)
    db._hole(tmp_path / "daily", db.Request(OUTSIDE, date(2026, 11, 5)), "asof_not_covered", date(2016, 1, 1),
             date(2026, 11, 27), datetime(2026, 11, 28, 3, 0, tzinfo=UTC))
    rep = psc.check(tmp_path, uni)
    assert rep["missing_current"] == [{"company": OUTSIDE, "expects": [KEY], "hole": [KEY]}] and not rep["ok"]
    assert f"  - {OUTSIDE}: its key {KEY} is a hole in the store (holes.csv says why; --retry-holes asks again, a " \
           "renamed ticker needs its row in ticker_map.csv)" in psc.render(rep)


def test_fail_without_a_store(tmp_path):
    rep = psc.check(tmp_path, ROOT / "config" / "universe_history.yaml")
    assert not rep["ok"] and rep["verdict"].startswith("FAIL: live path would stop (no orders) — no daily store")


def test_the_check_writes_nothing(world, tmp_path):
    uni, _ = world(KEY)
    before = sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
    psc.check(tmp_path, uni)
    assert sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*")) == before


def test_engine_warning_is_a_warning_never_a_failed_line(world, tmp_path):
    uni, _ = world(None)
    w = psc.engine_warning(tmp_path, uni)
    assert isinstance(w, str) and w.startswith("WARNING: FAIL: live path would trade only") and "FAILED" not in w


def test_engine_warning_summary_when_ok(world, tmp_path):
    uni, _ = world(KEY)
    w = psc.engine_warning(tmp_path, uni)
    assert isinstance(w, dict) and w["verdict"].startswith("OK:") and w["keys_matched"] == 31
    # audit 3, E-1: `--check`'s line for the members the live path holds back
    assert w["not_tradable"] == "1 member not tradable yet: store key not mapped" and "no_bar" not in w


def test_the_script_exits_1_on_fail_and_prints_the_verdict_last(world, tmp_path, capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pit_store

    uni, _ = world(None)
    assert check_pit_store.main(["--data", str(tmp_path), "--universe-file", str(uni)]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("FAIL: live path would trade only") and out[-1].endswith("have no key in the store")
    assert f"  - {OUTSIDE}: no key in the store; a first fetch asks {KEY}" in out
    assert out[0].endswith("--write-manifest writes it once, read-only towards the bars; #846)")
    wrapper = (ROOT / "scripts" / "check_pit_store.sh").read_text()
    assert "scripts/check_pit_store.py" in wrapper and "pip install" not in wrapper and "curl" not in wrapper


def test_844_the_key_count_is_printed_and_complete_fails_on_a_missing_key(world, tmp_path, capsys):
    """#844 (audit 3, D-2), done when "./scripts/check_pit_store.sh exits 0 with 726 of 726 keys". The plain verdict
    passes without the fixture's sector ETF (the live path loads without it); `--complete` does not, and says why."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pit_store

    uni, _ = world(KEY)
    args = ["--data", str(tmp_path), "--universe-file", str(uni)]
    assert check_pit_store.main(args) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("OK:")
    assert out[-2] == "Keys: 31 of 32 (incomplete: missing 0 current members, 0 former members, 1 ETF/SPY keys)"
    assert check_pit_store.main([*args, "--complete"]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-2].startswith("OK:") and out[-1].startswith("FAIL (--complete): Keys: 31 of 32 (incomplete")


def test_844_complete_passes_when_every_key_is_there(world, tmp_path, capsys):
    uni, _ = world(KEY)
    rep = psc.check(tmp_path, uni)
    rep = {**rep, "keys_matched": rep["keys_expected"], "missing_plain": []}
    assert psc.complete(rep) == (True, "Keys: 32 of 32 (complete)")


def test_844_complete_never_turns_a_fail_into_a_pass(world, tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pit_store

    uni, _ = world(None)
    assert check_pit_store.main(["--data", str(tmp_path), "--universe-file", str(uni), "--complete"]) == 1


# ------------------------------------------------------------------------------------------- #843: the universe guard


def test_843_every_run_prints_the_universe_guard_in_the_engine_s_numbers(world, tmp_path):
    """#843 (audit 3, T-1): one store check shows what the engine's `universe_incomplete` check computes before every
    buy (the heartbeat's multi_day.data_checks.universe), so a runner job can post it."""
    from kaibot.ingest import universe_guard as ug

    uni, _ = world(KEY)
    rep = psc.check(tmp_path, uni)
    g = rep["universe_guard"]
    assert {k: g[k] for k in ("companies", "current", "with_key", "missing")} == {
        "companies": 30, "current": 29, "with_key": 29, "missing": []}
    assert g["refusal"] is None and g == {**ug.store_coverage(tmp_path / "daily", uni), "refusal": None}
    text = psc.render(rep).splitlines()
    assert ("Universe guard (#843): 30 companies, 29 current members, 29 with a key, 0 missing; buys allowed"
            in text)
    assert rep["ok"]


def test_843_one_member_waiting_for_its_first_fetch_is_named_and_buys_stay_allowed(world, tmp_path):
    uni, _ = world(None)
    rep = psc.check(tmp_path, uni)
    assert rep["universe_guard"]["missing"] == [OUTSIDE] and rep["universe_guard"]["refusal"] is None
    assert (f"Universe guard (#843): 30 companies, 29 current members, 28 with a key, 1 missing ({OUTSIDE}); "
            "buys allowed") in psc.render(rep).splitlines()
    assert rep["verdict"].endswith("1 current members have no key in the store")  # the store check's own FAIL


def test_843_planted_bug_a_store_missing_more_members_than_the_guard_allows_fails_by_name(world, tmp_path):
    """The audit's planted bug B, at the fixture's size: more current members without a key than the guard lets wait
    (1 of 29). The check says the live path would block every buy, and names them; the exit code is 1."""
    uni, _ = world(None)
    gone = ["P03", "P11"]
    for s in gone:  # members outside the universe file (as every eighth key of the audit's bug) with no key
        (tmp_path / "daily" / "bars" / f"symbol={s}.parquet").unlink()
    cfg = json.loads(uni.read_text())
    uni.write_text(json.dumps({**cfg, "sectors": {"XLK": [s for s in cfg["sectors"]["XLK"] if s not in gone]}}))
    rep = psc.check(tmp_path, uni)
    g = rep["universe_guard"]
    assert g["missing"] == sorted([OUTSIDE, *gone]) and g["refusal"]
    assert not rep["ok"] and rep["verdict"].startswith(
        "FAIL: live path would block every buy — universe guard refuses: 3 of 29 current S&P 500 members have no key")
    for s in [OUTSIDE, *gone]:
        assert s in rep["verdict"]
    assert any(ln.startswith("Universe guard (#843): 30 companies, 29 current members, 26 with a key, 3 missing; "
                             "refuses every buy:") for ln in psc.render(rep).splitlines())


def test_843_a_guard_that_cannot_run_fails_closed(world, tmp_path, monkeypatch):
    from kaibot.ingest import universe_guard as ug

    uni, _ = world(KEY)

    def broken(*a, **k):
        raise ValueError("changes.csv cannot be read")

    monkeypatch.setattr(ug, "store_coverage", broken)
    rep = psc.check(tmp_path, uni)
    assert rep["universe_guard"] == {"error": "ValueError: changes.csv cannot be read"}
    assert not rep["ok"] and rep["verdict"] == ("FAIL: live path would block every buy — universe guard could not "
                                               "run: ValueError: changes.csv cannot be read")


# ------------------------------------------------------------------------- #846: the store names its keys (--manifest)


def test_846_manifest_fails_until_the_store_names_every_key_it_holds(world, tmp_path, capsys):
    """#846 (audit 3, D-5/D-6): `--manifest` passes only when keys.csv lists every key of the store, so the keys the
    engine reads are the store's own, never recomputed from a date."""
    from kaibot.ingest import daily_bars as db

    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pit_store

    uni, _ = world(KEY)
    args = ["--data", str(tmp_path), "--universe-file", str(uni)]
    assert check_pit_store.main(args) == 0  # the plain verdict does not ask for a manifest
    capsys.readouterr()
    assert check_pit_store.main([*args, "--manifest"]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("FAIL (--manifest): Manifest: the store has no keys.csv yet")
    assert "it has no manifest yet" in out[0]

    info = db.write_manifest(tmp_path / "daily", datetime(2026, 12, 4, 3, 0, tzinfo=UTC))
    assert check_pit_store.main([*args, "--manifest"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1] == f"Manifest: keys.csv lists all {info['rows']} keys of the store"
    assert out[0].endswith(f"(keys named by the store's manifest keys.csv, {info['rows']} rows; #846)")

    # a key written after the manifest (a file the manifest does not list yet): named, and --manifest fails
    bars = tmp_path / "daily" / "bars"
    shutil.copy(bars / "symbol=P00.parquet", bars / "symbol=NEW@2026-11-05.parquet")
    assert check_pit_store.main([*args, "--manifest"]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1] == (f"FAIL (--manifest): Manifest: keys.csv lists {info['rows']} keys, 1 keys of the store are "
                       "not in it yet (the next download, or --write-manifest, adds them)")


def test_846_manifest_never_turns_a_fail_into_a_pass(world, tmp_path):
    from kaibot.ingest import daily_bars as db

    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pit_store

    uni, _ = world(None)
    db.write_manifest(tmp_path / "daily", datetime(2026, 12, 4, 3, 0, tzinfo=UTC))
    assert check_pit_store.main(["--data", str(tmp_path), "--universe-file", str(uni), "--manifest"]) == 1
