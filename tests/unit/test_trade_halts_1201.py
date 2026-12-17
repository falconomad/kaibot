"""#1201 (audit 4 E-5): the trade-halt feed reader (kaibot.ingest.trade_halts) on recorded samples; no network."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.ingest import trade_halts as th

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "trade_halts"
ROOT = Path(__file__).resolve().parents[2]
ET = ZoneInfo("America/New_York")


def body(name: str) -> bytes:
    return (FIX / name).read_bytes()


def et(h: int, m: int, s: int = 0, d: date = date(2026, 12, 14)) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=ET)


# --- parsing -------------------------------------------------------------------------------------------------------

def test_parse_reads_every_item_and_the_feed_time():
    pub, halts = th.parse_feed(body("tradehalts.xml"))
    assert pub == datetime(2026, 12, 14, 20, 45, tzinfo=UTC)
    assert len(halts) == 9
    first = halts[0]
    assert (first.symbol, first.reason) == ("FMND", "LUDP")
    assert first.halted_at == et(15, 36, 48)
    assert first.resumes_at == et(15, 41, 48)


def test_class_share_symbol_is_written_with_a_dot():
    _, halts = th.parse_feed(body("tradehalts.xml"))
    assert "BRK.B" in {h.symbol for h in halts}
    assert th.normalise_symbol("brk/b") == "BRK.B"


def test_halted_now_means_no_resumption_or_one_in_the_future():
    _, halts = th.parse_feed(body("tradehalts.xml"))
    # FMND: resumed 15:41:48, halted again until 15:48:10; PAUSD until 15:47:30; NEWSX, REGH: no resumption;
    # BRK.B: a date but no trade time; ODDT: an unreadable time counts as halted; BLIV, GMHS resumed
    assert th.current_halts(halts, et(15, 45)) == {"FMND", "PAUSD", "NEWSX", "REGH", "BRK.B", "ODDT"}
    assert th.current_halts(halts, et(15, 50)) == {"NEWSX", "REGH", "BRK.B", "ODDT"}


def test_resumption_exactly_now_is_resumed():
    _, halts = th.parse_feed(body("tradehalts.xml"))
    assert "PAUSD" not in th.current_halts(halts, et(15, 47, 30))


def test_naive_now_is_refused():
    with pytest.raises(ValueError):
        th.current_halts([], datetime(2026, 12, 14, 15, 45))


@pytest.mark.parametrize("raw, why", [
    (b"", "unreadable XML"),
    (b"<rss><channel><item>", "unreadable XML"),
    (b"<feed/>", "not <rss>"),
    (b"<rss version='2.0'/>", "no <channel>"),
    (b'<!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel/></rss>', "unreadable XML"),
])
def test_parse_refuses_what_is_not_the_feed(raw, why):
    with pytest.raises(th.FeedError, match=why):
        th.parse_feed(raw)


def test_parse_refuses_an_item_without_a_symbol():
    raw = (b'<rss xmlns:ndaq="http://www.nasdaqtrader.com/"><channel><pubDate>Mon, 14 Dec 2026 20:45:00 GMT'
           b'</pubDate><item><ndaq:IssueSymbol></ndaq:IssueSymbol></item></channel></rss>')
    with pytest.raises(th.FeedError, match="symbol"):
        th.parse_feed(raw)


def test_parse_skips_an_item_whose_symbol_cannot_be_ours():
    """#1525 (D6-4): an unreadable symbol (a preferred, a unit) is skipped and counted, not a failed feed."""
    raw = (b'<rss xmlns:ndaq="http://www.nasdaqtrader.com/"><channel><pubDate>Mon, 14 Dec 2026 20:45:00 GMT'
           b'</pubDate><item><ndaq:IssueSymbol>not a symbol!</ndaq:IssueSymbol></item></channel></rss>')
    pub, halts, skipped = th.parse_feed_counted(raw)
    assert halts == [] and skipped == ["NOT.A.SYMBOL!"]


# --- status: unknown is never "none halted" ------------------------------------------------------------------------

