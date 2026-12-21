"""Trading halts now: Nasdaq Trader's public trade-halt RSS feed (#1201, audit 4 E-5).

Why: the pre-send quote gate (`engine.execution.PreSendGate.check(halted=...)`) had no halt flag; Alpaca's free IEX
snapshot and quote carry no trading status (lane engine4's check on #1201), so a halt was seen only as a quote older
than 300 s. Nasdaq Trader publishes the halts and pauses of all US-listed stocks (Nasdaq-listed and other
exchange-listed) as a free RSS feed, no key:

    https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts

Nasdaq's page (Trader.aspx?id=TradeHaltRSS): "Data is updated, each trading day once a minute. Please do not query
the data more than once a minute." Terms: docs/data/trade_halts.md.

What it reads, and nothing more: that one URL, at most once every 60 s (`config/sources.yaml`
`market_data.nasdaq_trader_halts`: `min_seconds_between_requests: 60`), only between 09:25 ET and five minutes after
the close of an NYSE session (16:05, 13:05 on an early close), with a User-Agent naming kaibo. A call outside that
window, or sooner than 60 s after the last attempt, fetches nothing. A request never waits for the budget and is
never retried inside a call (one attempt, 5 s timeout): the engine's next pass asks again.

What it returns: a `HaltStatus`. `known` is False ("unknown") when the feed could not be fetched, is not the RSS
we expect, is older than `MAX_FEED_AGE`, its item count disagrees with `ndaq:numItems`, an item has no symbol at
all, most items have a symbol we cannot read (a layout change), or we are outside the window. It is never "none
halted" because of a failure: an unknown status means the caller keeps today's behaviour. A halt counts as current
when its resumption trade time is missing, or is later than now (US/Eastern, the feed's own clock); a halt whose
resumption cannot be read counts as current.

Item fields (Nasdaq's "Data Fields & Definitions", Trader.aspx?id=TradeHaltCodes; seen in the feed on 14 Dec 2026):
`ndaq:HaltDate` (MM/DD/YYYY), `ndaq:HaltTime` (HH:MM:SS[.mmm]), `ndaq:IssueSymbol`, `ndaq:IssueName`,
`ndaq:Market`, `ndaq:ReasonCode`, `ndaq:PauseThresholdPrice`, `ndaq:ResumptionDate`, `ndaq:ResumptionQuoteTime`,
`ndaq:ResumptionTradeTime`; the namespace is `http://www.nasdaqtrader.com/`. Empty fields are empty elements.

The body is untrusted: it is parsed with `common.safexml` (no DTD or entities), at most `MAX_BYTES`, and only the
fields above are read. Symbols are checked against a fixed pattern; a space or slash class separator ("BRK B",
"BRK/B") is written with a dot, as Alpaca writes it ("BRK.B").

#1525 (audit 6, D6-4): the feed lists every US halt, preferreds, warrants, rights and units included (`BAC-L`,
`ABC+`, `GS$A`, a ticker longer than seven letters). Such a symbol cannot be one of ours, so its item is skipped and
counted (`HaltStatus.skipped`), not a reason to call the whole feed unknown: before, one preferred's pause made the
halt check "unknown" for every stock until the close. An item with no symbol at all, or a feed where more than
`MAX_SKIPPED_SHARE` of the items (and at least `MIN_SKIPPED_FOR_LAYOUT`) are unreadable, still makes it unknown: that
looks like a changed layout, never "none halted".

`HaltFeed` also keeps the feed's health for the engine's heartbeat and Health page (`status()`, `take_events()`,
the news poller's shape): `halt_feed_unknown` once per session when the status has been unknown for
`UNKNOWN_ALARM` inside the window, and `halt_feed_ok` when a known read follows it.
#1787 (fuzz finding, T6-12): a body the parser cannot take at all (an encoding Python or expat does not know, bytes
that do not decode, a body that is not bytes) is one unreadable read: unknown, counted in `unreadable_reads` (this
session), never an exception. `poll(now)` reads the feed (at
most once a minute) whether or not a send pass has orders, so a quiet week still proves the feed works.

Pure parsing (`parse_feed`, `current_halts`, `in_window`) is tested on recorded fixtures in
tests/fixtures/trade_halts/; the tests make no network call.
"""

