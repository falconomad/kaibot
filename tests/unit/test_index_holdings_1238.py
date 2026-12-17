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


def test_the_fund_page_in_place_of_the_file_is_named_as_such(m, tmp_path):
    """#1494: on 15 Dec 2026 the old .ajax URL answered with the fund's web page: UNREADABLE, and the reason says so."""
    page = '<!DOCTYPE html>\n<html><head><title>iShares Core S&P 500 ETF | IVV</title></head><body></body></html>'
    rep = ih.run(m, page, tmp_path, datetime(2026, 12, 15, 2, tzinfo=UTC))
    assert rep["verdict"] == "UNREADABLE" and "web page" in rep["why"]
    assert ih.is_web_page(page) and not ih.is_web_page(holdings(D3, ["AAPL"]))


def test_the_file_as_served_in_december_2026_is_read(m):
    """#1494: latest-holdings.csv (14 Dec 2026): a blank line before the header and a Type column."""
    ours = sorted(ih.our_tickers(m, D3).values())
    text = ("iShares Core S&P 500 ETF\nFund Holdings as of,\"Dec 11, 2026\"\nInception Date,\"May 15, 2000\"\n"
            "Shares Outstanding,\"1,128,100,000.00\"\nStock,\"-\"\nBond,\"-\"\nCash,\"-\"\nOther,\"-\"\n\n"
            "Ticker,Name,Type,Sector,Asset Class,Market Value,Weight (%),Notional Value,Quantity,Price,Location,"
            "Exchange,Currency,FX Rate,Market Currency,Accrual Date,Notional Weight\n"
            + "\n".join(f'"{t.replace(".", "")}","N","EQUITY","Information Technology","Equity","1","0.1","1","1",'
                        '"1","United States","NASDAQ","USD","1.00","USD","-","0.1"' for t in ours)
            + '\n"USD","USD CASH","CASH","Cash and/or Derivatives","Cash","1","0","1","1","1","United States","-",'
              '"USD","1.00","USD","-","0"\n\n"The content contained herein is owned or licensed by BlackRock"\n')
    asof, t = ih.parse_holdings(text)
    assert asof == D3 and len(t) == len(ours)


def test_the_holdings_file_url_comes_first_and_the_old_one_is_the_fallback():
    assert ih.URLS[0].endswith("/latest-holdings.csv") and ih.URLS[0].startswith("https://www.ishares.com/")
    assert "fileType=csv" in ih.URLS[-1] and len(ih.URLS) == 2


def test_the_script_tries_the_next_url_when_one_answers_a_web_page(m, tmp_path, capsys, monkeypatch):
    from daily_helpers import load_script

    mod = load_script("fetch_index_holdings")
    good = holdings(D3, sorted(ih.our_tickers(m, D3).values()))
    asked = []

    class R:
        def __init__(self, text):
            self.body, self.status = text.encode(), 200

    def fake_get(url, **kw):
        asked.append(url)
        return R("<!DOCTYPE html><html></html>" if url == ih.URLS[0] else good)

    monkeypatch.setattr(mod, "get", fake_get)
    assert mod.main(["--data", str(tmp_path)]) == 0
    assert asked == list(ih.URLS)
    assert capsys.readouterr().out.strip().splitlines()[-1].startswith("OK")
    assert (tmp_path / mod.SAVED).read_text() == good


def test_the_script_says_web_page_when_every_url_answers_one(m, tmp_path, capsys, monkeypatch):
    from daily_helpers import load_script

    mod = load_script("fetch_index_holdings")

    class R:
        body, status = b"<!DOCTYPE html><html></html>", 200

    monkeypatch.setattr(mod, "get", lambda url, **kw: R())
    assert mod.main(["--data", str(tmp_path)]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith("UNREADABLE") and "web page" in last


def test_d6_6_the_second_share_classes_the_fund_holds_are_not_a_difference(m, tmp_path):
    """#1527 (audit 6, D6-6): the fund lists GOOG, FOX and NWS beside GOOGL, FOXA and NWSA (index lines both); the
    check used to call them "held, not in our list" every night, so it could never say OK."""
    fund = sorted({*ih.our_tickers(m, D3).values(), *(t for t in m.members_on(D3) if t in pit.SECONDARY_CLASSES)})
    assert {"GOOG", "GOOGL"} <= set(fund)
    for d in (D1, D2, D3):
        rep = ih.run(m, holdings(d, fund), tmp_path, datetime(d.year, d.month, d.day, 23, tzinfo=UTC))
    assert rep["verdict"] == "OK", rep["why"]
    assert not [x for x in rep["differences"] if x["ticker"] in ("GOOG", "FOX", "NWS")]