def test_status_known_from_the_sample():
    s = th.status_from_body(body("tradehalts.xml"), et(15, 45))
    assert s.known and s.halted("FMND") is True and s.halted("brk.b") is True and s.halted("AAPL") is False


@pytest.mark.parametrize("name, why", [
    ("error_page.html", "unreadable"),
    ("numitems_mismatch.xml", "numItems"),
    ("stale.xml", "old"),
])
def test_status_unknown_for_a_bad_body(name, why):
    s = th.status_from_body(body(name), et(15, 45))
    assert not s.known and why in s.why
    assert s.symbols == frozenset() and s.halted("FMND") is None and s.halted("AAPL") is None


def test_empty_but_valid_feed_is_known_and_empty():
    s = th.status_from_body(body("empty.xml"), et(15, 45))
    assert s.known and s.symbols == frozenset() and s.halted("AAPL") is False


def test_feed_without_pubdate_is_unknown():
    raw = b'<rss xmlns:ndaq="http://www.nasdaqtrader.com/"><channel></channel></rss>'
    assert not th.status_from_body(raw, et(15, 45)).known


# --- polling window ------------------------------------------------------------------------------------------------

def test_window_is_0925_to_five_minutes_after_the_close():
    assert not th.in_window(et(9, 24, 59))
    assert th.in_window(et(9, 25))
    assert th.in_window(et(16, 5))
    assert not th.in_window(et(16, 5, 1))
    assert not th.in_window(et(12, 0, d=date(2026, 12, 13)))  # Sunday
    assert not th.in_window(et(12, 0, d=date(2026, 12, 25)))  # Christmas
    assert th.in_window(et(13, 5, d=date(2026, 11, 27))) and not th.in_window(et(13, 6, d=date(2026, 11, 27)))


# --- HaltFeed: at most once a minute, only in the window, never raises ----------------------------------------------

class Fetch:
    def __init__(self, *bodies):
        self.bodies = list(bodies)
        self.calls = 0

    def __call__(self) -> bytes:
        self.calls += 1
        b = self.bodies.pop(0) if len(self.bodies) > 1 else self.bodies[0]
        if isinstance(b, Exception):
            raise b
        return b


def test_feed_fetches_at_most_once_a_minute():
    f = Fetch(body("tradehalts.xml"))
    feed = th.HaltFeed(fetch=f)
    t = et(15, 45)
    a = feed.read(t)
    b = feed.read(t + timedelta(seconds=30))
    assert f.calls == 1 and a == b and a.known
    feed.read(t + timedelta(seconds=60))
    assert f.calls == 2


def test_feed_never_fetches_outside_the_window():
    f = Fetch(body("tradehalts.xml"))
    feed = th.HaltFeed(fetch=f)
    s = feed.read(et(8, 0))
    assert f.calls == 0 and not s.known
    assert not feed.read(et(12, 0, d=date(2026, 12, 13))).known and f.calls == 0


def test_feed_down_is_unknown_and_not_retried_within_the_minute():
    f = Fetch(OSError("connection refused"), body("tradehalts.xml"))
    feed = th.HaltFeed(fetch=f)
    t = et(15, 45)
    s = feed.read(t)
    assert not s.known and s.halted("FMND") is None
    assert not feed.read(t + timedelta(seconds=10)).known and f.calls == 1
    assert feed.read(t + timedelta(seconds=61)).known and f.calls == 2


def test_known_result_is_dropped_when_the_next_read_fails():
    f = Fetch(body("tradehalts.xml"), OSError("down"))
    feed = th.HaltFeed(fetch=f)
    t = et(15, 45)
    assert feed.read(t).known
    assert not feed.read(t + timedelta(seconds=61)).known  # never the old list as if it were current


def test_naive_time_is_unknown_not_an_error():
    assert not th.HaltFeed(fetch=Fetch(b"")).read(datetime(2026, 12, 14, 15, 45)).known


# --- the real fetch path: budget, header, one attempt (http.get replaced, no socket) --------------------------------

