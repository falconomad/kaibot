"""Alpaca paper trading over plain HTTPS (stdlib only, rate-limited, retried): the `Broker` for the paper account.

Paper only: the trading base URL is fixed to the paper endpoint (config.PAPER_TRADING_URL). `_Http` is shared
with the market-data client in kaibot.engine.alpaca.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from kaibot.broker import authority, keepalive, payloads
from kaibot.broker.protocol import (  # noqa: F401 (ALPACA_ACTIVITY_TYPES: re-exported)
    ALPACA_ACTIVITY_TYPES,
    BrokerBase,
    BrokerError,
    NotSent,
    OrderRequest,
    names_client_order_id,
    not_sendable,
    unknown_activity_types,
)
from kaibot.common.http import refuse_if_no_network
from kaibot.common.ratelimit import Budget, get_budget
from kaibot.engine.config import PAPER_TRADING_URL


class AlpacaError(BrokerError):
    def __init__(self, status: int, body: str):
        super().__init__(status, body, f"Alpaca {status}: {body[:300]}")


class AlpacaNotSent(AlpacaError, NotSent):
    """#1561 (audit 6, R6-3): no request of the call left this process (broker/protocol.NotSent)."""


# S74c (#147): every call of the trading client (submit, cancel, replace, close, positions, open orders, clock)
# ends within ORDER_DEADLINE_S, retries, back-off and the budget wait included, well inside the 90 s heartbeat
# window (watchdog.STALE_S). Each attempt waits at most ORDER_TIMEOUT_S for the venue; Alpaca answers in well
# under a second, so a 6 s silence is a stuck connection. Worst case: 6 + 1 + 6 + 2 + 5 = 20 s, three attempts.
# The market-data client keeps the long retries (30 s a try, 5 tries) and no deadline: it is not on the order path.
ORDER_TIMEOUT_S, ORDER_DEADLINE_S = 6.0, 20.0
MIN_ATTEMPT_S = 1.0  # no attempt is started with less than this left
# Engine audit A6 (D1): asking the lease's fence again before a write takes time of its own (Supabase unreachable: two
# tries of 10 s, 21 s). Up to this much of it is not taken from the call's deadline, so one hanging read never costs a
# sale its repeat: after a first try that timed out (6 s) at least 3 s are left for it. A repeat's question is not begun
# after the call's own deadline (the extra not counted). Worst case: a beat 10 s old, 21 s of the fence before the call,
# 19 s, 21 s of a last question: 71 s of the watchdog's 90 (tests/test_stale_authority_in_call.py).
AUTHORITY_EXTRA_S = 12.0


