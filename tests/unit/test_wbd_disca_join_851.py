"""#851 (audit 3, D-8): WBD's DISCA years. Alpaca's WBD as of 2026-09-28 begins 2022-04-04 (when-issued), so the
store joins the bars of DISCA@2022-04-01 (Discovery, asked in DISCA's life) into WBD@2026-09-28 for the sessions up
to the rename (ticker_map.csv: DISCA until 2022-04-10, then WBD), as sp500/joins.csv lists it. Offline: the committed
membership, a synthetic store (pit_store_helpers) and fake Alpaca answers (daily_helpers)."""

from __future__ import annotations

import sys
from datetime import date

import pit_store_helpers as h
import pyarrow.parquet as pq
import pytest
from daily_helpers import ROOT, FakeAlpaca, api, bars, load_script

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions
from kaibot.ingest import sp500_pit as pit

sys.path.insert(0, str(ROOT / "scripts"))
import report_851_rows as rep  # noqa: E402
import research_runner as rr  # noqa: E402

D = date
TODAY = D(2026, 11, 30)
KEY, OLD = "WBD@2026-09-28", "DISCA@2022-04-01"
UNTIL = D(2022, 4, 10)
END_WBD = D(2026, 10, 5)


def n(first, last):
    return len(nyse_sessions.sessions(first, last))


def put(root, first, last, *keys):
    """Bar files of `keys` holding every NYSE session first..last (the helper's calendar ends at `last`)."""
    return h.build_store(root, dict.fromkeys(keys), last=last, sessions=n(first, last))


def split_store(root):
    """The store as the 9 Dec run left it (plain WBD from the rename, WBD@ from the when-issued days of 2022-04-04),
    plus DISCA@2022-04-01 (2016-01-04..2022-04-08) and a few other companies as controls."""
    put(root, D(2022, 4, 11), END_WBD, "WBD")
    put(root, D(2022, 4, 4), END_WBD, KEY)
    put(root, D(2016, 1, 4), D(2022, 4, 8), OLD)
    put(root, D(2018, 11, 12), D(2026, 5, 6), "CTRA")
    put(root, D(2016, 1, 4), D(2026, 5, 6), "CTRA@2026-04-29")
    put(root, D(2016, 1, 4), D(2026, 5, 20), "BK")
    return put(root, D(2016, 1, 4), h.LAST, "AAPL", "META", "BNY@2026-11-05", "SPY")


def dates(store, key):
    return pq.read_table(db.bars_path(store, key), columns=["date"]).column("date").to_pylist()


# ---------------------------------------------------------------- the committed join


def test_the_committed_join_is_wbds_rename_and_nothing_else():
    m = pit.Membership.load(today=TODAY)
    (j,) = m.joins()
    assert (j.company, j.key, j.old_key, j.until) == ("WBD", KEY, OLD, UNTIL)
    assert m.company_of_key(OLD) == "WBD" == m.company_of_key(KEY)
    assert m.ticker_on("WBD", UNTIL) == "DISCA" and m.ticker_on("WBD", D(2022, 4, 11)) == "WBD"
    assert OLD in load_script().pit_keys(), "fetch_daily.py --key accepts the old ticker's key"


@pytest.mark.parametrize("bad", [
    pit.Join("WBD", KEY, "DISCA@2022-04-01", D(2022, 4, 11)),  # not the rename's last day
    pit.Join("WBD", KEY, "DISCA@2022-05-02", UNTIL),  # asked after the rename: not DISCA's life
    pit.Join("WBD", "CTRA@2026-04-29", OLD, UNTIL),  # the key of another company
    pit.Join("ELV", "ELV@2026-11-05", OLD, UNTIL),  # DISCA was never ELV
    pit.Join("WBD", KEY, "DISCK@2022-04-01", UNTIL),  # DISCK has no rename row (second class)
])
def test_a_join_the_membership_does_not_back_is_refused(bad):
    with pytest.raises(ValueError, match="joins.csv"):
        pit.Membership.load(today=TODAY).joins([bad])


# ---------------------------------------------------------------- the store join


