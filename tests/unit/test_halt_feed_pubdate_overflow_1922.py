"""#1922 (nightly fuzzing, halt_feed): on CPython 3.13.14 (CI) a pubDate with a huge offset makes
email.utils.parsedate_to_datetime raise OverflowError (newer patch releases raise ValueError), and it escaped
parse_feed. Any body the parser cannot take is a FeedError (one unreadable read), never another exception."""
import email.utils

import pytest

from kaibot.ingest import trade_halts as th

BODY = b"<rss><channel><pubDate>Mon, 21 Dec 2026 15:00:00 +9999999999999999999999999</pubDate></channel></rss>"


def test_an_overflowing_pubdate_is_an_unreadable_feed(monkeypatch):
    def overflow(_raw):
        raise OverflowError("Python int too large to convert to C long")

    monkeypatch.setattr(email.utils, "parsedate_to_datetime", overflow)
    with pytest.raises(th.FeedError, match="unreadable pubDate"):
        th.parse_feed(BODY)


def test_the_same_body_unpatched_is_also_an_unreadable_feed():
    with pytest.raises(th.FeedError, match="unreadable pubDate"):
        th.parse_feed(BODY)