from __future__ import annotations

import email.utils
import logging
import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from kaibot.common import safexml
from kaibot.common.ratelimit import Budget, BudgetSpec, get_budget
from kaibot.ingest import nyse_sessions as nyse

log = logging.getLogger("kaibot.ingest.trade_halts")

SOURCE = "nasdaq_trader_halts"
URL = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
USER_AGENT = "kaibo/1.0 (paper-trading trade-halt check; at most one request a minute)"
NS = "http://www.nasdaqtrader.com/"
ET = ZoneInfo("America/New_York")
MIN_GAP = timedelta(seconds=60)  # Nasdaq: "do not query the data more than once a minute"
SLOT_SLACK_S = 0.5  # gap allowed between reading `latest` and reserve()'s own clock read (#1507)
OPEN_AT = time(9, 25)
AFTER_CLOSE = timedelta(minutes=5)
MAX_FEED_AGE = timedelta(minutes=5)  # the feed's pubDate is rewritten every minute; older means it is stuck
TIMEOUT_S = 5.0
MAX_BYTES = 4 * 1024 * 1024  # about 140 KB with ~100 items on 14 Dec 2026
_SYMBOL = re.compile(r"^[A-Z][A-Z0-9]{0,6}(\.[A-Z0-9]{1,3})?$")
MAX_SKIPPED_SHARE = 0.5  # #1525: more than this share of unreadable symbols looks like a changed layout: unknown
MIN_SKIPPED_FOR_LAYOUT = 5  # ... but only from this many on: one odd preferred among two items is not a layout change
SKIPPED_SHOWN = 10  # skipped symbols named in a status (the count is always complete)
UNKNOWN_ALARM = timedelta(minutes=10)  # #1525: unknown this long inside the window -> one `halt_feed_unknown`
MAX_WHY = 200  # #1787: the reason of an unknown status is cut to this (it goes to the log and the heartbeat)


class FeedError(ValueError):
    """The feed's body is not the trade-halt RSS we expect: the status is unknown."""


@dataclass(frozen=True)
class Halt:
    symbol: str
    reason: str
    halted_at: datetime | None  # US/Eastern, aware
    resumes_at: datetime | None  # trading resumption, US/Eastern; None: not set yet (or unreadable)


@dataclass(frozen=True)
class HaltStatus:
    """`known` False means unknown: the caller must keep today's behaviour, never read it as "none halted"."""

    known: bool
    symbols: frozenset[str] = frozenset()
    as_of: datetime | None = None  # the feed's pubDate (UTC) when known
    why: str = ""
    skipped: int = 0  # #1525: items skipped because their symbol cannot be one of ours (preferreds, units, ...)
    skipped_symbols: tuple[str, ...] = ()  # the first SKIPPED_SHOWN of them, for the heartbeat
    unreadable: bool = False  # #1787: a body was fetched but could not be read at all (counted by HaltFeed)

    def halted(self, symbol: str) -> bool | None:
        """True / False for a known status, None when unknown."""
        if not self.known:
            return None
        return normalise_symbol(symbol) in self.symbols


def unknown(why: str, unreadable: bool = False) -> HaltStatus:
    return HaltStatus(False, frozenset(), None, why[:MAX_WHY], unreadable=unreadable)


def normalise_symbol(raw: str) -> str:
    s = (raw or "").strip().upper()
    return re.sub(r"[ /]+", ".", s)


def _text(item, tag: str) -> str:
    el = item.find(f"{{{NS}}}{tag}")
    return (el.text or "").strip() if el is not None else ""


def _et(day: str, clock: str) -> datetime | None:
    """'12/14/2026' + '15:41:48' (or '15:36:48.930') -> aware US/Eastern datetime; None when either is unreadable."""
    if not day or not clock:
        return None
    try:
        d = datetime.strptime(day, "%m/%d/%Y").date()
        hms = clock.split(".", 1)[0]
        t = datetime.strptime(hms, "%H:%M:%S").time()
    except ValueError:
        return None
    return datetime.combine(d, t, tzinfo=ET)