class _Http:
    """Paced by the process-wide budget of `source` (config/sources.yaml), shared by every client of that source.
    A 429 holds the whole source for the backoff; 5xx and network errors back off this caller only.
    With `deadline_s` the whole call, budget waits, attempts and back-off included, ends by then: an attempt's
    timeout is cut to what is left, and no wait is started that would end past it (AlpacaError 0, "deadline").

    Engine audit A6 (D1): the monotonic clock stops while the machine sleeps, so for a WRITE (every method but GET) the
    deadline counts the larger of the monotonic and the wall-clock time (`wall`; one stepping back changes nothing),
    and before every write the caller's authority is asked (broker/authority.py: the lease's fence, the send window). A
    first write that may not leave raises that refusal; a repeat that may not is not made and the call ends as any
    write without an answer does (status 0: looked up, never assumed unsent). Reads are retried as before."""

    def __init__(self, key: str, secret: str, source: str = "alpaca", budget: Budget | None = None,
                 opener=None, sleep=None, timeout_s: float = 30.0, deadline_s: float | None = None,
                 wall=time.time):
        self.h = {
            "APCA-API-KEY-ID": key,
            "APCA-API-SECRET-KEY": secret,
            "User-Agent": "kaibot-engine/0.2",
            "Content-Type": "application/json",
        }
        self.budget = budget or get_budget(source)
        self._open = opener or keepalive.open_url  # E-7 (#1196): one kept-alive HTTPS connection per host and thread
        self._sleep = sleep or self.budget.clock.sleep
        self.timeout_s, self.deadline_s, self._wall = timeout_s, deadline_s, wall

    def _left(self, end: float | None, wall_end: float | None = None) -> float:
        left = float("inf") if end is None else end - self.budget.clock.monotonic()
        return left if wall_end is None else min(left, wall_end - self._wall())

    def _acquire(self, end: float | None) -> bool:
        """The budget's slot; with a deadline, False instead of waiting for a slot that comes too late. That slot
        is then not booked at all, so it does not push the other callers back (S74d, #154)."""
        if end is None:
            self.budget.acquire()
            return True
        t = self.budget.reserve(latest=end - MIN_ATTEMPT_S)
        if t is None:
            return False
        wait = t - self.budget.clock.monotonic()
        if wait > 0:
            self.budget.waited += wait
            self.budget.clock.sleep(wait)
        return True

    def call(self, method: str, url: str, params: dict | None = None, body: dict | None = None):
        """One request, retried on no answer, a 5xx or a 429 within the deadline. Every failure is an
        `AlpacaError` (a `BrokerError`): #1595 R6-10, a 2xx body that is not JSON (a proxy or captive-portal page),
        a raw `OSError` (a reset connection) and an `http.client` read error are "no answer" (status 0), retried as
        a timeout is. R5-ENGINE-1: so is a GET answered 200 with a blank body or `null` (an empty list or object is an
        answer), and R5-ENGINE-2: an error whose body is cut (a cut "this order exists" would read as a refusal). A
        repeated order carries the same client order id, so the venue never takes two.
        R6-ORDER-1: an order (POST) with a try that got no answer may be taken, so a repeat's refusal (a 401, 403 or
        422 that does not name the client order id) says nothing of it: status 0 (looked up), never "refused".
        #1595 R6-11: a position's DELETE (`close_position`) is sent once: a retry after a lost answer
        reads 404, which would say "nothing held" for a close that happened."""
        retry = not (method == "DELETE" and "/v2/positions/" in url)
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        refuse_if_no_network(url)  # T6-11 (#1688): a test process never reaches the paper account
        data = json.dumps(body).encode() if body is not None else None
        write = method != "GET"
        end = None if self.deadline_s is None else self.budget.clock.monotonic() + self.deadline_s
        wall_end = None if end is None or not write else self._wall() + self.deadline_s
        ask_end, extra = end, AUTHORITY_EXTRA_S
        # soak of 30 Nov 2026 (audit 3, T-5): while every attempt was answered 429, the venue's rate limit refused the
        # call before processing it, so giving up says 429 (an order then never reached the venue: the engine sends
        # a new attempt). One attempt without an answer or with a 5xx makes it ambiguous: 0, as before
        only_429 = False
        sent = False  # #1561 (R6-3): did any attempt leave this process?
        for attempt in range(5 if retry else 1):
            if self._left(end, wall_end) < MIN_ATTEMPT_S or not self._acquire(end):
                break
            if write and sent and self._left(ask_end) < MIN_ATTEMPT_S:
                break
            if write:
                t0 = self.budget.clock.monotonic()
                try:
                    authority.before_write()
                except BrokerError as e:
                    if not sent:
                        raise
                    # an attempt went out and got no answer: its order may exist, whatever the refusal says
                    raise AlpacaError(429 if only_429 else 0, f"giving up on {method} {url}: not repeated, the write "
                                                              f"may not leave any more ({type(e).__name__})") from None
                if end is not None:
                    took = min(self.budget.clock.monotonic() - t0, extra)
                    extra, end, wall_end = extra - took, end + took, wall_end + took
                    if self._left(end, wall_end) <= 0:  # the machine slept in the budget wait or in the question
                        break
            delay = min(2**attempt, 20)
            try:
                req = urllib.request.Request(url, data=data, headers=self.h, method=method)
                sent = True
                with self._open(req, timeout=min(self.timeout_s, self._left(end, wall_end))) as r:
                    raw = r.read()
                    ans = json.loads(raw) if raw else None
                    if ans is None and not write:
                        raise ValueError("a blank answer")
                    return ans
            except urllib.error.HTTPError as e:
                try:
                    text = e.read().decode(errors="replace")
                except (OSError, http.client.HTTPException):
                    text = None
                if text is not None and (e.code < 500 and e.code != 429
                                         or e.code == 429 and names_client_order_id(text)):
                    # fuzz 49018996752: a 429 whose body names the client order id is the venue's word that the
                    # order exists: raised with its body at once, never retried into "giving up ... 429" (not taken)
                    if method == "POST" and attempt and not only_429 and not names_client_order_id(text):
                        doubt = AlpacaError(0, f"a try had no answer, its repeat {e.code}: {text}")
                        doubt.repeat = AlpacaError(e.code, text)
                        raise doubt from None
                    raise AlpacaError(e.code, text) from None
                only_429 = text is not None and e.code == 429 and (attempt == 0 or only_429)
                if self._left(end, wall_end) - delay < MIN_ATTEMPT_S:
                    break
                if e.code == 429:
                    self.budget.backoff(delay)
                else:
                    self._sleep(delay)
            except (OSError, ValueError, http.client.HTTPException):  # URLError, timeouts, resets, bad bodies
                only_429 = False
                if self._left(end, wall_end) - delay < MIN_ATTEMPT_S:
                    break
                self._sleep(delay)
        else:
            raise AlpacaError(429 if only_429 else 0, f"giving up on {method} {url}")
        if not sent:  # #1561 (audit 6, R6-3): no slot of the local budget before the deadline: nothing went out
            raise AlpacaNotSent(0, f"not sent: {method} {url}: no request slot of the local rate budget before the "
                                   f"{self.deadline_s:g} s deadline, or the machine slept")
        raise AlpacaError(429 if only_429 else 0, f"giving up on {method} {url}: deadline {self.deadline_s:g} s")


