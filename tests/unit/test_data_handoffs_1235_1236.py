"""Hand-offs of the data lane to the engine (#1235, #1236, audit 4 D4-7), on the live daily path's loader:

- #1235: the fetch marker says how many live keys hold session k (`live`, `holding`) and which were recorded without
  it (`missing`, halted or late). The loader reads those numbers: a marker for k whose holding share is below
  MIN_COVERAGE is not ready (no decision), and the view carries the marker's coverage (`notes["fetch"]`).
- #1236: the marker's `fingerprint` (the store's sha256 at the end of the fetch) is on the view, and the decision
  record and event carry it (the data each decision was taken on).
- D4-7: the wide view's membership is loaded for the view's last session, never for the clock's date.
Written before the change."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, time

import pytest
from test_live_daily import I0, NY, _stamped_store

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData
from kaibot.ingest import daily_bars as db


@pytest.fixture(scope="module")
def data() -> DailyData:
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


def _cov(day, live, holding, missing=()):
    return {"session": str(day), "live": live, "holding": holding, "ended": 0,
            "missing": [{"key": k, "last": "x", "asks": 3, "reason": "no bar (halted or late)"} for k in missing]}


def test_the_view_carries_the_markers_coverage_and_fingerprint(tmp_path, data):
    uni, _ = _stamped_store(tmp_path)
    day = data.day(I0 + 7)
    late = datetime.combine(day, time(20, 16), NY).astimezone(UTC)
    db.write_complete(tmp_path / "daily", day, late, 10, _cov(day, 100, 99, ["ZZZ"]), "ab" * 32)
    view = ld.StoreLoader(tmp_path, uni, mode="today")(day, late)
    f = view.notes["fetch"]
    assert f == {"through": str(day), "session": str(day), "live": 100, "holding": 99, "missing": ["ZZZ"],
                 "fingerprint": "ab" * 32}


def test_a_marker_whose_holding_share_is_too_low_is_not_ready(tmp_path, data):
    uni, _ = _stamped_store(tmp_path)
    day = data.day(I0 + 7)
    late = datetime.combine(day, time(20, 16), NY).astimezone(UTC)
    db.write_complete(tmp_path / "daily", day, late, 10, _cov(day, 100, 90), "cd" * 32)
    loader = ld.StoreLoader(tmp_path, uni, mode="today")
    why = loader.available(day, late)
    assert why and "90 of 100" in why
    with pytest.raises(ld.DataNotReady, match="90 of 100"):
        loader(day, late)


def test_a_marker_without_coverage_reads_as_before(tmp_path, data):
    uni, _ = _stamped_store(tmp_path)
    day = data.day(I0 + 7)
    late = datetime.combine(day, time(20, 16), NY).astimezone(UTC)
    db.write_complete(tmp_path / "daily", day, late, 10)
    view = ld.StoreLoader(tmp_path, uni, mode="today")(day, late)
    assert view.notes["fetch"] == {"through": str(day)}
    assert ld.fetch_record(view) == {"through": str(day)}


def test_no_marker_no_fetch_note(tmp_path, data):
    uni, _ = _stamped_store(tmp_path)
    day = data.day(I0 + 7)
    late = datetime.combine(day, time(20, 16), NY).astimezone(UTC)
    view = ld.StoreLoader(tmp_path, uni, mode="today")(day, late)
    assert "fetch" not in view.notes and ld.fetch_record(view) is None


def test_the_wide_view_loads_the_membership_of_its_last_session(tmp_path, data, monkeypatch):
    from kaibot.ingest import sp500_pit

    seen = []
    real = sp500_pit.Membership.load.__func__

    def load(cls, *a, **kw):
        seen.append(kw.get("today"))
        return real(cls, *a, **kw)

    monkeypatch.setattr(sp500_pit.Membership, "load", classmethod(load))
    day = data.day(I0 + 7)
    uni, _ = _stamped_store(tmp_path)
    # the fixture store is not an index store; only the date asked for counts here
    with contextlib.suppress(SystemExit, ValueError, FileNotFoundError, KeyError):
        dr.load_store(tmp_path, uni, "pit", str(data.day(I0)), str(day), today=day)
    assert seen and seen[0] == day