def parse_feed(body: bytes) -> tuple[datetime | None, list[Halt]]:
    """The feed's pubDate (UTC, None when missing) and its halts. Raises FeedError when the body is not the feed."""
    pub, halts, _ = parse_feed_counted(body)
    return pub, halts


def parse_feed_counted(body: bytes) -> tuple[datetime | None, list[Halt], list[str]]:
    """`parse_feed` plus the symbols of the items it skipped (#1525: a symbol outside `_SYMBOL` cannot be ours)."""
    try:
        root = safexml.fromstring(body, max_bytes=MAX_BYTES)
    except Exception as e:  # noqa: BLE001 - #1787: UnsafeXML, a ValueError, but also LookupError (an unknown declared
        # encoding: pyexpat), ElementTree's ParseError (a SyntaxError), a TypeError for a body that is not bytes...:
        # any body the parser cannot take is one unreadable read, never an exception out of HaltFeed.read
        detail = str(e) if isinstance(e, (safexml.UnsafeXML, ValueError)) else f"{type(e).__name__}: {e}"
        raise FeedError(f"unreadable XML: {detail}"[:MAX_WHY]) from None
    if root.tag != "rss":
        raise FeedError(f"root is <{root.tag}>, not <rss>")
    channel = root.find("channel")
    if channel is None:
        raise FeedError("no <channel>")
    pub = None
    raw_pub = (channel.findtext("pubDate") or "").strip()
    if raw_pub:
        try:
            p = email.utils.parsedate_to_datetime(raw_pub)
            pub = p.astimezone(UTC) if p.tzinfo else p.replace(tzinfo=UTC)
        except (TypeError, ValueError, OverflowError):  # #1922: a huge year or offset overflows datetime
            raise FeedError(f"unreadable pubDate {raw_pub[:40]!r}") from None
    items = channel.findall("item")
    declared = _text(channel, "numItems")
    if declared:
        if not declared.isdigit():
            raise FeedError(f"unreadable numItems {declared[:20]!r}")
        if int(declared) != len(items):
            raise FeedError(f"numItems says {declared}, the feed has {len(items)} items (cut short?)")
    halts: list[Halt] = []
    skipped: list[str] = []
    for it in items:
        sym = normalise_symbol(_text(it, "IssueSymbol") or (it.findtext("title") or ""))
        if not sym:
            raise FeedError("an item has no symbol (has the layout changed?)")
        if not _SYMBOL.match(sym):  # #1525: a preferred, warrant, right or unit: not one of ours; skipped, counted
            skipped.append(sym[:20])
            continue
        halts.append(Halt(
            symbol=sym,
            reason=_text(it, "ReasonCode")[:8],
            halted_at=_et(_text(it, "HaltDate"), _text(it, "HaltTime")),
            resumes_at=_et(_text(it, "ResumptionDate"), _text(it, "ResumptionTradeTime")),
        ))
    if len(skipped) >= MIN_SKIPPED_FOR_LAYOUT and len(skipped) > MAX_SKIPPED_SHARE * len(items):
        raise FeedError(f"{len(skipped)} of {len(items)} items have no readable symbol (e.g. {skipped[0]!r}): "
                        "has the layout changed?")
    return pub, halts, skipped