ACTIVITY_PAGE, ACTIVITY_MAX_PAGES = 100, 50
# S74 (#114, D7): close_position waits at most CANCEL_POLLS x CANCEL_POLL_S for its cancels to be confirmed.
CANCEL_POLLS, CANCEL_POLL_S = 10, 0.5
CANCEL_WAIT_S = CANCEL_POLLS * CANCEL_POLL_S


@payloads.checked  # #545: refused payloads reach the engine marked, never booked
class AlpacaPaper(BrokerBase):
    """Trading endpoints (paper account): the `Broker` protocol over Alpaca's REST API."""

    name = "alpaca_paper"
    # R8-ENGINE-1: "Paper trading account does NOT simulate dividends." (docs.alpaca.markets/us/docs/paper-trading, read
    # 25 Dec 2026). A venue that says nothing pays them (`engine/dividends.venue_pays`)
    pays_dividends = False

    def __init__(self, key: str, secret: str):
        self.http = _Http(key, secret, source="alpaca_trading", timeout_s=ORDER_TIMEOUT_S, deadline_s=ORDER_DEADLINE_S)
        self.base = PAPER_TRADING_URL

    def _t(self, method, path, params=None, body=None):
        return self.http.call(method, f"{self.base}{path}", params, body)

    def _get(self, path: str, params: dict | None, kind: type):
        """R5-ENGINE-1: a GET whose 200 answer is not what the path gives (an error object for a list or an account)
        is no answer: status 0, as a lost one. One blank account was read as restricted: a page to the owner and no
        buy for the whole session (seed 607). `_answer`: the same for an order placed or replaced or a position
        closed: not sent again, looked up as after a lost answer."""
        return self._answer(self._t("GET", path, params), f"GET {path}", kind)

    @staticmethod
    def _answer(ans, what: str, kind: type):
        if not isinstance(ans, kind) or (kind is dict and (not ans or "message" in ans)):  # `message`: Alpaca's errors
            raise AlpacaError(0, f"no usable answer on {what}: {json.dumps(ans)[:200]}")
        return ans

    def account(self) -> dict:
        return self._get("/v2/account", None, dict)

    def activities(self, after: datetime | None = None, types: tuple[str, ...] = ("FILL",)) -> list[dict]:
        """Account activities, oldest first (GET /v2/account/activities, 100 a page). Fills: the order manager
        (S78) reconciles from them. Dividends and splits (DIV*, SPLIT): the ledger books them (S77). A type outside
        Alpaca's enum is refused here as Alpaca would refuse it (422), without a request (#392)."""
        bad = unknown_activity_types(types)
        if bad:
            raise AlpacaError(422, json.dumps({"message": f"invalid activity type: {','.join(bad)}",
                                               "source": "kaibot: refused before sending"}))
        out: list[dict] = []
        params = {"activity_types": ",".join(types), "direction": "asc", "page_size": ACTIVITY_PAGE}
        if after is not None:
            params["after"] = after.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        for _ in range(ACTIVITY_MAX_PAGES):
            rows = self._get("/v2/account/activities", dict(params), list)
            out.extend(rows)
            if len(rows) < ACTIVITY_PAGE:
                break
            params["page_token"] = rows[-1]["id"]
        else:  # #1564 (audit 6, R6-6): the last page was still full: never returned as if complete
            raise AlpacaError(0, json.dumps({"message": f"activities truncated: more than {len(out)} rows after "
                                                        f"{params.get('after') or 'the first'}; read a later window",
                                             "source": "kaibot: not returned as complete"}))
        return out

    def clock(self) -> dict:
        return self._get("/v2/clock", None, dict)

    def calendar(self, day: str) -> dict | None:
        rows = self._get("/v2/calendar", {"start": day, "end": day}, list)
        return rows[0] if rows else None

    def asset(self, symbol: str) -> dict | None:
        """Read-only asset record (S68): is this ticker listed and tradable at the broker? None when unknown."""
        try:
            return self._get(f"/v2/assets/{symbol}", None, dict)
        except AlpacaError as e:
            if e.status == 404:
                return None
            raise

    def positions(self) -> dict[str, dict]:
        return {p["symbol"]: p for p in self._get("/v2/positions", None, list)}

    def open_orders(self) -> list[dict]:
        return self._get("/v2/orders", {"status": "open", "nested": "true", "limit": 500}, list)

    def order(self, order_id: str) -> dict:
        return self._get(f"/v2/orders/{order_id}", {"nested": "true"}, dict)

    def order_by_client_id(self, coid: str) -> dict | None:
        try:
            return self._get("/v2/orders:by_client_order_id", {"client_order_id": coid, "nested": "true"}, dict)
        except AlpacaError as e:
            if e.status == 404:
                return None
            raise

    def submit(self, order: OrderRequest) -> dict:
        """Place the order. Adopts the existing order on a duplicate client_order_id, so a retried or repeated
        submission (lost response, restart) never places a second one.

        Audit 3, E-1: an order whose symbol is not a ticker (a buy of a daily-store key such as `APP@2026-11-05`) is
        refused here as Alpaca would refuse it (422), without a request (`protocol.not_sendable`; as `activities`
        does for an unknown type, #392). The order manager books a 422 as rejected and never looks for the order."""
        why = not_sendable(order.symbol, order.side)
        if why:
            raise AlpacaError(422, json.dumps({"message": why, "source": "kaibot: refused before sending"}))
        try:
            return self._answer(self._t("POST", "/v2/orders", body=order.body()), "POST /v2/orders", dict)
        except AlpacaError as e:
            if names_client_order_id(e.body):  # the duplicate, under any status (fuzz 49018996752; was 422 only)
                try:
                    existing = self.order_by_client_id(order.client_order_id)
                except BrokerError:  # R6-ORDER-1: the lookup's own 401 or 403 is not the order's: `e` stands (unknown)
                    existing = None
                if existing:
                    return existing
            raise

    def replace(self, order_id: str, *, stop_price: float | None = None, limit_price: float | None = None,
                qty: float | None = None, client_order_id: str | None = None) -> dict:
        """PATCH /v2/orders/{id}: Alpaca replaces the order and answers with the NEW order (new id, `replaces` the
        old one, which turns `replaced`). `qty` is sent only when given (the order manager resizes a protective
        stop with it), so the engine's present calls send the same bytes as before. `client_order_id` (issue
        #197): the new order's client id, sent only when given (Alpaca: "Automatically generated if not sent");
        the order manager always sends one, so the fail-safes still recognise a replaced stop."""
        body = {}
        if qty is not None:
            body["qty"] = str(int(qty)) if float(qty).is_integer() else str(qty)
        if limit_price is not None:
            body["limit_price"] = f"{limit_price:.2f}"
        if stop_price is not None:
            body["stop_price"] = f"{stop_price:.2f}"
        if client_order_id:
            body["client_order_id"] = client_order_id
        return self._answer(self._t("PATCH", f"/v2/orders/{order_id}", body=body), f"PATCH /v2/orders/{order_id}", dict)

    def cancel(self, order_id: str) -> None:
        try:
            self._t("DELETE", f"/v2/orders/{order_id}")
        except AlpacaError as e:
            if e.status not in (404, 422):
                raise

    def close_position(self, symbol: str, polls: int = CANCEL_POLLS, poll_s: float = CANCEL_POLL_S) -> dict | None:
        """Cancel the symbol's open orders, wait until they are gone, then sell the whole position at market.

        A cancel is only a request (204 = accepted): until the venue confirms it the order still holds the
        shares, and the close is refused (403). So after asking, read the open orders again every `poll_s`
        seconds, at most `polls` times (CANCEL_WAIT_S, 5 s), and close once none is left for the symbol. If some
        still are, the position is NOT deleted: AlpacaError(409) is raised, a refusal that Engine.flatten_all
        reports and the next loop pass retries. An order already `pending_cancel` (asked on an earlier attempt)
        is only waited for, not asked again. With nothing to cancel the calls are the same two as before
        (S74, #114, audit D7). Each cancel and the close asks the caller's authority again where it leaves
        (`_Http.call`; engine audit A6, D5). The extra arguments are optional: the `Broker` protocol call is
        close_position(s)."""
        asked: set[str] = set()
        for left in range(polls, -1, -1):
            mine = [o for o in self.open_orders() if o["symbol"] == symbol]
            for o in mine:
                if o["id"] not in asked and o.get("status") != "pending_cancel":
                    asked.add(o["id"])  # each cancel is sent once; the later reads only wait for it
                    self.cancel_order(o["id"])
            if not mine:
                break
            if not left:
                ids = ", ".join(o["id"] for o in mine)
                raise AlpacaError(409, f"close {symbol}: cancel not confirmed after {polls * poll_s:g} s ({ids})")
            self.http._sleep(poll_s)
        try:  # #1595 R6-11: sent once; a lost answer is status 0 (the caller reads orders and positions)
            return self._answer(self._t("DELETE", f"/v2/positions/{symbol}"), f"DELETE /v2/positions/{symbol}", dict)
        except AlpacaError as e:
            if e.status == 404:
                return None
            raise
