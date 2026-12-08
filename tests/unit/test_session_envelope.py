"""23/5 overnight trading (7 Dec 2026): the nightly check that the daily store's bars keep the regular session's high
and low (src/kaibot/ingest/session_envelope.py, scripts/check_session_envelope.py). Offline: a fake Alpaca."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from kaibot.ingest import daily_bars as db
from kaibot.ingest import session_envelope as se

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_session_envelope as cli  # noqa: E402

DAY = date(2026, 12, 7)


def _store(tmp_path: Path, bars: dict[str, tuple[float, float]]) -> Path:
    root = tmp_path / "daily"
    for key, (h, lo) in bars.items():
        t = pd.Timestamp("2026-12-07 00:00", tz="America/New_York").tz_convert("UTC")
        row = {"t": t.isoformat().replace("+00:00", "Z"), "o": lo, "h": h, "l": lo, "c": h, "v": 1e6, "n": 9,
               "vw": (h + lo) / 2}
        p = db.bars_path(root, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(db.bars_table([row], through=DAY), p)
    return root


class FakeAlpaca:
    """/v2/stocks/bars 1Min: `ranges` {symbol: (high, low)} as two minute bars, one page of two symbols at a time."""

    def __init__(self, ranges):
        self.ranges, self.calls = ranges, []

    def get(self, path, params):
        self.calls.append((path, dict(params)))
        assert path == "/v2/stocks/bars" and params["timeframe"] == "1Min" and params["feed"] == "sip"
        assert params["adjustment"] == "raw"
        syms = params["symbols"].split(",")
        page = int(params.get("page_token") or 0)
        mine = syms[page * 2:page * 2 + 2]
        bars = {s: [{"h": self.ranges[s][0], "l": self.ranges[s][0] - 1}, {"h": self.ranges[s][1] + 1,
                                                                           "l": self.ranges[s][1]}]
                for s in mine if s in self.ranges}
        more = (page + 1) * 2 < len(syms)
        return {"bars": bars, "next_page_token": str(page + 1) if more else None}


def test_the_window_is_the_regular_session_with_the_closing_minute():
    a, b = se.session_window(DAY, "16:00")
    assert (a.isoformat(), b.isoformat()) == ("2026-12-07T14:30:00+00:00", "2026-12-07T21:01:00+00:00")
    a, b = se.session_window(date(2026, 11, 27), "13:00")
    assert b.isoformat() == "2026-11-27T18:01:00+00:00"


def test_bars_inside_the_session_are_ok(tmp_path):
    root = _store(tmp_path, {"SPY": (736.20, 725.665), "AAPL": (350.92, 344.27), "MSFT": (480.0, 470.0)})
    api = FakeAlpaca({"SPY": (736.20, 725.665), "AAPL": (350.925, 344.27), "MSFT": (480.0, 470.0)})
    rep = se.check(api, root, DAY)
    assert rep["verdict"] == "OK" and rep["compared"] == 3 and not rep["findings"]
    p = api.calls[0][1]
    assert p["start"] == "2026-12-07T14:30:00+00:00" and p["end"] == "2026-12-07T21:00:59+00:00"


def test_a_daily_high_from_an_overnight_print_fails_on_the_market_fund(tmp_path):
    """4 Dec 2026's shape: SPY's pre-market printed 737.44 above the session's 736.20. A 24/5 daily bar would take
    it: the check fails."""
    root = _store(tmp_path, {"SPY": (737.44, 725.665), "AAPL": (350.92, 344.27)})
    rep = se.check(FakeAlpaca({"SPY": (736.20, 725.665), "AAPL": (350.92, 344.27)}), root, DAY)
    assert rep["verdict"] == "FAIL" and rep["keys_outside"] == ["SPY"]
    assert "daily high 737.44 above" in rep["findings"][0]


def test_one_odd_key_is_listed_but_a_switch_of_basis_fails(tmp_path):
    names = {f"S{i:02d}": (100.0, 90.0) for i in range(40)}
    bars = {"SPY": (700.0, 690.0), **names, "S00": (101.0, 90.0)}  # a late print above the session: one key
    root = _store(tmp_path, bars)
    api = FakeAlpaca({"SPY": (700.0, 690.0), **names})
    rep = se.check(api, root, DAY)
    assert rep["verdict"] == "OK" and rep["keys_outside"] == ["S00"]
    bars.update({f"S{i:02d}": (100.0, 88.0) for i in range(1, 4)})  # 4 of 41 lows below the session: 9.8%
    rep = se.check(FakeAlpaca({"SPY": (700.0, 690.0), **names}), _store(tmp_path / "b", bars), DAY)
    assert rep["verdict"] == "FAIL" and len(rep["keys_outside"]) == 4


def test_keys_without_minutes_and_dated_keys(tmp_path):
    root = _store(tmp_path, {"SPY": (700.0, 690.0), "OLD@2020-01-02": (50.0, 40.0), "GONE": (10.0, 9.0)})
    rep = se.check(FakeAlpaca({"SPY": (700.0, 690.0), "OLD": (50.0, 40.0)}), root, DAY)
    assert rep["verdict"] == "OK" and rep["compared"] == 2 and rep["no_minutes"] == ["GONE"]


def test_the_script_prints_the_verdict_and_saves_the_report(tmp_path, capsys):
    root = _store(tmp_path, {"SPY": (737.44, 725.665)})
    rc = cli.main(["--data", str(tmp_path)], api=FakeAlpaca({"SPY": (736.20, 725.665)}))
    out = capsys.readouterr().out.strip().splitlines()
    assert rc == 1 and out[-1].startswith("FAIL: 2026-12-07:")
    assert json.loads((root / "check" / "envelope.json").read_text())["verdict"] == "FAIL"
    _store(tmp_path, {"SPY": (736.20, 725.665)})
    assert cli.main(["--data", str(tmp_path)], api=FakeAlpaca({"SPY": (736.20, 725.665)})) == 0


def test_the_nightly_fetch_runs_it_and_never_changes_its_exit_code():
    sh = (ROOT / "scripts" / "fetch_daily.sh").read_text()
    i = sh.index("scripts/check_session_envelope.py")
    assert i < sh.rindex('exit "$rc"') and "|| erc=$?" in sh[i:]