def current_halts(halts: Iterable[Halt], now: datetime) -> frozenset[str]:
    """Symbols halted at `now`: a halt with no (readable) resumption trade time, or one later than now. A symbol
    with several rows (halted, resumed, halted again) is halted when any of its rows is current."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return frozenset(h.symbol for h in halts if h.resumes_at is None or h.resumes_at > now)


def window(d: date) -> tuple[datetime, datetime] | None:
    """The polling window of an NYSE session day (UTC): 09:25 ET to five minutes after the close; None otherwise."""
    if not nyse.is_session(d):
        return None
    start = datetime.combine(d, OPEN_AT, tzinfo=ET).astimezone(UTC)
    return start, nyse.close_utc(d) + AFTER_CLOSE


def in_window(now: datetime) -> bool:
    w = window(now.astimezone(ET).date())
    return w is not None and w[0] <= now.astimezone(UTC) <= w[1]


def status_from_body(body: bytes, now: datetime) -> HaltStatus:
    """Pure: the status a fetched body gives at `now` (unknown when unreadable or stale)."""
    try:
        pub, halts, skipped = parse_feed_counted(body)
    except FeedError as e:
        return unknown(str(e), unreadable=str(e).startswith("unreadable XML"))
    except Exception as e:  # noqa: BLE001 - #1787: a body we cannot read is unknown, never an exception
        return unknown(f"unreadable feed: {type(e).__name__}: {e}", unreadable=True)
    if pub is None:
        return unknown("the feed has no pubDate")
    age = now.astimezone(UTC) - pub
    if age > MAX_FEED_AGE:
        return unknown(f"the feed is {age.total_seconds():.0f} s old (limit {MAX_FEED_AGE.total_seconds():.0f} s)")
    return HaltStatus(True, current_halts(halts, now), pub, "", len(skipped), tuple(skipped[:SKIPPED_SHOWN]))


def _fetch(budget: Budget) -> bytes:
    """One GET of the feed, without waiting and without retries. Raises when the budget has no slot now."""
    from kaibot.common import http

    # "now or never": `latest` is read here, before reserve() reads the clock again, so on a real clock the slot is
    # always a little later than `latest`; SLOT_SLACK_S covers that gap (#1507). A slot further out is refused.
    if budget.reserve(latest=budget.clock.monotonic() + SLOT_SLACK_S) is None:
        raise FeedError("the source's budget has no slot now (one request a minute)")
    # the slot is booked above; the request itself runs under an unlimited budget so it never sleeps
    r = http.get(URL, source=SOURCE, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, text/xml"},
                 timeout=TIMEOUT_S, max_bytes=MAX_BYTES, attempts=1, budget=Budget(SOURCE, BudgetSpec()))
    return r.body


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).isoformat(timespec="seconds") if t is not None else None


class HaltFeed:
    """The engine-facing reader: `read(now)` gives the status, fetching at most once every `MIN_GAP` and only inside
    the window. Between fetches it returns the last result (known or unknown); a result older than `MIN_GAP` plus a
    minute is never reused. Thread-safe; never raises.

    #1525: every read inside the window also updates the feed's health: `status()` (the heartbeat's `halts` block),
    `take_events()` (`halt_feed_unknown` once per session after `alarm_after` of unknown reads inside the window,
    `halt_feed_ok` at the first known read after it; the news poller's shape, written by the engine's main thread)
    and `poll(now)` (one read whether or not a send pass has orders)."""

    def __init__(self, fetch: Callable[[], bytes] | None = None, budget: Budget | None = None,
                 alarm_after: timedelta = UNKNOWN_ALARM):
        self._fetch = fetch
        self._budget = budget
        self._lock = threading.Lock()
        self._last_try: datetime | None = None
        self._last: HaltStatus = unknown("not read yet")
        self._alarm_after = alarm_after
        self._seen_at: datetime | None = None  # the last read inside the window
        self._last_known_at: datetime | None = None
        self._unknown_since: datetime | None = None  # inside the window, this session; None while known
        self._reported: str | None = None  # "unknown" after a halt_feed_unknown, "ok" after a halt_feed_ok
        self._reported_day: date | None = None  # the session of the last halt_feed_unknown
        self._events: list[tuple[str, dict]] = []
        self._unreadable = 0  # #1787: fetched bodies that could not be read at all, this session
        self._unreadable_day: date | None = None

    def read(self, now: datetime) -> HaltStatus:
        if now.tzinfo is None:
            return unknown("now must be timezone-aware")
        with self._lock:
            if not in_window(now):
                return unknown("outside the polling window (09:25 ET to 5 min after the close of a session)")
            if self._last_try is not None and timedelta(0) <= now - self._last_try < MIN_GAP:
                self._track(now)
                return self._last
            self._last_try = now
            try:
                body = self._fetch() if self._fetch is not None else _fetch(self._budget or get_budget(SOURCE))
            except Exception as e:  # the feed is down, blocked or slow: unknown, never "none halted"
                log.warning("trade halts: feed not read (%s)", str(e)[:200])
                self._last = unknown(f"feed not read: {type(e).__name__}")
                self._track(now)
                return self._last
            try:
                self._last = status_from_body(body, now)
            except Exception as e:  # noqa: BLE001 - #1787: never raises (it would stop the send loop)
                self._last = unknown(f"unreadable feed: {type(e).__name__}: {e}", unreadable=True)
            if self._last.unreadable:
                day = now.astimezone(ET).date()
                if day != self._unreadable_day:
                    self._unreadable, self._unreadable_day = 0, day
                self._unreadable += 1
            if not self._last.known:
                log.warning("trade halts: %s", self._last.why)
            elif self._last.skipped:
                log.info("trade halts: %d item(s) skipped, not one of ours (%s)", self._last.skipped,
                         ", ".join(self._last.skipped_symbols))
            self._track(now)
            return self._last

    def poll(self, now: datetime) -> dict:
        """#1525: one read (at most once a minute, only inside the window), for the engine's main loop: the feed is
        checked even on a day without orders. Returns `status(now)`."""
        self.read(now)
        return self.status(now)

    # ---------------- #1525: health ----------------
    def _track(self, now: datetime) -> None:
        """Called under the lock after every read inside the window."""
        st, day = self._last, now.astimezone(ET).date()
        self._seen_at = now
        if st.known:
            self._last_known_at = now
            self._unknown_since = None
            if self._reported == "unknown":
                self._events.append(("halt_feed_ok", self._detail(now)))
                self._reported = "ok"
            return
        if self._unknown_since is None or self._unknown_since.astimezone(ET).date() != day:
            self._unknown_since = now  # a new episode (or a new session: yesterday's minutes do not count)
        if now - self._unknown_since >= self._alarm_after and not (
                self._reported == "unknown" and self._reported_day == day):
            self._events.append(("halt_feed_unknown", self._detail(now)))
            log.warning("trade halts: the feed has been unknown for %.0f min inside the window (%s): the halt "
                        "check is off", (now - self._unknown_since).total_seconds() / 60, st.why)
            self._reported, self._reported_day = "unknown", day

    def _detail(self, now: datetime) -> dict:
        st = self._last
        mins = (now - self._unknown_since).total_seconds() / 60 if self._unknown_since is not None else 0.0
        return {"known": st.known, "why": st.why or None, "as_of": _iso(st.as_of),
                "unknown_since": _iso(self._unknown_since), "unknown_minutes": round(mins, 1),
                "last_known": _iso(self._last_known_at), "skipped": st.skipped,
                "skipped_symbols": list(st.skipped_symbols), "halted": len(st.symbols),
                "unreadable_reads": self._unreadable if self._unreadable_day == now.astimezone(ET).date() else 0}

    def status(self, now: datetime | None = None) -> dict:
        """The heartbeat's `halts` block. `state`: "ok" (the last read inside the window was known), "unknown" (it
        was not; `unknown_since` and `why` say since when and why), "alarm" (unknown for at least `alarm_after`)
        or "idle" (outside the window, or not read yet this session)."""
        with self._lock:
            now = now or datetime.now(UTC)
            seen = self._seen_at
            fresh = seen is not None and in_window(now) and seen.astimezone(ET).date() == now.astimezone(ET).date()
            out = {**self._detail(now if fresh else (seen or now)), "last_read": _iso(seen),
                   "alarm_after_minutes": self._alarm_after.total_seconds() / 60}
            if not fresh:
                state = "idle"
            elif self._last.known:
                state = "ok"
            elif self._unknown_since is not None and now - self._unknown_since >= self._alarm_after:
                state = "alarm"
            else:
                state = "unknown"
            return {"state": state, **out}

    def take_events(self) -> list[tuple[str, dict]]:
        """#1525: the health changes since the last call (`halt_feed_unknown`, `halt_feed_ok`), oldest first."""
        with self._lock:
            out, self._events = self._events, []
            return out
