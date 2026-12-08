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


# ---------------------------------------------------------------- #874: the check on the journal's holdings


def _fixture_run():
    market, _ = dr.load_fixture()
    data = DailyData.from_market(market)
    first, last = str(data.dates[-60]), str(data.dates[-1])
    _, free, _ = tracking_report.replay(data, "trend_momentum", "aggressive", 95_000.0, first, last, [])
    return data, free


def _journal_body(data, free: dict, session: str, held: dict) -> dict:
    """An `md_decision` body as the live path writes it: the decision core on the same view, with the live book."""
    from datetime import date

    from kaibot.engine.daily import decide_after_close
    from kaibot.engine.live_daily import target_to_json
    from kaibot.strategies import momentum as mom

    fill = date.fromisoformat(free[session]["session"])
    tl = decide_after_close(mom.VERSIONS["trend_momentum"], data, data.index_of(date.fromisoformat(session)), fill,
                            held)
    return {"session": session, "fill_session": str(fill), "decided_at": "2024-01-24T11:55:09+00:00", "late": True,
            "held": held, "target": target_to_json(tl)}


def test_a_book_the_venue_left_short_is_checked_on_the_journals_book():
    """24 Nov 2026: the paper venue left 23 of the 18 Nov market-on-close buys unfilled, SimBroker filled all, so the
    free-running replay's list carried names the live book never held (with the market filter off, live could not
    buy them back). The check decides on the journal's book; the free run's held-only names are reported."""
    data, free = _fixture_run()
    session = next(s for s, t in free.items() if len(t["features"]["keep"]) >= 2)
    keep = free[session]["features"]["keep"]
    body = _journal_body(data, free, session, {keep[0]: 10.0})  # the live book got only the first name
    live = {session: body["target"]}
    checked = tracking_report.decide_on_live_holdings(data, "trend_momentum", {session: body})
    assert tracking.compare_targets(live, checked)[0]["same"]
    f = tracking.compare_targets(live, {session: free[session]})[0]
    assert f["held_only_replay"] == sorted(keep[1:]) and not f["held_only_live"]


def test_the_check_reports_how_many_stocks_each_side_ranked():
    data, free = _fixture_run()
    session = next(iter(free))
    body = _journal_body(data, free, session, {})
    t = body["target"]
    t["features"]["ranked"] -= 3  # a decision taken while the store refresh was still running ranks fewer stocks
    row = tracking.compare_targets({session: t}, {session: free[session]})[0]
    assert row["ranked_live"] == row["ranked_replay"] - 3
    page = tracking.render("trend_momentum", {"id": 1}, [], [row], "2024-02-21", decided={session: "x UTC (late)"})
    assert f"| {row['ranked_live']} / {row['ranked_replay']} |" in page and "x UTC (late)" in page


def test_a_journalled_session_the_view_lacks_is_not_compared():
    data, free = _fixture_run()
    body = {"session": "1999-01-04", "fill_session": "1999-01-05", "held": {}}
    assert tracking_report.decide_on_live_holdings(data, "trend_momentum", {"1999-01-04": body}) == {}


def test_every_name_of_a_difference_is_printed():
    """The w50 page cut 24 Nov's 19 replay-only names to 12."""
    names = [f"N{i:02d}" for i in range(19)]
    row = {"session": "2026-11-24", "same": False, "names_live": 6, "names_replay": 25, "only_live": [],
           "only_replay": names, "ranked_live": 268, "ranked_replay": 268, "held_only_live": [],
           "held_only_replay": names}
    page = tracking.render("trend_momentum", {"id": 1}, [], [row], "2026-12-07", free_run=[row])
    assert all(n in page for n in names)
    assert "The free-running replay's target lists" in page
    assert tracking_report.decided_note({"decided_at": "2026-11-25T16:05:10.9+00:00",
                                                            "late": True}) == "2026-11-25 16:05 UTC (late)"


def test_a_buy_only_one_side_makes_is_placed_at_the_band_edge_or_inside_it():
    """17 Nov (MAR, TSLA) and 1 Dec (DG): the replay-only buys are its last ones when live's band ended earlier."""
    live = {"features": {"buy": ["A", "B", "C"], "ranked": 265}, "weights": [["A", 1], ["B", 1], ["C", 1]]}
    edge = {"features": {"buy": ["A", "B", "C", "MAR", "TSLA"], "ranked": 271},
            "weights": [[n, 1] for n in ("A", "B", "C", "MAR", "TSLA")]}
    inside = {"features": {"buy": ["A", "DG", "B", "C"], "ranked": 268},
              "weights": [[n, 1] for n in ("A", "DG", "B", "C")]}
    rows = tracking.compare_targets({"e": live, "i": live, "s": live}, {"e": edge, "i": inside, "s": live})
    got = {r["session"]: r["edge"] for r in rows}
    assert got == {"e": "band edge", "i": "inside the band", "s": None}
