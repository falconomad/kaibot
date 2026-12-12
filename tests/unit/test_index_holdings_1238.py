"""#1238 (audit 4, D4-4): the committed membership compared with an index fund's holdings file, report only.
Offline: a holdings file in iShares' layout built from the committed membership itself, then changed."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

from kaibot.ingest import index_holdings as ih
from kaibot.ingest import sp500_pit as pit

D1, D2, D3 = date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)


@pytest.fixture(scope="module")
def m():
    return pit.Membership.load(today=date(2026, 12, 12))


def holdings(asof: date, tickers) -> str:
    head = ("iShares Core S&P 500 ETF\n"
            f'Fund Holdings as of,"{asof.strftime("%b")} {asof.day:02d}, {asof.year}"\n'
            'Inception Date,"May 15, 2000"\nShares Outstanding,"1,000,000,000.00"\nStock,"-"\nBond,"-"\n'
            'Cash,"-"\nOther,"-"\n\xa0\n'
            "Ticker,Name,Sector,Asset Class,Market Value,Weight (%),Notional Value,Quantity,Price,Location,"
            "Exchange,Currency,FX Rate,Market Currency,Accrual Date\n")
    rows = [f'"{t.replace(".", "")}","NAME {t}","Information Technology","Equity","1.00","0.10","1.00","1.00",'
            '"1.00","United States","NASDAQ","USD","1.00","USD","-"' for t in tickers]
    rows += ['"XTSLA","BLK CSH FND TREASURY SL AGENCY","Cash and/or Derivatives","Money Market","1","0.1","1","1",'
             '"1","United States","-","USD","1.00","USD","-"',
             '"ESZ6","S&P500 EMINI DEC 26","Cash and/or Derivatives","Futures","0","0","1","1","1","United States",'
             '"Chicago Mercantile Exchange","USD","1.00","USD","-"']
    return head + "\n".join(rows) + '\n\xa0\n"The content contained herein is owned or licensed by BlackRock"\n'


def test_parse_reads_the_date_and_only_equity_lines():
    asof, t = ih.parse_holdings(holdings(D3, ["AAPL", "BRK.B", "MSFT"]))
    assert asof == D3 and t == ["AAPL", "BRKB", "MSFT"]


def test_the_same_list_is_ok(m, tmp_path):
    ours = sorted(ih.our_tickers(m, D3).values())
    assert len(ours) > 490
    rep = ih.run(m, holdings(D3, ours), tmp_path, datetime(2026, 12, 12, 2, tzinfo=UTC))
    assert rep["verdict"] == "OK" and rep["differences"] == []
    assert json.loads((tmp_path / ih.REPORT).read_text())["verdict"] == "OK"


def test_a_change_nobody_typed_in_warns_after_two_sessions(m, tmp_path):
    ours = sorted(ih.our_tickers(m, D3).values())
    gone, new = ours[0], "NEWCO"
    theirs = [t for t in ours if t != gone] + [new]
    r1 = ih.run(m, holdings(D1, theirs), tmp_path, datetime(2026, 12, 10, 2, tzinfo=UTC))
    assert r1["verdict"] == "OK" and {(d["kind"], d["ticker"]) for d in r1["differences"]} == {
        ("not_held", gone), ("not_member", new)}
    r2 = ih.run(m, holdings(D2, theirs), tmp_path, datetime(2026, 12, 11, 2, tzinfo=UTC))
    assert r2["verdict"] == "WARN" and all(d["first_seen"] == D1.isoformat() for d in r2["differences"])
    assert new in r2["why"] and gone in r2["why"]
    # typed in (here: the fund agrees again): the difference leaves the state
    r3 = ih.run(m, holdings(D3, ours), tmp_path, datetime(2026, 12, 12, 2, tzinfo=UTC))
    assert r3["verdict"] == "OK" and json.loads((tmp_path / ih.STATE).read_text())["first_seen"] == {}


def test_a_one_session_difference_at_an_index_change_is_ok(m, tmp_path):
    ours = sorted(ih.our_tickers(m, D3).values())
    rep = ih.run(m, holdings(D3, ours[1:]), tmp_path, datetime(2026, 12, 12, 2, tzinfo=UTC))
    assert rep["verdict"] == "OK" and len(rep["differences"]) == 1


def test_a_short_or_broken_file_is_unreadable_not_a_warning(m, tmp_path):
    rep = ih.run(m, holdings(D3, ["AAPL"]), tmp_path, datetime(2026, 12, 12, 2, tzinfo=UTC))
    assert rep["verdict"] == "UNREADABLE"
    assert ih.run(m, "<html>blocked</html>", tmp_path, datetime(2026, 12, 12, 2, tzinfo=UTC))["verdict"] == \
        "UNREADABLE"


def test_the_source_has_a_budget():
    import yaml

    from kaibot.common.ratelimit import load_specs

    assert ih.SOURCE in load_specs()
    cfg = yaml.safe_load((pit.ROOT / "config" / "sources.yaml").read_text())
    assert ih.SOURCE in cfg["market_data"]


def test_the_script_runs_offline_from_a_file(m, tmp_path, capsys):
    from daily_helpers import load_script

    f = tmp_path / "ivv.csv"
    f.write_text(holdings(D3, sorted(ih.our_tickers(m, D3).values())))
    mod = load_script("fetch_index_holdings")
    assert mod.main(["--data", str(tmp_path), "--file", str(f)]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1].startswith("OK")
