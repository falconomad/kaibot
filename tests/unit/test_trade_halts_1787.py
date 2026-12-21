"""#1787 (halt_feed fuzz finding of PR #1765, T6-12): a halt feed body that cannot be decoded, or that declares an
encoding Python or expat cannot use, is one unreadable read: `HaltFeed.read` returns an unknown status, counts it
(`unreadable_reads` in the heartbeat's `halts` block) and never raises (it would stop the send loop).
Recorded-style bodies only; no network."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from kaibot.ingest import trade_halts as th

ET = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 14, 20, 46, tzinfo=UTC)  # 15:46 ET, inside the window (the fuzz target's HALT_NOW)
FEED = (b'<rss version="2.0" xmlns:ndaq="http://www.nasdaqtrader.com/"><channel><title>halts</title>'
        b"<pubDate>Mon, 14 Dec 2026 20:45:00 GMT</pubDate><ndaq:numItems>0</ndaq:numItems></channel></rss>")


def decl(enc: bytes) -> bytes:
    return b'<?xml version="1.0" encoding="' + enc + b'"?>'


# The fuzz corpus input of PR #1765 (tests/fuzz/corpus/halt_feed/unknown-encoding-1787 without its mode byte 0).
CORPUS_1787 = b'<?xml version="1.0" encoding="utf-3"?><rss/>'

ODD = {
    "corpus-unknown-encoding-1787": CORPUS_1787,
    "unknown-encoding-full-feed": decl(b"no-such-codec") + FEED,
    "bytes-to-bytes-codec-rot13": decl(b"rot13") + FEED,  # LookupError: "not a text encoding"
    "bytes-to-bytes-codec-base64": decl(b"base64") + FEED,
    "windows-only-codec-mbcs": decl(b"mbcs") + FEED,
    "very-long-encoding-name": decl(b"a" * 5000) + FEED,
    "multi-byte-codec-shift_jis": decl(b"shift_jis") + FEED,
    "codec-with-odd-errors-idna": decl(b"idna") + FEED,
    "codec-named-undefined": decl(b"undefined") + FEED,
    "empty-encoding": decl(b"") + FEED,
    "nul-in-encoding": decl(b"utf\x00-8") + FEED,
    "utf16-declared-ascii-body": decl(b"utf-16") + FEED,
    "utf16-bom-utf8-declared": "\ufeff".encode("utf-16-le") + decl(b"utf-8").decode().encode("utf-16-le") + FEED,
    "invalid-utf8-bytes": decl(b"utf-8") + b"<rss>\xff\xfe\xfa</rss>",
}


@pytest.mark.parametrize("name", sorted(ODD))
def test_1787_an_undecodable_or_oddly_declared_feed_is_unknown_never_raises(name):
    st = th.HaltFeed(fetch=lambda: ODD[name]).read(NOW)
    assert not st.known and st.unreadable, (name, st)
    assert st.halted("FMND") is None and st.symbols == frozenset()
    assert len(st.why) <= th.MAX_WHY, "a 5000-letter encoding name must not land in the heartbeat whole"


@pytest.mark.parametrize("name", sorted(ODD))
def test_1787_parse_feed_raises_only_feed_error(name):
    with pytest.raises(th.FeedError):
        th.parse_feed(ODD[name])


def test_1787_the_corpus_input_is_one_counted_unreadable_read():
    feed = th.HaltFeed(fetch=lambda: CORPUS_1787)
    st = feed.read(NOW)
    assert not st.known and "unreadable" in st.why and "utf-3" in st.why
    hb = feed.status(NOW)
    assert hb["state"] == "unknown" and hb["known"] is False and hb["unreadable_reads"] == 1
    feed.read(NOW + timedelta(seconds=30))  # inside MIN_GAP: the last result, no new fetch, not counted again
    assert feed.status(NOW)["unreadable_reads"] == 1
    feed.read(NOW + timedelta(seconds=61))
    assert feed.status(NOW)["unreadable_reads"] == 2


def test_1787_unreadable_reads_count_toward_the_unknown_alarm_and_reset_each_session():
    feed = th.HaltFeed(fetch=lambda: CORPUS_1787, alarm_after=timedelta(minutes=10))
    for minute in range(12):
        feed.poll(NOW - timedelta(minutes=20) + timedelta(minutes=minute))
    assert [k for k, _ in feed.take_events()] == ["halt_feed_unknown"]
    nxt = datetime(2026, 12, 15, 15, 0, tzinfo=ET)
    assert th.in_window(nxt) and nxt.date() == date(2026, 12, 15)
    assert feed.poll(nxt)["unreadable_reads"] == 1  # a new session starts the count again


def test_1787_a_readable_but_stale_feed_is_unknown_and_not_unreadable():
    stale = FEED.replace(b"20:45:00", b"20:15:00")  # 31 minutes before NOW
    feed = th.HaltFeed(fetch=lambda: stale)
    st = feed.read(NOW)
    assert not st.known and not st.unreadable and "old" in st.why
    assert feed.status(NOW)["unreadable_reads"] == 0


def test_1787_a_good_feed_is_still_known():
    feed = th.HaltFeed(fetch=lambda: decl(b"utf-8") + FEED)
    st = feed.read(NOW)
    assert st.known and not st.unreadable and st.halted("FMND") is False


@pytest.mark.parametrize("err", [LookupError("unknown encoding: x"), RuntimeError("boom"), RecursionError("deep"),
                                 SyntaxError("ElementTree ParseError is a SyntaxError")])
def test_1787_any_error_while_parsing_is_an_unreadable_read(monkeypatch, err):
    def bad(*_a, **_k):
        raise err
    monkeypatch.setattr(th.safexml, "fromstring", bad)
    with pytest.raises(th.FeedError):
        th.parse_feed(FEED)
    feed = th.HaltFeed(fetch=lambda: FEED)
    st = feed.read(NOW)
    assert not st.known and st.unreadable and type(err).__name__ in st.why
    assert feed.status(NOW)["unreadable_reads"] == 1


@pytest.mark.parametrize("body", [None, "a str, not bytes", 42])
def test_1787_a_fetch_that_returns_no_bytes_is_unknown_never_raises(body):
    feed = th.HaltFeed(fetch=lambda: body)
    st = feed.read(NOW)
    assert not st.known and st.halted("FMND") is None