class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        raise AssertionError("the halt fetch must never wait for the budget")


def test_fetch_uses_the_budget_without_waiting_and_names_kaibo(monkeypatch):
    from kaibot.common import http

    seen = []

    def fake_get(url, **kw):
        seen.append((url, kw))
        return http.Response(200, {}, body("tradehalts.xml"))

    monkeypatch.setattr(http, "get", fake_get)
    clock = FakeClock()
    budget = Budget(th.SOURCE, BudgetSpec(((1, 60.0),), 60.0), clock)
    assert th._fetch(budget) == body("tradehalts.xml")
    url, kw = seen[0]
    assert url == "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
    assert "kaibo" in kw["headers"]["User-Agent"] and kw["attempts"] == 1 and kw["source"] == th.SOURCE
    clock.t += 30  # inside the minute: no slot, no request, no sleep
    with pytest.raises(th.FeedError, match="budget"):
        th._fetch(budget)
    assert len(seen) == 1
    clock.t += 31
    th._fetch(budget)
    assert len(seen) == 2


def test_sources_yaml_budget_is_one_a_minute():
    doc = yaml.safe_load((ROOT / "config" / "sources.yaml").read_text())
    src = next(v[th.SOURCE] for v in doc.values() if th.SOURCE in v)
    assert src["min_seconds_between_requests"] >= 60 and src["budget_per_min"] == 1
    assert src["licence"]["engine"] is True
    from kaibot.common.ratelimit import load_specs
    spec = load_specs(ROOT / "config" / "sources.yaml")[th.SOURCE]
    assert spec.min_interval >= 60


# --- #1507: the budget slot with a clock that moves between reads (the live clock always does) ---------------------

class TickingClock(FakeClock):
    """Advances a little on every read, like time.monotonic between `_fetch` reading `latest` and `reserve`."""

    def monotonic(self):
        self.t += 0.001
        return self.t


def _ok_get(monkeypatch, seen):
    from kaibot.common import http

    def fake_get(url, **kw):
        seen.append(url)
        return http.Response(200, {}, body("tradehalts.xml"))

    monkeypatch.setattr(http, "get", fake_get)


def test_fetch_gets_a_slot_with_the_real_monotonic_clock(monkeypatch):
    from kaibot.common.ratelimit import SystemClock

    seen = []
    _ok_get(monkeypatch, seen)
    budget = Budget(th.SOURCE, BudgetSpec(((1, 60.0),), 60.0), SystemClock())
    assert th._fetch(budget) == body("tradehalts.xml")  # a fresh budget: the first fetch is sent
    with pytest.raises(th.FeedError, match="budget"):
        th._fetch(budget)  # a second inside the minute: refused, no request
    assert len(seen) == 1


def test_fetch_gets_a_slot_when_the_clock_advances_between_reads(monkeypatch):
    seen = []
    _ok_get(monkeypatch, seen)
    clock = TickingClock()
    budget = Budget(th.SOURCE, BudgetSpec(((1, 60.0),), 60.0), clock)
    th._fetch(budget)
    for gap in (1.0, 30.0, 58.0):  # anywhere inside the minute: no slot, and no sleep (TickingClock.sleep raises)
        clock.t = 1000.0 + gap
        with pytest.raises(th.FeedError, match="budget"):
            th._fetch(budget)
    assert len(seen) == 1
    clock.t = 1000.0 + 61.0
    th._fetch(budget)
    assert len(seen) == 2


def test_fresh_feed_with_the_real_budget_gives_a_known_status(monkeypatch):
    from kaibot.common.ratelimit import SystemClock

    seen = []
    _ok_get(monkeypatch, seen)
    budget = Budget(th.SOURCE, BudgetSpec(((1, 60.0),), 60.0), SystemClock())
    feed = th.HaltFeed(budget=budget)  # the live path: th._fetch with a real budget, only http.get replaced
    s = feed.read(et(15, 45))  # a session day, inside the window and the feed's age limit
    assert s.known, s.why
    assert len(seen) == 1
