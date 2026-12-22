"""Audit 6 S6-30 (#1573) and S6-31 (#1574): the weekly Gate C tracking job on the full-index live universe, and its
alarm when the replay covers fewer sessions than the paper record.

S6-30: since 9 Dec 2026 (`multi_day.live_universe: full_index`) the live view names a store key (SYMBOL@ASOF) by its
ticker, so the journal's holdings and target lists name tickers. The tracking replay read the store with its raw keys,
and the acceptance check looked a held ticker up in that view: KeyError, before any page was written.
S6-31: stop rule 2 is judged on the sessions both series have; a replay that stopped short (the runner's store stopped
getting new days) left the newest live sessions out, and the alarm said nothing."""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData
from kaibot.evaluation import tracking

sys.path.insert(0, str(ROOT / "scripts"))
import tracking_report as tr  # noqa: E402

KEY, TICKER, COMPANY = "P05@2023-11-01", "P05", "C05"
NARROW, WIDE = "2023-12-26", "2024-01-09"  # two weekly decision sessions of the fixture


class Ms:
    """The two membership reads `live_daily.widen` makes, for one keyed company of the fixture."""

    def company_of_store_key(self, key, day):
        return COMPANY if key in (KEY, TICKER) else None

    def ticker_on(self, company, day):
        return TICKER if company == COMPANY else None

    def universe_ticker(self, company):
        return None


def keyed_view() -> DailyData:
    """The committed fixture with one stock held in the store under a key, as about 210 index members are."""
    m, _ = dr.load_fixture()
    data = DailyData.from_market(m)
    j = data.col(TICKER)
    data.symbols[j] = KEY
    data.sector[KEY] = data.sector.pop(TICKER)
    data._col = {s: i for i, s in enumerate(data.symbols)}
    return data


def decisions(held: dict, **extra) -> dict:
    d = {s: {"fill_session": str(f), "held": held, "universe": {"tradable": 30, **u}, **extra}
         for s, f, u in ((NARROW, "2023-12-27", {}), (WIDE, "2024-01-10", {"universe": "full_index"}))}
    return d


def test_s6_30_a_held_ticker_the_store_keeps_under_a_key_is_found_after_the_live_boundary():
    data = keyed_view()
    ok_before = data.ok[:, data.col(KEY)].copy()
    dec = decisions({TICKER: 10.0, "P01": 5.0})
    raw: dict = {}  # the raw view: a KeyError here stopped the weekly job before any page (S6-30)
    assert tr.decide_on_live_holdings(keyed_view(), "trend_momentum", {WIDE: dec[WIDE]}, raw) == {}
    assert TICKER in raw[WIDE]
    assert tr.wide_from(dec) == WIDE
    info = tr.apply_live_boundary(data, dec, Ms(), {}, {})
    assert info["wide_from"] == WIDE and info["renamed"] == 1 and KEY not in data._col
    j = data.col(TICKER)
    cut = data.index_of(pd.Timestamp(WIDE).date())
    assert not data.ok[:cut, j].any(), "before the switch the live view was narrow: the key was never tradable"
    assert (data.ok[cut:, j] == ok_before[cut:]).all(), "from the switch on it trades under its ticker"
    skipped: dict = {}
    got = tr.decide_on_live_holdings(data, "trend_momentum", dec, skipped)
    assert set(got) == {NARROW, WIDE} and skipped == {}
    assert all("@" not in n for t in got.values() for n in tracking.target_names(t))


def test_s6_30_a_holding_the_view_lacks_skips_and_names_the_session_instead_of_stopping():
    data = keyed_view()
    dec = decisions({"NEWCO": 10.0, "P01": 5.0})
    tr.apply_live_boundary(data, dec, Ms(), {}, {})
    skipped: dict = {}
    got = tr.decide_on_live_holdings(data, "trend_momentum", dec, skipped)
    assert got == {} and set(skipped) == {NARROW, WIDE} and "NEWCO" in skipped[WIDE]
    # a name the live engine itself found outside its view (audit 3 E-2) is sold, as live, not a reason to skip
    skipped = {}
    got = tr.decide_on_live_holdings(data, "trend_momentum", decisions({"NEWCO": 10.0, "P01": 5.0},
                                                                       outside_view={"NEWCO": "no daily prices"}),
                                     skipped)
    assert skipped == {} and set(got) == {NARROW, WIDE}
    assert "NEWCO" in dict(got[WIDE]["sell"])


def test_s6_30_a_record_without_a_full_index_decision_keeps_the_narrow_view():
    data = keyed_view()
    dec = decisions({"P01": 5.0})
    dec[WIDE]["universe"].pop("universe")
    info = tr.apply_live_boundary(data, dec, None, None, None)
    assert info["wide_from"] is None and not data.ok[:, data.col(KEY)].any()


def series(n: int, off_from: int) -> tuple[pd.Series, pd.Series]:
    idx = pd.bdate_range("2026-11-16", periods=n)
    live = pd.Series(np.r_[np.zeros(off_from), np.full(n - off_from, 0.01)], index=idx)
    return live, pd.Series(0.0, index=idx)


def test_s6_31_the_alarm_rings_when_the_replay_stops_before_the_record():
    live, rep = series(40, 20)
    whole = tracking.tracking(live, rep)
    assert whole["stop_rule_2_fired"]
    short = tracking.tracking(live, rep.iloc[:20])
    assert not short["stop_rule_2_fired"] and len(short["missing_in_replay"]) == 20
    day = live.index[-1].date()
    late = f"{day + pd.Timedelta(days=2)}T12:00:00+00:00"  # every session's prices were due (#1972)
    page = {"written": str(day), "written_at": late,
            "pooled": {k: short[k] for k in ("stop_rule_2_fired", "judged", "longest_breach",
                                                                   "sessions", "missing_in_replay")}}
    got = tracking.alarm(page, day)
    assert got and "misses 20" in got and "2026-12-14 to 2027-01-08" in got
    none = tracking.tracking(live, rep.iloc[:0])
    assert not none["judged"]
    assert "misses 40" in tracking.alarm({"written": str(day), "written_at": late, "pooled": none}, day)
    # a replay that covers every session (gap sessions aside) is no alarm; a page from before S6-31 is read as before
    live.iloc[5] = np.nan
    ok = tracking.tracking(live.iloc[:20], rep)
    assert ok["gap_sessions"] and tracking.coverage_gap(ok) is None
    assert tracking.alarm({"written": str(day), "pooled": {"stop_rule_2_fired": False}}, day) is None


def test_s6_31_the_report_carries_the_gap_and_the_script_fails_after_writing_the_page(tmp_path, monkeypatch):
    live, rep = series(30, 30)
    res = tr.report({"id": 1, "label": "t", "level": "aggressive", "amount_usd": 95000, "started_on": "2026-11-16"},
                    live, rep.iloc[:25], {}, {}, [], {}, str(live.index[-1].date()), [],
                    at=(live.index[-1] + pd.Timedelta(days=2)).tz_localize("UTC").to_pydatetime())
    assert len(res["pooled"]["missing_in_replay"]) == 5
    assert "**Alarm: the replay covers 25 sessions but misses 5" in res["page"]
    assert tracking.alarm(res, live.index[-1].date()).startswith("tracking: the replay covers 25 sessions")
    monkeypatch.setattr(tr, "report", lambda *a, **k: res)
    with pytest.raises(SystemExit, match="does not cover the paper record"):
        tr.main(["--fixture", "--out", str(tmp_path)])
    assert (tmp_path / "trend_momentum.md").read_text() == res["page"]
