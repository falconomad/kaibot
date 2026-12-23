"""#1237 (audit 4, D4-3): the store's last session against a second free source, report only. Offline."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pyarrow as pa
import yaml
from daily_helpers import load_script

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions as ns
from kaibot.ingest import price_crosscheck as pc

DAY = date(2026, 12, 11)
NOW = datetime(2026, 12, 12, 2, 30, tzinfo=UTC)


def put(root, key, last, close, vol=1e6):
    days = ns.sessions(date(2026, 12, 1), last)
    t = pa.table({"date": pa.array(days, pa.date32()), "o": [close] * len(days), "h": [close] * len(days),
                  "l": [close] * len(days), "c": [close] * len(days), "v": [vol] * len(days),
                  "n": [1] * len(days), "vw": [close] * len(days),
                  "available_ts": pa.array([datetime(d.year, d.month, d.day, 1, tzinfo=UTC) for d in days],
                                           pa.timestamp("s", tz="UTC"))}, schema=db.BARS_SCHEMA)
    db.write_table(t, db.bars_path(root, key), {"key": key, "first": days[0].isoformat(),
                                                "last": days[-1].isoformat(), "rows": len(days)})


def grouped(rows: dict, filler: int = 1200) -> dict:
    res = [{"T": t, "c": c, "v": v, "o": c, "h": c, "l": c, "t": 0, "n": 1} for t, (c, v) in rows.items()]
    res += [{"T": f"X{i}", "c": 1.0, "v": 1.0} for i in range(filler)]
    return {"status": "OK", "resultsCount": len(res), "results": res + [{"T": 5}, "junk", {"T": "BAD", "c": -1}]}


def store(tmp_path):
    root = tmp_path / "daily"
    put(root, "AAPL", DAY, 200.0)
    put(root, "BRK.B", DAY, 480.0)
    put(root, "OLD@2020-01-02", date(2026, 12, 3), 10.0)  # not on DAY: not compared
    put(root, "NEWCO", DAY, 30.0)
    return root


def test_the_same_closes_are_ok(tmp_path):
    root = store(tmp_path)
    rep = pc.compare(pc.store_session(root, DAY),
                     pc.parse_grouped(grouped({"AAPL": (200.5, 1e6), "BRK.B": (480.0, 1.002e6)})), DAY, NOW)
    assert rep["verdict"] == "OK" and rep["compared"] == 2 and rep["absent"] == ["NEWCO"] and rep["closes"] == []


def test_a_close_off_by_more_than_half_a_percent_warns(tmp_path):
    root = store(tmp_path)
    rep = pc.compare(pc.store_session(root, DAY),
                     pc.parse_grouped(grouped({"AAPL": (190.0, 1e6), "BRK.B": (480.0, 1e6)})), DAY, NOW)
    assert rep["verdict"] == "WARN" and [c["key"] for c in rep["closes"]] == ["AAPL"]


def test_volume_differences_warn_only_when_many(tmp_path):
    root = store(tmp_path)
    rep = pc.compare(pc.store_session(root, DAY),
                     pc.parse_grouped(grouped({"AAPL": (200.0, 2e6), "BRK.B": (480.0, 1e6)})), DAY, NOW)
    assert [v["key"] for v in rep["volumes"]] == ["AAPL"] and rep["verdict"] == "WARN"  # 1 of 2 > 10%


def test_2051_a_few_small_volume_differences_are_listed_and_do_not_warn(tmp_path):
    root = store(tmp_path)
    ours = pc.store_session(root, DAY)
    near = pc.compare(ours, pc.parse_grouped(grouped({"AAPL": (200.0, 1.015e6), "BRK.B": (480.0, 1e6),
                                                        "NEWCO": (30.0, 1e6)})), DAY, NOW)
    assert near["verdict"] == "OK" and len(near["volumes"]) == 1 and near["volumes_far"] == 0
    far = pc.compare(ours, pc.parse_grouped(grouped({"AAPL": (200.0, 1.03e6), "BRK.B": (480.0, 1e6)})), DAY, NOW)
    assert far["verdict"] == "WARN" and "1 volume(s) by over 0.5% (1 by over 2%, median " in far["why"]


def test_2051_every_volume_a_little_off_warns(tmp_path):
    """QA on #2109: all volumes 1.5 % off stay under the 2 % count, but that is no settling: the median says so."""
    ours = pc.store_session(store(tmp_path), DAY)

    def both(v: float) -> dict:
        return pc.compare(ours, pc.parse_grouped(grouped({"AAPL": (200.0, v), "BRK.B": (480.0, v)})), DAY, NOW)

    rep = both(1.015e6)
    assert rep["verdict"] == "WARN" and rep["volumes_far"] == 0 and "median 1.48%" in rep["why"]
    assert both(1.004e6)["verdict"] == "OK"


def test_too_few_results_is_unavailable(tmp_path):
    root = store(tmp_path)
    rep = pc.compare(pc.store_session(root, DAY), pc.parse_grouped({"results": []}), DAY, NOW)
    assert rep["verdict"] == "UNAVAILABLE"


def test_the_script_compares_a_saved_answer_and_reports(tmp_path, capsys):
    root = store(tmp_path)
    f = tmp_path / "g.json"
    f.write_text(json.dumps(grouped({"AAPL": (200.0, 1e6), "BRK.B": (480.0, 1e6)})))
    mod = load_script("fetch_crosscheck")
    assert mod.main(["--data", str(tmp_path), "--file", str(f), "--session", DAY.isoformat()], now=NOW) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1].startswith("OK: 2 keys compared")
    assert json.loads((root / pc.REPORT).read_text())["verdict"] == "OK"
    assert mod.session_of(root) == DAY  # the newest last bar without a marker


def test_no_key_sends_nothing(tmp_path, monkeypatch, capsys):
    store(tmp_path)
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    assert load_script("fetch_crosscheck").main(["--data", str(tmp_path)], now=NOW) == 1
    assert "no MASSIVE_API_KEY" in capsys.readouterr().out


def test_the_source_is_budgeted_and_states_its_use():
    cfg = yaml.safe_load((pc.Path(__file__).resolve().parents[2] / "config" / "sources.yaml").read_text())
    m = cfg["market_data"]["massive"]
    assert m["budget_per_min"] <= 5 and "fetch_crosscheck" in m["note"] and "never" in m["note"]
