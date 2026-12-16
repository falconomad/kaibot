"""#1483 / #1484 hand-off (Data): the 15:45-15:59 ET SIP minutes of the names the paper engine ordered, for the
sessions it ordered them in, into data/bars_1550 (the layout and schema of the research fetch), so the fill-slippage
and send-minute sections of the weekly tracking page can price them (`replay.fill_compare.minute_opens`).
Written before the code.

- only (symbol, session) pairs that were asked; one request per session for all its symbols, 15:45-15:59 ET, SIP;
- never a minute younger than 15 minutes (SIP rule): a session is asked from 16:15 ET on;
- weekends, holidays and early closes are not asked; a session already held (bars_1m or bars_1550) is not asked;
- a month file gets one download day (the split basis): a new session in a held month asks the held ones again;
- a request cap; the shared `alpaca` budget is the api's own (config/sources.yaml);
- `scripts/fetch_minute_pit.py --orders` reads the pairs from a read-only copy of the engine journal, and its
  hold-out refusal (research fetch) does not apply: this fetch stores data, the read stays under the tracking job's
  opening."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from daily_helpers import load_script

from kaibot.ingest import minute_pit as mp
from kaibot.ingest.alpaca_history import ET

MON, TUE = date(2026, 12, 14), date(2026, 12, 15)
EARLY = date(2026, 11, 27)  # the day after Thanksgiving: 13:00 close


def et(d: date, h: int, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=ET).astimezone(UTC)


class FakeApi:
    def __init__(self):
        self.calls: list[dict] = []

    def get(self, path, params):
        self.calls.append(dict(params))
        t0 = datetime.fromisoformat(params["start"])
        t1 = datetime.fromisoformat(params["end"])
        out = {}
        for s in params["symbols"].split(","):
            rows, t = [], t0
            while t <= t1:
                rows.append({"t": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "o": 100.0 + t.minute, "h": 101.0, "l": 99.0,
                             "c": 100.5, "v": 1000.0, "n": 10, "vw": 100.2})
                t += timedelta(minutes=1)
            out[s] = rows
        return {"bars": out, "next_page_token": None}


def sessions_of(data: Path, sym: str, month: str) -> set[str]:
    return mp._dates_1550(data / mp.STORE / f"symbol={sym}" / f"{month}.parquet", {})


def test_one_request_per_session_for_its_names_and_the_reader_finds_the_minutes(tmp_path):
    api = FakeApi()
    res = mp.fetch_orders(api, tmp_path, [("AAPL", MON), ("MSFT", MON), ("aapl", TUE)], now=et(TUE, 20, 0))
    assert res["requests"] == 2 and len(api.calls) == 2
    first = api.calls[0]
    assert set(first["symbols"].split(",")) == {"AAPL", "MSFT"}
    assert first["feed"] == "sip" and first["timeframe"] == "1Min" and first["adjustment"] == "split"
    assert datetime.fromisoformat(first["start"]) == et(MON, 15, 45)
    assert datetime.fromisoformat(first["end"]) == et(MON, 15, 59)
    assert sessions_of(tmp_path, "AAPL", "2026-12") == {"2026-12-14", "2026-12-15"}
    assert sessions_of(tmp_path, "MSFT", "2026-12") == {"2026-12-14"}
    t = pq.read_table(tmp_path / mp.STORE / "symbol=AAPL" / "2026-12.parquet")
    assert t.schema.names == mp.SCHEMA.names and t.num_rows == 30  # the research writer (`_write`)
    assert t.schema.metadata[mp.BASIS_KEY] == b"2026-12-16"  # the download day (UTC), as the research fetch
    from kaibot.replay import fill_compare as fc

    open_at, notes = fc.minute_opens(tmp_path, [("AAPL", "2026-12-14"), ("MSFT", "2026-12-14")], end="2026-12-15")
    assert open_at("AAPL", et(MON, 15, 50)) is not None and notes["symbols_without_minutes"] == []


def test_never_a_minute_younger_than_fifteen_minutes(tmp_path):
    api = FakeApi()
    res = mp.fetch_orders(api, tmp_path, [("AAPL", TUE)], now=et(TUE, 16, 14))
    assert api.calls == [] and res["skipped"]["AAPL 2026-12-15"].startswith("not 15 minutes old")
    mp.fetch_orders(api, tmp_path, [("AAPL", TUE)], now=et(TUE, 16, 15))
    assert len(api.calls) == 1


def test_no_request_for_a_day_without_a_full_close_or_a_session_already_held(tmp_path):
    api = FakeApi()
    now = et(TUE, 20, 0)
    res = mp.fetch_orders(api, tmp_path, [("AAPL", date(2026, 12, 13)), ("AAPL", EARLY), ("AAPL", MON)], now=now)
    assert len(api.calls) == 1
    assert "not a full session" in res["skipped"]["AAPL 2026-12-13"]
    assert "not a full session" in res["skipped"]["AAPL 2026-11-27"]
    again = mp.fetch_orders(api, tmp_path, [("AAPL", MON)], now=now)
    assert len(api.calls) == 1 and again["requests"] == 0 and again["skipped"]["AAPL 2026-12-14"] == "held"


def test_the_full_history_counts_as_held(tmp_path):
    api = FakeApi()
    mp.fetch_orders(api, tmp_path, [("AAPL", MON)], now=et(TUE, 20, 0))
    full = tmp_path / mp.FULL / "symbol=MSFT"
    full.mkdir(parents=True)
    (tmp_path / mp.STORE / "symbol=AAPL" / "2026-12.parquet").rename(full / "2026-12.parquet")
    api.calls.clear()
    res = mp.fetch_orders(api, tmp_path, [("MSFT", MON)], now=et(TUE, 20, 0))
    assert api.calls == [] and res["skipped"]["MSFT 2026-12-14"] == "held"


def test_a_new_session_in_a_held_month_asks_the_held_ones_again(tmp_path):
    api = FakeApi()
    mp.fetch_orders(api, tmp_path, [("AAPL", MON)], now=et(MON, 20, 0))
    api.calls.clear()
    mp.fetch_orders(api, tmp_path, [("AAPL", TUE)], now=et(TUE, 20, 0))
    asked = {datetime.fromisoformat(c["start"]).astimezone(ET).date() for c in api.calls}
    assert asked == {MON, TUE}  # one download day for the whole month file
    t = pq.read_table(tmp_path / mp.STORE / "symbol=AAPL" / "2026-12.parquet")
    assert t.schema.metadata[mp.BASIS_KEY] == b"2026-12-16" and t.num_rows == 30


def test_the_request_cap_stops_between_months(tmp_path):
    api = FakeApi()
    pairs = [("AAPL", date(2026, 11, 2)), ("AAPL", date(2026, 11, 3)), ("AAPL", MON)]
    res = mp.fetch_orders(api, tmp_path, pairs, now=et(TUE, 20, 0), max_requests=2)
    assert len(api.calls) == 2 and "cap" in res["stopped"]
    assert sessions_of(tmp_path, "AAPL", "2026-11") == {"2026-11-02", "2026-11-03"}
    assert not (tmp_path / mp.STORE / "symbol=AAPL" / "2026-12.parquet").exists()


def test_the_script_reads_the_orders_from_the_journal_and_ignores_the_research_window(tmp_path, monkeypatch):
    from kaibot.engine.journal import Journal

    jpath = tmp_path / "live" / "journal.sqlite"
    j = Journal(jpath)
    for coid, sym, session, strat in (("a", "AAPL", "2026-12-14", "trend_momentum"),
                                      ("b", "MSFT", "2026-12-15", "trend_momentum"),
                                      ("c", "NVDA", "2026-12-15", "other_rule")):
        j.append("om_intent", {"coid": coid, "strategy": strat, "symbol": sym, "side": "buy", "qty": 1,
                               "session": session})
    j.close()
    script = load_script("fetch_minute_pit")
    monkeypatch.setattr(mp, "fetch_orders", lambda api, data, pairs, **kw: seen.update(pairs=sorted(pairs)) or
                        {"requests": 0, "sessions": 0, "written": {}, "skipped": {}, "stopped": ""})
    seen: dict = {}
    assert script.main(["--orders", "--data", str(tmp_path), "--journal", str(jpath)], api=FakeApi()) == 0
    assert seen["pairs"] == [("AAPL", date(2026, 12, 14)), ("MSFT", date(2026, 12, 15))]
    assert jpath.read_bytes()  # the engine's file is read through a copy, never written


def test_the_script_without_a_journal_fails_cleanly(tmp_path):
    script = load_script("fetch_minute_pit")
    with pytest.raises(SystemExit, match="journal"):
        script.main(["--orders", "--data", str(tmp_path), "--journal", str(tmp_path / "none.sqlite")],
                    api=FakeApi())