def test_the_join_gives_wbd_discoverys_years_point_in_time(tmp_path):
    store = split_store(tmp_path)
    before_new, before_old = pq.read_table(db.bars_path(store, KEY)), pq.read_table(db.bars_path(store, OLD))
    info = db.join_predecessor(store, KEY, OLD, UNTIL)
    assert info["written"] and info["first"] == "2016-01-04" and info["last"] == END_WBD.isoformat()
    t = pq.read_table(db.bars_path(store, KEY))
    ds = t.column("date").to_pylist()
    assert ds == sorted(set(ds)) and ds[0] == D(2016, 1, 4) and ds[-1] == END_WBD
    pre = [r for r in t.to_pylist() if r["date"] <= UNTIL]
    post = [r for r in t.to_pylist() if r["date"] > UNTIL]
    assert pre == before_old.to_pylist(), "DISCA's bars as stored, each with its own available_ts"
    assert post == [r for r in before_new.to_pylist() if r["date"] > UNTIL]
    assert D(2022, 4, 4) in ds and pre[-1]["date"] == D(2022, 4, 8) and post[0]["date"] == D(2022, 4, 11)
    meta = db.read_meta(db.bars_path(store, KEY))
    assert meta["joined"] == {"key": OLD, "until": "2022-04-10", "rows": len(pre)}
    assert meta["rows"] == t.num_rows and meta["first"] == "2016-01-04" and meta["symbol"] == "WBD"
    assert db.own_rows(meta) == len(post)
    assert pq.read_table(db.bars_path(store, OLD)).equals(before_old), "the old key is read, never written"
    mtime = db.bars_path(store, KEY).stat().st_mtime_ns
    again = db.join_predecessor(store, KEY, OLD, UNTIL)
    assert not again["written"] and again["rows"] == info["rows"]
    assert db.bars_path(store, KEY).stat().st_mtime_ns == mtime, "idempotent: not written again"


def test_without_both_keys_nothing_is_joined(tmp_path):
    store = put(tmp_path, D(2022, 4, 4), END_WBD, KEY)
    assert db.join_predecessor(store, KEY, OLD, UNTIL) is None
    assert dates(store, KEY)[0] == D(2022, 4, 4)


def test_after_the_join_wbd_reads_its_whole_history_and_no_other_key_changes(tmp_path):
    store = split_store(tmp_path)
    m = pit.Membership.load(today=TODAY, store=store)
    have = set(db.store_keys(store))
    before = m.choose_keys(have, pit.store_last_bar(store))
    assert before["WBD"] == "WBD"  # the plain key: WBD@ began a week earlier only
    late = [r for r in pit.hole_log(m, store, companies=["WBD"]) if r["kind"] == "starts_late"]
    assert late and late[0]["first_bar"] == "2022-04-11"
    db.join_predecessor(store, KEY, OLD, UNTIL)
    m = pit.Membership.load(today=TODAY, store=store)
    after = m.choose_keys(have, pit.store_last_bar(store))
    assert after["WBD"] == KEY
    assert {c: k for c, k in after.items() if c != "WBD"} == {c: k for c, k in before.items() if c != "WBD"}
    assert [r for r in pit.hole_log(m, store, companies=["WBD", "CTRA"]) if r["kind"] == "starts_late"] == []
    for end in (D(2019, 6, 28), D(2024, 12, 31), None):  # research windows and the newest view: one key
        assert m.choose_key("WBD", have, pit.store_last_bar(store), end) == KEY


def test_the_old_key_never_becomes_wbds_requested_key(tmp_path):
    """Without a manifest the keys are named in sorted order (DISCA@ before WBD@): the old key still goes last."""
    store = split_store(tmp_path)
    m = pit.Membership.load(today=TODAY, store=store)
    assert m.stored["WBD"] == [KEY, OLD] and m.request("WBD") == ("WBD", D(2026, 9, 28))
    assert m.keys("WBD") == ["WBD", KEY, OLD]


