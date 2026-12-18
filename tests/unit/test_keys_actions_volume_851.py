"""#851 (audit 3, ticket 10C.9; findings D-8, D-9, D-21): the hole log in the nightly check, the key holding the
whole history of a renamed or delisted name, corporate actions joined by company, and a bound on volume.

Offline: the committed membership, a synthetic store (pit_store_helpers) and fake Alpaca answers (daily_helpers)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

import numpy as np
import pit_store_helpers as h
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from daily_helpers import FakeAlpaca, api, load_script

from kaibot.ingest import daily_bars as db
from kaibot.ingest import daily_integrity as di
from kaibot.ingest import daily_store as ds
from kaibot.ingest import nyse_sessions
from kaibot.ingest import sp500_pit as pit

D = date
TODAY = D(2026, 11, 30)


def n_sessions(first: date, last: date) -> int:
    return len(nyse_sessions.sessions(first, last))


# ---------------------------------------------------------------- D-8: the key with the whole history


def renamed_store(tmp_path):
    """WBD and CTRA as the audit found them: the plain keys hold only the newest ticker (WBD from 2022-04-11; CTRA's
    plain answer begins with Contura Energy in 2018-11), the keys asked as of a date inside the company's life hold
    everything from 2016. AAPL: a current member with one key, the control."""
    end_wbd, end_ctra = D(2026, 10, 5), D(2026, 5, 6)
    h.build_store(tmp_path, {"WBD": end_wbd}, last=h.LAST, sessions=n_sessions(D(2022, 4, 11), end_wbd))
    h.build_store(tmp_path, {"WBD@2026-09-28": end_wbd}, last=h.LAST, sessions=n_sessions(D(2016, 1, 4), end_wbd))
    h.build_store(tmp_path, {"CTRA": end_ctra}, last=h.LAST, sessions=n_sessions(D(2018, 11, 12), end_ctra))
    h.build_store(tmp_path, {"CTRA@2026-04-29": end_ctra}, last=h.LAST,
                  sessions=n_sessions(D(2016, 1, 4), end_ctra))
    return h.build_store(tmp_path, ["AAPL", "SPY"], last=h.LAST, sessions=n_sessions(D(2016, 1, 4), h.LAST))


def test_the_hole_log_has_no_late_starting_row_for_wbd_or_ctra(tmp_path):
    store = renamed_store(tmp_path)
    m = pit.Membership.load(today=TODAY, store=store)
    rows = {r["company"]: r for r in pit.hole_log(m, store) if r["company"] in ("WBD", "CTRA", "AAPL")}
    late = [r for r in pit.hole_log(m, store) if r["kind"] == "starts_late" and r["company"] in ("WBD", "CTRA")]
    assert late == [] and "AAPL" not in rows
    last = pit.store_last_bar(store)
    assert m.choose_key("WBD", set(db.store_keys(store)), last) == "WBD@2026-09-28"
    assert m.choose_key("CTRA", set(db.store_keys(store)), last) == "CTRA@2026-04-29"
    # before #851 the preference order alone took the plain keys: WBD from 2022-04, CTRA from Contura's 2018-11
    only_last = last.__call__
    assert m.choose_key("WBD", set(db.store_keys(store)), only_last) == "WBD"
    assert m.choose_key("CTRA", set(db.store_keys(store)), only_last) == "CTRA"


def test_a_key_that_starts_on_time_keeps_its_place_and_a_view_inside_both_reads_the_whole_history(tmp_path):
    store = renamed_store(tmp_path)
    m = pit.Membership.load(today=TODAY, store=store)
    last = pit.store_last_bar(store)
    have = set(db.store_keys(store))
    for end in (D(2019, 6, 28), D(2024, 12, 31), None):  # research windows and the newest view: one key, never swapped
        assert m.choose_key("WBD", have, last, end) == "WBD@2026-09-28"
    # a late plain key and a dated key that begins no earlier: the plain key stays (HWM, BKR: no early bars anywhere)
    h.build_store(tmp_path, {"WBD@2026-09-28": D(2026, 10, 5)}, last=h.LAST,
                  sessions=n_sessions(D(2022, 4, 11), D(2026, 10, 5)))
    assert m.choose_key("WBD", have, pit.store_last_bar(store)) == "WBD"


def test_the_nightly_check_writes_the_hole_log_and_names_late_starts(tmp_path, capsys):
    store = renamed_store(tmp_path)
    load_script().print_hole_log(tmp_path, TODAY)
    out = capsys.readouterr().out
    assert out.startswith("Hole log: ") and str(tmp_path / "universe" / "holes.csv") in out
    log = (tmp_path / "universe" / "holes.csv").read_text()
    assert log.startswith(",".join(pit.HOLE_COLUMNS)) and "\nWBD," not in log.replace("WBD@", "")
    assert "starts late: WBD" not in out and "starts late: CTRA" not in out
    assert store.is_dir()


# ---------------------------------------------------------------- D-9: corporate actions joined by company


def test_ticker_periods_follow_the_ticker_map():
    m = pit.Membership.load(today=TODAY)
    assert m.ticker_periods("ELV") == [pit.TickerPeriod("ANTM", None, D(2022, 6, 27)),
                                       pit.TickerPeriod("ELV", D(2022, 6, 28), None)]
    assert m.ticker_periods("META") == [pit.TickerPeriod("FB", None, D(2022, 6, 8)),
                                        pit.TickerPeriod("META", D(2022, 6, 9), None)]
    assert m.ticker_periods("BALL")[0] == pit.TickerPeriod("BLL", None, D(2022, 5, 9))
    assert m.ticker_periods("DOW") == [pit.TickerPeriod("DOW", D(2017, 9, 1), None)]  # Dow Chemical's is DOW#2017
    assert m.ticker_periods("AAPL") == [pit.TickerPeriod("AAPL", None, None)]
    assert m.company_of_store_key("BK", D(2026, 5, 20)) == "BNY" and m.company_of_store_key("XLK") is None


@pytest.fixture
def alpaca(monkeypatch):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    return fake


def quarters(first: int, last: int, day: str = "03-08") -> list[str]:
    return [f"{y}-{m:02d}-{day[3:]}" for y in range(first, last + 1) for m in (3, 6, 9, 12)]


def test_elv_holds_anthems_dividends_and_meta_not_the_etfs(tmp_path, alpaca):
    full = n_sessions(D(2016, 1, 4), h.LAST)
    store = h.build_store(tmp_path, ["ELV", "META", "BALL", "XLK"], last=h.LAST, sessions=full)
    antm = [d for d in quarters(2016, 2022) if d <= "2022-06-27"]
    for ex in antm:
        alpaca.act("cash_dividend", symbol="ANTM", rate=1.0, ex_date=ex, process_date=ex, id=f"antm-{ex}")
    for ex in [d for d in quarters(2022, 2026) if d > "2022-06-27" and d < "2026-11-20"]:
        alpaca.act("cash_dividend", symbol="ELV", rate=1.5, ex_date=ex, process_date=ex, id=f"elv-{ex}")
    alpaca.act("cash_dividend", symbol="META", rate=0.07, ex_date="2021-12-23", process_date="2021-12-23",
               id="etf")  # the Roundhill ETF's ticker before Meta Platforms took it
    alpaca.act("cash_dividend", symbol="META", rate=0.5, ex_date="2024-02-22", process_date="2024-02-22", id="meta")
    alpaca.act("forward_split", symbol="BLL", new_rate=2, old_rate=1, ex_date="2017-05-17", process_date="2017-05-17",
               id="bll-split")
    alpaca.act("cash_dividend", symbol="XLK", rate=0.4, ex_date="2024-03-18", process_date="2024-03-18", id="xlk")
    now = datetime(2026, 11, 30, 3, 0, tzinfo=UTC)
    m = pit.Membership.load(today=TODAY, store=store)
    info = db.sync_actions(api(), store, db.START, now, periods=lambda spans: pit.action_periods(m, spans))
    t = ds.DailyStore(store).actions()
    elv = t[t["key"] == "ELV"]
    got = {(r.symbol, str(r.ex_date)[:10]) for r in elv.itertuples()}
    assert {("ANTM", ex) for ex in antm} <= got and len(antm) == 26  # ANTM's dividends of 2016 to 2022
    assert any(s == "ELV" for s, _ in got)
    meta = {r.id for r in t[t["key"] == "META"].itertuples()}
    assert meta == {"meta"}  # not the ETF's 2021 dividend
    assert set(t[t["key"] == "BALL"]["id"]) == {"bll-split"}  # Ball's 2017 split, listed under BLL
    assert set(t[t["key"] == "XLK"]["id"]) == {"xlk"}  # no member: joined by its ticker, as before
    asked = {s for q in alpaca.action_requests() for s in q["symbols"].split(",")}
    assert {"ANTM", "FB", "BLL", "ELV", "META", "BALL", "XLK"} <= asked and info["by_company"] == 3


def test_without_periods_the_join_is_by_ticker_as_before():
    span = db.Span("META", "META", D(2016, 1, 4), D(2026, 11, 27), ended=False)

    def div(sym, ex):
        return db.normalise_action("cash_dividend", {"symbol": sym, "rate": 0.1, "ex_date": ex})[0]

    rows = [div("META", "2021-12-23"), div("FB", "2019-01-02"), div("META", "2024-02-22")]
    assert [r["ex_date"].isoformat() for r in db.attribute_actions(rows, [span])] == ["2021-12-23", "2024-02-22"]
    per = {"META": pit.Membership.load(today=TODAY).ticker_periods("META")}
    assert [(r["symbol"], r["ex_date"].isoformat()) for r in db.attribute_actions(rows, [span], per)] == [
        ("FB", "2019-01-02"), ("META", "2024-02-22")]


# ---------------------------------------------------------------- D-21: a bound on volume


def series(n: int = 120, base: float = 1e6) -> tuple[np.ndarray, np.ndarray]:
    days = np.array(nyse_sessions.sessions(D(2026, 1, 2), D(2026, 12, 31))[:n], dtype="datetime64[D]")
    rng = np.random.default_rng(851)
    return days, base * rng.uniform(0.7, 1.3, n)


def test_fifty_times_the_median_volume_is_flagged_on_its_own_evening():
    days, v = series()
    v[100] *= 50 * 1.3 / 0.7  # above 50x any median of the bars before it
    v[80] *= 20  # an index inclusion day: large, not absurd
    bad, mult = ds.volume_outliers(days, v)
    assert list(np.flatnonzero(bad)) == [100] and mult[100] > 50
    # point in time: the verdict on bar 100 is the same when the bars after it do not exist yet
    early = ds.volume_outliers(days[:101], v[:101])[0]
    assert early[100] and not early[:100].any()
    assert not ds.volume_outliers(days[:15], v[:15] * np.r_[np.ones(14), 100])[0].any()  # too few bars: no bound


def test_a_split_is_not_a_volume_jump():
    days, v = series()
    v[60:] *= 100  # a 100-for-1 split: 100 times the shares from its ex-date on
    assert ds.volume_outliers(days, v)[0][60]
    assert not ds.volume_outliers(days, v, [(days[60], 100.0, np.nan)])[0].any()


def test_the_readers_keep_the_bar_flag_its_volume_and_the_check_lists_it(tmp_path, caplog):
    store = h.build_store(tmp_path, ["AAPL", "SPY"], last=h.LAST)
    p = db.bars_path(store, "AAPL")
    t = db.read_meta(p)
    tab = pq.read_table(p)
    v = tab.column("v").to_numpy().copy()
    v[-3] *= 50.5  # the synthetic volume is flat: 50.5 times its median
    tab = tab.set_column(tab.schema.get_field_index("v"), "v", pa.array(v))
    db.write_table(tab, p, t)
    bad_day = tab.column("date").to_pylist()[-3]
    s = ds.DailyStore(store)
    with caplog.at_level(logging.WARNING, logger="kaibot.ingest.daily_store"):
        b = s.bars("AAPL")
    # D6-3 (#1524): the bar and its prices are kept, its volume is read as unknown
    assert len(b) == tab.num_rows and np.isnan(b.loc[b["date"] == bad_day, "v"]).all()
    assert "volume above the bound of 50x is read as unknown: AAPL " + str(bad_day) in caplog.text
    assert np.isfinite(s.bars("AAPL", bound=False)["v"]).all()
    panel = s.panel(["AAPL", "SPY"])
    i = int(np.searchsorted(panel.dates, np.datetime64(bad_day, "D")))
    assert np.isfinite(panel.c[i, 0]) and np.isnan(panel.v[i, 0]) and np.isfinite(panel.c[i, 1])
    assert panel.notes["volume_flagged"] == [f"AAPL {bad_day} (50x the median volume)"]
    findings, summary = di.check_store(s, ["AAPL"])
    row = findings[findings["kind"] == "volume_bound"]
    assert list(row["date"]) == [str(bad_day)] and set(row["severity"]) == {"warn"}
    assert summary.loc[0, "verdict"] == "warn"
