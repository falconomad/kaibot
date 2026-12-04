"""#851 (audit 3, D-8): the research harness (scripts/momentum_core.py --universe pit) reads every company from the
same store key as the daily view (engine/daily_report.load_store): for a renamed name (WBD-like: the plain key holds
only the newest ticker) and a name whose plain key began with another company (CTRA-like), the dated key holding the
company's whole history. Offline: the committed membership and a synthetic store (pit_store_helpers)."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

import pit_store_helpers as h
import pytest
import yaml

from kaibot.engine import daily_report as dr
from kaibot.ingest import nyse_sessions
from kaibot.ingest import sp500_pit as pit
from kaibot.replay import multiday_core as mc

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import momentum_core as core_script  # noqa: E402

D = date
FIRST = "2016-01-04"


def n_sessions(first: date, last: date) -> int:
    return len(nyse_sessions.sessions(first, last))


@pytest.fixture
def renamed(tmp_path):
    """WBD-like and CTRA-like keys as the audit found them (the plain keys begin late: 2022-04-11 and 2018-11-12; the
    keys asked as of a date inside the company's life hold everything from 2016), AAPL and SPY as controls, and a
    universe file that lists the three plain tickers."""
    end_wbd, end_ctra = D(2026, 10, 5), D(2026, 5, 6)
    h.build_store(tmp_path, {"WBD": end_wbd}, last=h.LAST, sessions=n_sessions(D(2022, 4, 11), end_wbd))
    h.build_store(tmp_path, {"WBD@2026-09-28": end_wbd}, last=h.LAST, sessions=n_sessions(D(2016, 1, 4), end_wbd))
    h.build_store(tmp_path, {"CTRA": end_ctra}, last=h.LAST, sessions=n_sessions(D(2018, 11, 12), end_ctra))
    h.build_store(tmp_path, {"CTRA@2026-04-29": end_ctra}, last=h.LAST,
                  sessions=n_sessions(D(2016, 1, 4), end_ctra))
    h.build_store(tmp_path, ["AAPL", "SPY"], last=h.LAST, sessions=n_sessions(D(2016, 1, 4), h.LAST))
    uni = tmp_path / "universe_851.yaml"
    uni.write_text(yaml.safe_dump({"sectors": {"XLC": ["WBD"], "XLE": ["CTRA"], "XLK": ["AAPL"]}, "market": "SPY"}))
    return tmp_path, uni


def script_symbols(data: Path, uni: Path, end: str) -> list[str]:
    cfg = yaml.safe_load(uni.read_text())
    stocks = [s for syms in cfg["sectors"].values() for s in syms]
    a = argparse.Namespace(universe_file=str(uni), start=FIRST, end=end)
    return core_script.load_market(a, data, stocks, list(cfg["sectors"]), "SPY", "point_in_time", "store",
                                   time.time(), mc.universe_sectors(cfg))[2]


@pytest.mark.parametrize("end", ["2024-12-31", "2026-11-27"])  # the research window on record and the newest view
def test_the_research_harness_reads_the_same_keys_as_the_daily_view(renamed, end):
    data, uni = renamed
    got = script_symbols(data, uni, end)
    assert "WBD@2026-09-28" in got and "WBD" not in got  # WBD-like: the key with the DISCA years
    assert "CTRA@2026-04-29" in got and "CTRA" not in got  # CTRA-like: never Contura Energy's bars
    view = dr.load_store(data, uni, "pit", FIRST, end)[0]
    assert set(got) == set(view.raw.symbols)
    # and the key the daily view's own chooser names for each company
    ms = pit.Membership.load(universe=uni, store=data)
    present = set(got) | {"WBD", "CTRA"}
    last = pit.store_last_bar(data / "daily")
    for company in ("WBD", "CTRA", "AAPL"):
        assert ms.choose_key(company, present, last, pit.view_end(end)) in got
