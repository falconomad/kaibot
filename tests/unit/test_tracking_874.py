"""M26 ticket 12.5 (#874; audit 3 S-2, D-19): Gate C tracking of the paper experiment, the arithmetic and the
script on the committed fixture. The live run reads the hold-out under its own opening, never in CI."""

from __future__ import annotations

import json
import re
import sys

import numpy as np
import pandas as pd
import yaml

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData
from kaibot.engine.live_daily import decision_universe
from kaibot.evaluation import tracking

sys.path.insert(0, str(ROOT / "scripts"))
import tracking_report  # noqa: E402


def test_the_stop_rule_is_gate_cs_own_numbers():
    c = yaml.safe_load((ROOT / "config" / "gate_v2.yaml").read_text())["gate_c"]
    assert c["tracking"]["tolerance_bp_per_session"] == tracking.STOP_BP
    assert c["tracking"]["rolling_sessions"] == tracking.ROLLING and c["tracking"]["measure"] == "mean_abs_diff"
    assert c["retirement"]["tracking_breach_sessions"] == tracking.BREACH_SESSIONS
    assert c["tracking"]["breach_rule"] == "consecutive"


def test_live_returns_come_from_the_ledgers_closes():
    rows = [{"session": "2026-11-17", "start_equity": 95000, "close_equity": 95000},
            {"session": "2026-11-16", "start_equity": 95000, "close_equity": 95000},
            {"session": "2026-11-18", "start_equity": 95000, "close_equity": 94997.26}]
    r = tracking.live_returns(rows)
    assert list(r.index.strftime("%Y-%m-%d")) == ["2026-11-16", "2026-11-17", "2026-11-18"]
    assert r.iloc[0] == 0.0 and abs(r.iloc[2] - (94997.26 / 95000 - 1)) < 1e-12


def test_the_record_splits_where_the_decisions_universe_changed():
    sizes = {"2026-11-17": 265, "2026-11-24": 268, "2026-12-01": 489, "2026-12-08": 492}
    assert tracking.universe_breaks(sizes) == [pd.Timestamp("2026-12-01")]
    assert tracking.universe_breaks({}, ("2026-12-01",)) == [pd.Timestamp("2026-12-01")]
    idx = pd.bdate_range("2026-11-16", "2026-12-11")
    segs = tracking.segments(idx, [pd.Timestamp("2026-12-01")])
    assert segs == [(pd.Timestamp("2026-11-16"), pd.Timestamp("2026-11-30")),
                    (pd.Timestamp("2026-12-01"), pd.Timestamp("2026-12-11"))]


def test_stop_rule_2_fires_after_ten_sessions_in_a_row_above_10_bp():
    idx = pd.bdate_range("2026-01-05", periods=40)
    rep = pd.Series(0.001, index=idx)
    same = tracking.tracking(rep, rep)
    assert same["mean_abs_bp"] == 0 and not same["stop_rule_2_fired"] and same["judged"]
    off = tracking.tracking(rep + 0.0015, rep)  # 15 bp every day: rolling 20 from the 20th session, 21 sessions
    assert off["longest_breach"] == 21 and off["stop_rule_2_fired"]
    short = tracking.tracking(rep[:15] + 0.0015, rep)
    assert not short["judged"] and not short["stop_rule_2_fired"], "before the 20th session: not judged"


def test_target_lists_are_compared_name_by_name():
    live = {"2026-11-17": {"weights": [["ABBV", 0.05], ["PFE", 0.05]]}, "2026-11-24": {"weights": [["TMO", 0.1]]}}
    rep = {"2026-11-17": {"weights": [["ABBV", 0.05], ["PFE", 0.05]]}, "2026-11-24": {"weights": [["BIIB", 0.1]]}}
    got = {t["session"]: t for t in tracking.compare_targets(live, rep)}
    assert got["2026-11-17"]["same"] and not got["2026-11-24"]["same"]
    assert got["2026-11-24"]["only_live"] == ["TMO"] and got["2026-11-24"]["only_replay"] == ["BIIB"]


