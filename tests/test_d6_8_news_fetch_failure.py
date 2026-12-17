"""D6-8 (#1529, audit 6): a failed news fetch must not read as a quiet day.

Before: `NewsDesk.poll` logged the fetch error and ingested nothing, returned the same counts as a day without news,
and `evidence_pack` said `complete: True`; the pre-open review was shown "no news" for a stock whose bad news was
never fetched. Now the poll says `fetch_ok: False`, and the pack of such a symbol is `complete: False`,
`fetch_failed: True` until a fetch of it succeeds again (or one succeeded just before: the engine's poller).
"""

from datetime import UTC, datetime, timedelta

from fakes import Clock, FakeStore
from test_news_poll import FakeNews, art, make

from kaibot.engine.m3glue import LockedDesk, make_preopen_evidence
from kaibot.news import NewsDesk

T0 = datetime(2026, 11, 19, 13, 30, tzinfo=UTC)
REVIEW = datetime(2026, 11, 19, 20, 50, tzinfo=UTC)  # 15:50 ET


def _desk(articles=()):
    clock = Clock(T0)
    src = FakeNews(articles)
    return NewsDesk(FakeStore(), source=src, clock=clock), src, clock


def test_d6_8_a_failed_fetch_is_reported_by_poll_and_marks_the_pack_incomplete():
    desk, src, clock = _desk([art("ZED guidance cut", sym="ZED")])
    src.fail = True
    out = desk.poll(["ZED", "ACME"], timedelta(hours=72))
    assert out["fetch_ok"] is False and out["fetch_failed"] == ["ZED", "ACME"] and out["fetched"] == 0
    pack = desk.evidence_pack("ZED", None, clock.t)
    assert pack["complete"] is False and pack["fetch_failed"] is True and pack["items"] == []


def test_d6_8_a_quiet_day_stays_complete():
    desk, src, clock = _desk()
    out = desk.poll(["ZED"], timedelta(hours=72))
    assert out["fetch_ok"] is True and out["fetch_failed"] == []
    pack = desk.evidence_pack("ZED", None, clock.t)
    assert pack["complete"] is True and pack["fetch_failed"] is False


def test_d6_8_a_later_successful_fetch_clears_the_failure():
    desk, src, clock = _desk([art("ZED guidance cut", sym="ZED")])
    src.fail = True
    desk.poll(["ZED"], timedelta(hours=72))
    clock.t = T0 + timedelta(minutes=5)
    src.fail = False
    assert desk.poll(["ZED"], timedelta(hours=72))["fetch_ok"] is True
    pack = desk.evidence_pack("ZED", None, clock.t)
    assert pack["complete"] is True and [i["headline"] for i in pack["items"]] == ["ZED guidance cut"]


def test_d6_8_a_failure_after_the_pack_time_does_not_reach_back():
    desk, src, clock = _desk()
    clock.t = T0 + timedelta(hours=1)
    src.fail = True
    desk.poll(["ZED"])
    assert desk.evidence_pack("ZED", None, T0)["complete"] is True
    assert desk.evidence_pack("ZED", None, clock.t)["complete"] is False


def test_d6_8_the_sector_etfs_failed_fetch_marks_the_pack_too():
    desk, src, clock = _desk()
    desk.poll(["ZED"])
    src.fail = True
    desk.poll(["XLF"])
    assert desk.evidence_pack("ZED", None, clock.t)["complete"] is True
    assert desk.evidence_pack("ZED", "XLF", clock.t)["complete"] is False


def test_d6_8_the_preopen_review_gets_no_news_list_for_a_stock_whose_fetch_failed():
    # nothing fetched it before: its news is unknown, so it is left out (as for a failed store read), not shown as []
    desk, src, clock = _desk([art("ZED guidance cut", sym="ZED")])
    src.fail = True
    clock.t = REVIEW
    ev = make_preopen_evidence(LockedDesk(desk))(["ZED"], REVIEW)
    assert "ZED" not in ev


def test_d6_8_the_review_keeps_the_pollers_news_when_the_poller_fetched_just_before():
    p, st, src, clock, locked = make([art("ZED guidance cut", sym="ZED")], symbols=(), planned=("ZED",))
    clock.t = REVIEW - timedelta(minutes=5)
    p.poll_once()  # the engine's poller, every 5 minutes by day
    src.fail = True
    clock.t = REVIEW
    locked.desk.source = src
    ev = make_preopen_evidence(locked)(["ZED"], REVIEW)
    assert [i["headline"] for i in ev["ZED"]] == ["ZED guidance cut"]


def test_d6_8_the_review_does_not_trust_hours_old_news_when_its_own_fetch_fails():
    p, st, src, clock, locked = make([art("ZED guidance cut", sym="ZED")], symbols=(), planned=("ZED",))
    p.poll_once()  # 13:30 UTC, then the poller stops (failing) for seven hours
    src.fail = True
    clock.t = REVIEW
    locked.desk.source = src
    assert "ZED" not in make_preopen_evidence(locked)(["ZED"], REVIEW)


def test_d6_8_the_pollers_own_failure_marks_the_symbol():
    p, st, src, clock, locked = make([art("ZED guidance cut", sym="ZED")], symbols=(), planned=("ZED",))
    src.fail = True
    p.poll_once()
    assert locked.desk.fetch_failed("ZED", clock.t) is True
    clock.t = T0 + timedelta(minutes=10)
    src.fail = False
    p.poll_once()
    assert locked.desk.fetch_failed("ZED", clock.t) is False