def test_the_report_passes_on_the_joined_store(tmp_path, capsys):
    store = split_store(tmp_path)
    db.join_predecessor(store, KEY, OLD, UNTIL)
    db.write_manifest(store, h.NOW)
    assert rep.holes(tmp_path / "universe" / "holes.csv", store)[0]
    out = "\n".join(rep.key_rows(store))
    assert f"WBD {KEY}: bars, bars 2016-01-04..2026-10-05" in out and f"WBD {OLD}: bars" in out


# ---------------------------------------------------------------- the fetch


@pytest.fixture
def alpaca(monkeypatch):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    disca = nyse_sessions.sessions(D(2016, 1, 4), D(2022, 4, 8))
    fake.add("DISCA", bars(disca, [25.0] * len(disca)), asof="2022-04-01")
    wbd = nyse_sessions.sessions(D(2022, 4, 4), END_WBD)
    fake.add("WBD", bars(wbd, [24.0] * len(wbd)), asof="2026-09-28")
    return fake


def test_the_key_job_fetches_disca_and_joins_it_into_wbd(tmp_path, alpaca, capsys):
    store = put(tmp_path / "data", D(2022, 4, 4), END_WBD, KEY)
    own = [r for r in pq.read_table(db.bars_path(store, KEY)).to_pylist() if r["date"] > UNTIL]
    rc = load_script().main(["--data", str(tmp_path / "data"), "--start", "2016-01-01", "--key", OLD,
                             "--retry-holes"], api=api(), now=h.NOW)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert [(s, q.get("asof")) for s, q in alpaca.bar_requests()] == [("DISCA", "2022-04-01")] * 2
    assert f"Joined (#851): {KEY} holds {OLD}'s" in out
    t = pq.read_table(db.bars_path(store, KEY)).to_pylist()
    assert t[0]["date"] == D(2016, 1, 4) and t[-1]["date"] == END_WBD
    assert {r["c"] for r in t if r["date"] <= UNTIL} == {25.0}, "DISCA's bars before the rename, WBD's when-issued not"
    assert [r for r in t if r["date"] > UNTIL] == own
    assert {r["key"] for r in db.read_manifest(store)} == {KEY, OLD}
    meta = db.read_meta(db.ref_path(store, KEY)) if db.ref_path(store, KEY).exists() else {}
    assert meta == {}, "WBD@'s synthetic file has no reference: none is made up"


def test_a_new_download_of_wbd_is_measured_by_its_own_rows_and_joined_again(tmp_path, alpaca):
    store = split_store(tmp_path / "data")
    db.join_predecessor(store, KEY, OLD, UNTIL)
    out = db.fetch_key(api(), db.parse_key(KEY), store, D(2016, 1, 1), h.NOW, refresh=True)
    assert out.status == "fetched", out.reason  # not `shorter`: 2022-04-04.. is all of WBD@'s own answer
    assert dates(store, KEY)[0] == D(2022, 4, 4)
    load_script().apply_joins(store)
    assert dates(store, KEY)[0] == D(2016, 1, 4)
    wbd = nyse_sessions.sessions(D(2024, 1, 2), END_WBD)
    alpaca.add("WBD", bars(wbd, [24.0] * len(wbd)), asof="2026-09-28")  # a truncated answer is still refused
    assert db.fetch_key(api(), db.parse_key(KEY), store, D(2016, 1, 1), h.NOW, refresh=True).status == "shorter"


# ---------------------------------------------------------------- the runner jobs


def test_the_disca_job_and_the_report_are_queued_on_851():
    cfg = rr.load_allowed()
    queue = rr.load_queue()
    ids = [j["id"] for j in queue]
    (key,) = [rr.check_job(j, cfg) for j in queue if j["id"] == "daily-key-disca-851-2026-12-12"]
    assert key.spec.target == "scripts/fetch_daily.py" and key.issue == 851
    assert key.args == ("--key", OLD, "--retry-holes", "--per-min", "40")
    (job,) = [rr.check_job(j, cfg) for j in queue if j["id"] == "report-851-rows-after-disca-join-2026-12-12"]
    assert job.spec.target == "scripts/report_851_rows.py" and job.args == () and job.issue == 851
    assert job.needs == (key.id,) and ids.index(job.id) > ids.index(key.id)