def test_each_decision_records_the_size_of_the_view_it_ranked():
    market, _ = dr.load_fixture()
    u = decision_universe(DailyData.from_market(market))
    assert set(u) == {"stocks", "members", "tradable"} and all(isinstance(v, int) for v in u.values())
    assert u["tradable"] <= u["stocks"]
    assert set(decision_universe(object())) == {"error"}, "a view it cannot count never stops a decision"


def test_before_the_break_the_replay_trades_only_the_plain_keys():
    market, _ = dr.load_fixture()
    data = DailyData.from_market(market)
    j = int(data.stocks[0])
    data.symbols[j] = data.symbols[j] + "@2026-11-05"  # as a current member's store key reads
    first, last = str(data.dates[-40]), str(data.dates[-1])
    brk = pd.Timestamp(str(data.dates[-20]))
    tracking_report.replay(data, "trend_momentum", "aggressive", 95_000.0, first, last, [brk])
    cut = int(np.searchsorted(data.dates, np.datetime64(brk.date(), "D")))
    assert not data.ok[:cut, j].any() and tracking_report.plain_key("ABBV") and not tracking_report.plain_key(
        "BRK.B@2026-11-05")


def test_the_replay_applies_the_live_views_ticker_boundary_after_the_break():
    """#874 (gate-c-tracking-2026-w49): the live view (live_universe not full_index) never ranks a store key; the
    replay of a session after the break must not either, or its target list is not the journal's."""
    market, _ = dr.load_fixture()
    data = DailyData.from_market(market)
    j = int(data.stocks[0])
    data.symbols[j] = data.symbols[j] + "@2026-11-05"
    first, last = str(data.dates[-40]), str(data.dates[-1])
    brk = pd.Timestamp(str(data.dates[-20]))
    _, targets, _ = tracking_report.replay(data, "trend_momentum", "aggressive", 95_000.0, first, last, [brk],
                                           live_boundary=True)
    assert not data.ok[:, j].any()
    assert all(data.symbols[j] not in tracking.target_names(t) for t in targets.values())


def test_without_the_boundary_a_key_is_tradable_after_the_break():
    market, _ = dr.load_fixture()
    data = DailyData.from_market(market)
    j = int(data.stocks[0])
    data.symbols[j] = data.symbols[j] + "@2026-11-05"
    first, last = str(data.dates[-40]), str(data.dates[-1])
    brk = pd.Timestamp(str(data.dates[-20]))
    before = data.ok[-1, j]
    tracking_report.replay(data, "trend_momentum", "aggressive", 95_000.0, first, last, [brk])
    assert data.ok[-1, j] == before


def test_the_script_writes_the_weekly_page_on_the_fixture(tmp_path, capsys):
    res = tracking_report.main(["--fixture", "--out", str(tmp_path)])
    page = (tmp_path / "trend_momentum.md").read_text()
    js = json.loads((tmp_path / "trend_momentum.json").read_text())
    assert "Gate C tracking" in page and "Stop rule 2 of decision 15 section 11" in page
    assert len(js["segments"]) == 1 and js["segments"][0]["tracking"]["sessions"] >= 20
    t = js["segments"][0]["tracking"]
    assert t["mean_abs_bp"] < 5 and not t["stop_rule_2_fired"]
    assert res["targets"] and all(x["same"] for x in res["targets"]), "the replay reproduces its own target lists"
    capsys.readouterr()


def test_the_committed_page_is_the_placeholder_or_a_written_run():
    """No hand-written number: the committed page is either the placeholder (no number), or what
    `tracking.render` writes, with its JSON beside it for the same day. It used to demand the placeholder only,
    which failed every weekly results pull request of the runner (#1016, gate-c-tracking-2026-w49)."""
    folder = ROOT / "docs" / "research" / "results" / "tracking"
    page = (folder / "trend_momentum.md").read_text()
    if "**Not run yet.**" in page:
        assert " bp" not in page
        return
    m = re.search(r"^Written (\d{4}-\d{2}-\d{2}) by `scripts/tracking_report.py`", page, re.M)
    assert m, "a page with numbers must be the script's own"
    record = json.loads((folder / "trend_momentum.json").read_text())
    assert record["rule"] == "trend_momentum" and record["as_of"] == m.group(1)
