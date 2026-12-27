"""Corporate actions, dividends and the account's fees (#694, audit 2 ticket 5.14): the session start's read of
the broker's activities, the splits, spin-offs and cash mergers booked to the ledger (also when Alpaca credits
them after the start), the dividends accrued at the ex-date and matched to their payments, the venue's fees, and
the positions rows a corporate action rewrites.

`CorporateActions` is a mixin of `core.Engine` and holds no state of its own: every method reads and writes the
engine's attributes as before. The methods moved from engine/core.py unchanged.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

import numpy as np

from kaibot.broker import payloads
from kaibot.broker.payloads import PayloadError
from kaibot.broker.protocol import OrderRequest
from kaibot.engine.core_common import _et, _posted_since, log
from kaibot.engine.dividends import match_payment, open_accruals, overdue_accruals, venue_pays
from kaibot.engine.ledger import (
    CORPORATE_ACTIVITIES,
    CORPORATE_ACTIVITY_GROUPS,
    FEE_ACTIVITIES,
    Action,
    actions_from_activities,
    fees_from_activities,
    fill_trade_day,
    share_row,
    split_ex_date,
    split_key,
)
from kaibot.engine.session_hours import local_session


def _trade_day(body: Mapping) -> str:
    """#1181: the New York day a journalled fill traded on (`ledger.fill_trade_day`). Point-in-time for a split: only
    shares traded before the ex-date were held over it."""
    return fill_trade_day(body)


SHARE_MERGERS = ("stock_merger", "stock_and_cash_merger")  # R18-ENGINE-4: may be on record beside a cash merger
NOT_BOOKED_KINDS = ("stock_and_cash_merger", "unit_split")  # #1593 E46-9: read from Alpaca's record, said, not booked


ROUNDED_OF_MAX = 200  # R17-QA-2: the largest "for" a rounded ratio is read as (1 for 150 as 0.006667)


def rounded_split_count(total: float, before: float, ratio: float, venue: float | None) -> int | None:
    """R17-QA-2: Alpaca can round a split's ratio (1.142857 for 8 for 7, 1.666666, 0.33333): 14 shares give 15.999998.
    The whole count that only this rounding keeps `total` off (`before` shares times `ratio`, and what was traded
    since), else None: a real fraction, or nothing to tell by. Two things must hold: `ratio` is a small p for q, cut or
    rounded at its own last decimal, and with p/q the count is that whole number. A ratio that is what it says (1.05,
    1.0125, 1.00625: its decimals reduce to a small fraction) never counts as rounded, whatever the venue holds.
    `venue`: its count after the split, which must be that number (it has the share the ratio lacks by a hair). None:
    it shows nothing of the split (the old count, #1179, or no position); then from five decimals on only: four may be
    the true ratio."""
    n = round(total)
    if n < 1 or abs(n - total) <= 1e-9:
        return None
    if venue is not None and (abs(venue - n) > 1e-9 or n < total):
        return None
    decimals = len(f"{ratio:.9f}".rstrip("0").partition(".")[2])
    if not (5 if venue is None else 4) <= decimals <= 8:
        return None
    unit = 10 ** decimals
    sent = round(ratio * unit)
    if math.gcd(sent, unit) > 8:  # rounded digits share at most an 8 with the unit (0.888888); 1.0175 is 407/400
        return None
    true = Fraction(sent, unit).limit_denominator(min(math.isqrt(unit // 2), ROUNDED_OF_MAX))  # at most one is so near
    exact = before * float(true) + (total - before * ratio)  # with the shares traded since the ex-date
    return n if abs(true * unit - sent) <= 1 and abs(exact - n) <= 1e-9 else None


class CorporateActions:
    def _corporate_actions(self, today: date) -> None:
        """S77: dividends and splits of the symbols held at the open, booked to every rule that holds them. Research
        passes the daily store's table; live reads Alpaca's non-trade activities. Never raises: a failure is an
        event, and a split the ledger missed shows as drift (entries stop).
        Failure behaviour (#392, kept as it was and as decision 15 sections 3 and 6 describe it): a failed read
        does not by itself block entries or skip buys. The guard for a missed split is the share-count check
        (account guard, reconciliation, drift halt), which compares the ledger with the broker's positions and
        stops entries on any difference; a missed dividend payment leaves its ex-date accrual open until a later
        read matches it (`_late_actions` and the next session start read again).
        10,000-seed run of 14 Dec (seeds 2797239635, 2797244405): on Alpaca's paper venue a split leaves the share
        count unchanged (#1179), so that guard is blind to a split the read missed. A failed read (`_ca_fail`) and a
        SPLIT row this read could not book (`_ca_split_wait`) therefore stop buys that add to a stock the run holds
        (`ca_buy_block`), and the late retry reads again until a read succeeds. Other buys and every sale go on."""
        b = self.ledger.book(self._rid())
        if b is None:
            return
        self._missed_dividends(b, today)
        due = self.corporate_actions is None and bool(open_accruals(self.journal.entries(kinds=("div_accrual",
                                                                                                "div_paid"))))
        if not b.sleeves and not due:  # nothing held and no accrued dividend waiting for its payment
            self._dividends_read(b, today)
            self._ca_fail, self._ca_split_wait = None, (today, {})
            if self.corporate_actions is None and self._traded_lately(b):
                self._flat_dividends(b, today)  # #1547 (E46-3): a stock sold since may still pay into the run
            self._ca_seen = (today, set())  # #1181: a late fill's holding then makes the late retry read
            if self.corporate_actions is None and self.daily is not None and self.recent_actions is not None:
                self._adopt_split_credits_flat(b, today)  # #1181: support's credit after the book went flat
            return
        shares0 = {k: s.qty for k, s in b.sleeves.items()}
        bpos: dict = {}
        pos_down = False
        rows: list[dict] = []
        try:
            if self.corporate_actions is not None:
                acts = list(self.corporate_actions(today) or ())
            else:
                if self.ex_dividends is not None:
                    self._accrue_dividends(b, today)
                rows = self._match_dividend_payments(self._corporate_activities(today))
                self._say_overdue_dividends(today)
                self._ca_record_read = True  # `_announced_splits` clears it when Alpaca's record is unreadable
                try:
                    bpos = dict(self.broker.positions())
                except Exception as e:
                    # #1510 (soak seed 349954244): with Alpaca's record wired a split is booked at its announced
                    # ratio, which needs no venue count: a positions read that is down no longer stops it (a late
                    # buy held over the ex-date was sold at its pre-split count). Without the record the ratio is
                    # inferred from that count: the read fails as before
                    if self.recent_actions is None:
                        raise
                    log.warning("corporate actions: the venue's positions unreadable (%s): splits booked at the "
                                "record's ratio only, whole shares only", type(e).__name__)
                    bpos, pos_down = {}, True
                bq = {s: float(p["qty"]) for s, p in bpos.items()}
                unbooked: list = []
                acts = actions_from_activities(rows, b.qty_by_symbol(), bq, announced=self._announced_splits(
                    today, rows), unbooked=unbooked)
                self._say_split_not_booked(today, unbooked)
        except Exception as e:
            log.exception("corporate actions unavailable")
            self.store.event("corporate_actions_error", {"day": str(today), "error": str(e)[:200],
                                                         "action": "no add to a held stock until a read succeeds"},
                             self._rid())
            self._ca_fail = (today, f"{type(e).__name__}: {e}"[:120])
            return
        self._ca_fail = None
        wait: dict[str, str] = {}
        if self.corporate_actions is None:
            wait.update({str(sym): str(why)[:120] for sym, _, why in unbooked})
            if self.recent_actions is not None and any(share_row(r) for r in rows) \
                    and not getattr(self, "_ca_record_read", True):
                wait.update({str(r.get("symbol")): "Alpaca's corporate-actions record unreadable" for r in rows
                             if share_row(r) and r.get("symbol")})
        for a in acts:
            if self.corporate_actions is None and self._split_before_buys(b, a):
                continue
            if self.corporate_actions is None and self._split_after_buy(b, a, today):
                wait[a.symbol] = "shares bought on or after the ex-date: the split is not booked"
                continue
            if pos_down and a.kind == "split" and self._split_leaves_fraction(b, a):
                # #1510: whether the venue paid cash in lieu or kept the fraction is read off its count: it waits
                wait[a.symbol] = "the venue's positions unreadable: a split that leaves a fraction waits"
                continue
            if self.corporate_actions is None and a.kind == "dividend" and not b.holders(a.symbol):
                self._book_unheld_dividend(b, a, rows)  # #1547 (E46-3): paid after the sale, no accrual
                continue
            self._book_action(b, self._whole_split(b, a, bpos, rows) if self.corporate_actions is None else a)
        if self.corporate_actions is None:
            # #1181: the holdings this read saw; the late retry runs again when a late fill adds one
            self._ca_seen = (today, {s for s, q in b.qty_by_symbol().items() if q > 1e-9})
            self._sell_split_fractions(b, today, bpos)
        self._ca_split_wait = (today, {s: w for s, w in wait.items() if b.holders(s)})
        if self.corporate_actions is None and self.daily is not None and self.recent_actions is not None:
            self._adopt_actions(b, today)
        if self.corporate_actions is None and self.daily is not None:
            self._unapplied_actions(b, today)
        if self.daily is not None and {k: s.qty for k, s in b.sleeves.items()} != shares0:
            self._write_positions(b, today)

    def ca_buy_block(self, symbol: str) -> str | None:
        """Why a buy that adds to `symbol`, a stock the run holds, waits for the session's corporate actions (None: it
        may go). Seeds 2797239635 / 2797244405: the paper venue keeps the pre-split count, so a split the read missed
        shows no share difference; a carry-over then bought a pre-split plan on the ex-date. Only the session the
        failed read was for; the next session start reads again."""
        today = self.day.day if getattr(self, "day", None) is not None else self.now().astimezone(_et()).date()
        fail = getattr(self, "_ca_fail", None)
        if fail is not None and str(fail[0]) == str(today):
            return (f"entries blocked: the corporate actions of {today} are unread ({fail[1]}): no add to a held "
                    "stock until a read succeeds")
        wait = getattr(self, "_ca_split_wait", None)
        if wait is not None and str(wait[0]) == str(today) and symbol in wait[1]:
            return f"entries blocked: a split of {symbol} is not booked ({wait[1][symbol]})"
        return None

    def _announced_splits(self, today: date, rows: list[dict]) -> dict[str, list[tuple]] | None:
        """Audit 3 (#822, #831): the announced ratios of the splits among `rows` (Alpaca's SPLIT activities), from
        its corporate-actions record (`recent_actions`, the same read the spin-offs and symbol changes are adopted
        by): symbol -> [(ex date, new shares per old share[, the day the shares arrive, when later])]. None without
        a record wired (the ratio is then inferred, as before). A failed read is an empty record: no split is booked
        this time (the drift check holds buys), and the next read books it."""
        if self.recent_actions is None:
            return None
        syms = sorted({str(r.get("symbol")) for r in rows if share_row(r) and r.get("symbol")})
        if not syms:
            return {}
        try:
            links = self.recent_actions(today, syms)
        except Exception as e:
            self._ca_record_read = False
            log.exception("splits: Alpaca's corporate-actions record unreadable")
            self.store.event("corporate_actions_error", {"day": str(today), "error": str(e)[:200],
                                                         "action": "no split booked; read again at the next check"},
                             self._rid())
            return {}
        out: dict[str, list[tuple]] = {}
        for x in links:
            if x.kind == "split" and x.ratio:
                paid = getattr(x, "paid", "")  # R17-QA-1: its split row is dated by when the shares arrived
                out.setdefault(x.symbol, []).append((x.on, float(x.ratio), *((paid,) if paid else ())))
        return out

    def _run_trades(self, b, symbol: str) -> list[dict]:
        """#1181: the run's journalled fills and imported positions of `symbol`, in journal order."""
        rid = int(b.run_id)
        return [{**body, "_kind": kind} for _, _, kind, body in self.journal.entries(kinds=("fill", "position"))
                if body.get("symbol") == symbol and int(body.get("run_id", -1)) == rid]

    def _held_over(self, b, symbol: str, on: str) -> dict[str, float]:
        """#1181: strategy -> the shares of `symbol` the run held over the ex-date `on` (its fills and imported
        positions that traded before that day, net)."""
        held: dict[str, float] = {}
        for f in self._run_trades(b, symbol):
            if _trade_day(f) >= str(on)[:10] and _trade_day(f):
                continue
            q = float(f.get("qty") or 0)
            sign = -1.0 if f["_kind"] == "fill" and f.get("side") != "buy" else 1.0
            held[str(f.get("strategy"))] = held.get(str(f.get("strategy")), 0.0) + sign * q
        return {k: v for k, v in held.items() if v > 1e-9}

    def _all_bought(self, b, symbol: str, on: str) -> bool:
        """R4-ENGINE-2/-3: the run's fills of `symbol` tell how many shares it held over the day `on`. False for a
        holding taken over (`position`: no purchase date), for shares a corporate action of this run brought under
        this ticker (a ticker change, a merger, a spin-off, a late split credit: no fill of `symbol` says since when
        they were held) and after a split booked before `on` (the fills count shares of before it)."""
        rid, trades = int(b.run_id), self._run_trades(b, symbol)
        if not trades or any(f["_kind"] != "fill" for f in trades):
            return False
        for _, _, kind, e in self.journal.entries(kinds=("symbol_change", "stock_merger", "spinoff", "split_credit",
                                                         "split")):
            if int(e.get("run_id", -1)) != rid:
                continue
            if kind == "split":
                ref = str(e.get("ref"))  # its own ex-date when announced; `ex_date` may be the day its row came
                day = ref.split(":")[2] if ref.startswith("split:") else str(e.get("ex_date"))[:10]
                if e.get("symbol") == symbol and day < on:
                    return False
            elif e.get("symbol" if kind == "split_credit" else "new_symbol") == symbol:
                return False
        return True

    def _split_before_buys(self, b, a: Action) -> bool:
        """R4-ENGINE-3: the split is older than every share the run holds (the account's rows of the last days also hold
        those of an old run): nothing to book, nothing in doubt. Not for shares bought on the ex-date, a split without
        its announced ex-date, a trade without a day or shares its fills do not tell of (`_all_bought`):
        `_split_after_buy`."""
        if a.kind != "split" or not a.ref.startswith("split:"):
            return False
        on, trades = a.ref.split(":")[2], self._run_trades(b, a.symbol)
        return self._all_bought(b, a.symbol, on) and not self._held_over(b, a.symbol, on) and all(
            _trade_day(f) and _trade_day(f) != on for f in trades)

    def _split_after_buy(self, b, a: Action, today: date) -> bool:
        """#1181 (point-in-time): a split applies only to shares held over its ex-date. When the run bought
        shares of the stock on or after the ex-date, the ledger's count is not the count as of the ex-date and
        the split is not booked (the share check keeps entries in that stock blocked); said once a session."""
        if a.kind != "split" or not b.holders(a.symbol) or (a.ref and a.ref in b.booked) \
                or (a.row_ref and a.row_ref in b.booked):
            return False
        on = a.ref.split(":")[2] if a.ref.startswith("split:") else str(a.ex_date)[:10]
        late = [f for f in self._run_trades(b, a.symbol) if (f["_kind"] == "position" or f.get("side") == "buy")
                and _trade_day(f) and _trade_day(f) >= on]
        if not late:
            return False
        why = f"shares of {a.symbol} were bought on or after the ex-date {on}: the split is not booked against them"
        said = getattr(self, "_split_not_said", set())
        if (str(today), a.symbol, "after_buy") not in said:
            self._split_not_said = said | {(str(today), a.symbol, "after_buy")}
            log.error("split of %s (%s): %s", a.symbol, on, why)
            self.store.event("corporate_action_not_adopted", {"kind": "split", "symbol": a.symbol, "new_symbol": "",
                                                              "day": on, "why": why,
                                                              "action": "entries in the stock stay blocked: check "
                                                                        "the paper account"}, self._rid())
        return True

    def _say_split_not_booked(self, today: date, unbooked: list) -> None:
        """One `corporate_action_not_adopted` event (kind `split`) per symbol and session: a SPLIT row whose ratio
        Alpaca's record does not give."""
        said = getattr(self, "_split_not_said", set())
        for sym, day, why in unbooked:
            if (str(today), sym) in said:
                continue
            said = said | {(str(today), sym)}
            log.error("split of %s (%s) not booked: %s", sym, day, why)
            self.store.event("corporate_action_not_adopted", {"kind": "split", "symbol": sym, "new_symbol": "",
                                                              "day": day, "why": why,
                                                              "action": "entries stay blocked until the record "
                                                                        "names the split's ratio: check the paper "
                                                                        "account"}, self._rid())
        self._split_not_said = said

    def _account_fees(self, today: date) -> None:
        """#238: the fees the venue took apart from the fills, booked to the run's cash once each, so the ledger's
        cash follows the broker's to the cent. Alpaca puts no fee on a FILL activity (the fill books 0, #241); its
        regulatory fees (TAF, SEC, CAT) come as FEE activities the evening after the trades. Read at every session
        start, from the run's start (the broker's cash baseline), each booked once by its activity id. Research
        (`corporate_actions` given) has none: `SimBroker` charges its fees on the fill. Never raises: a failed read
        is one `venue_fee_unread` event, and the fees are read again at the next session start; until then a large
        unbooked fee shows as a cash difference in the reconciliation, as before."""
        if self.corporate_actions is not None or self.run is None:
            return
        b = self.ledger.book(self._rid())
        if b is None or b.broker_cash0 is None:  # no cash baseline: the reconciliation does not compare cash
            return
        started = self._run_started()
        try:  # two days early: Alpaca dates a fee by its trade day and posts it the evening after
            rows = self.broker.activities(started - timedelta(days=2), types=FEE_ACTIVITIES)
            fees = fees_from_activities([r for r in rows if _posted_since(r, started)])  # QA-Ops: a bad row too
        except Exception as e:
            log.exception("account fee activities unavailable")
            self.store.event("venue_fee_unread", {"day": str(today), "what": "FEE activities",
                                                  "error": f"{type(e).__name__}: {e}"[:200]}, self._rid())
            return
        for body in fees:
            if body["ref"] not in b.booked:
                self._book("fee", {"run_id": b.run_id, **body})

    def _run_started(self) -> datetime:
        """When the run's ledger began, the moment the broker's cash baseline was read: the `run` entry's `started`
        (the engine's clock; #238), else the time the journal wrote it (runs begun before #238; live, that is the
        same moment). Without one (a journal older than the ledger): 10 days back, like the corporate-actions read."""
        rid = self._rid()
        for _, ts, _, body in self.journal.entries(kinds=("run",)):
            if int(body.get("run_id", -1)) == int(rid):
                t = datetime.fromisoformat(body.get("started") or ts)
                return (t if t.tzinfo else t.replace(tzinfo=UTC)) - timedelta(minutes=1)
        return self.now() - timedelta(days=10)
    def _corporate_activities(self, today: date) -> list[dict]:
        """#392: Alpaca's dividend and split activities of the last 10 days. One request for both groups; if Alpaca
        refuses it (one bad code refuses the whole request), each group (`CORPORATE_ACTIVITY_GROUPS`) is asked on its
        own, so the dividends still come in when the split code is refused and the other way round. A refused group
        is one `corporate_actions_error` event naming it (`refused`); when every group is refused this raises, and
        the caller's error path runs (nothing is booked that session, as before)."""
        after = self.now() - timedelta(days=10)
        try:
            return self.broker.activities(after, types=CORPORATE_ACTIVITIES)
        except Exception as e:
            first = e
        rows: list[dict] = []
        refused: dict[str, str] = {}
        for name, types in CORPORATE_ACTIVITY_GROUPS:
            try:
                rows.extend(self.broker.activities(after, types=types))
            except Exception as e:
                refused[name] = str(e)[:200]
        if len(refused) == len(CORPORATE_ACTIVITY_GROUPS):
            raise first
        rows.sort(key=lambda r: str(r.get("date") or r.get("transaction_time") or ""))
        if not refused:  # QA-Ops: the combined request failed once (e.g. a timeout) and both groups came in
            log.warning("corporate actions: the combined read failed (%s); both groups read on their own", first)
            return rows
        log.warning("corporate actions: only part of the read was accepted: %s", refused)
        self.store.event("corporate_actions_error", {
            "day": str(today), "error": str(first)[:200], "refused": refused,
            "read": [n for n, _ in CORPORATE_ACTIVITY_GROUPS if n not in refused],
            "action": "the groups read are booked; the refused ones are not (a missed split shows as drift)"},
            self._rid())
        return rows

    def _write_positions(self, b, today: date, why: str = "corporate action at the open",
                         qty: Mapping[tuple[str, str], float] | None = None) -> None:
        """#266: the share count changed at this open (a split, spin-off, symbol change or cash merger booked). The
        fail-safes (the dead-man of migration 0019 and the watchdog's store view) read the last session's
        `ledger_position` rows, so today's rows are written now, from the ledger as it stands: they never act on
        a pre-split count. The close overwrites them (and zeroes a row whose sleeve was sold in between)."""
        md_stops = self._md_stops() if self._md_sleeves() else {}
        from kaibot.engine.failsafe import clean

        rows = {k: sl.qty for k, sl in b.sleeves.items()} if qty is None else dict(qty)
        for (strategy, sym), q in rows.items():
            if q <= 1e-9:
                continue
            sl = b.sleeves.get((strategy, sym))
            ms = md_stops.get((clean(strategy), clean(sym)))
            if sl is not None and sl.qty > 1e-9:
                cost, mark, opened, divs = sl.avg_cost, sl.mark if sl.mark is not None else sl.avg_cost, sl.opened, \
                    sl.dividends
            else:  # follow-up of #333: a planned buy not held yet, at its last price (unpriced)
                px = self._md_price(sym) or 0.0
                cost, mark, opened, divs = px, px, str(today), 0.0
            self._position_row({
                "run_id": b.run_id, "session": str(today), "strategy": strategy, "symbol": sym, "qty": q,
                "avg_cost": round(cost, 4), "mark": round(mark, 4), "priced": False,
                "opened_session": opened, "dividends": round(divs, 2),
                "stop_px": round(ms, 2) if ms is not None else None,
                "stop_state": self._stop_state(strategy, ms is not None)})
        self.store.event("positions_rewritten", {"session": str(today), "why": why,
                                                 "sleeves": len(b.sleeves)}, b.run_id)

    LATE_RETRY_MIN = 5  # a difference that stays: the venue's record is read again at most every 5 minutes

    def _late_actions(self, m: int) -> None:
        """#266: the share count at the broker changed after the session start (Alpaca credited a split or a
        spin-off late). The session's corporate-actions step runs again (idempotent: every action is booked once
        by its ref) when a difference first shows, before the drift check halts entries; if the books then match,
        a drift halt it caused is cleared and the account is checked again. Only with the daily path."""
        if self.daily is None or self.corporate_actions is not None or self.day is None or self.run is None:
            return
        b = self.ledger.book(self._rid())
        if b is None:
            return
        if not b.sleeves:  # seed 2797244405: late fills booked after the session's read left the book flat
            self._late_credits_flat(b)
            return
        try:
            bpos = self.broker.positions()
        except Exception as e:  # #694: the broker's read, open-ended; the drift check holds buys while it fails
            log.info("late corporate actions: broker positions unreadable (%s): checked again next minute",
                     type(e).__name__)
            if self.recent_actions is None:
                return
            # #1510 (soak seed 349954244): a holding the session's read did not see (a fill booked late) or a
            # failed session read is still read again: its split is booked at the record's ratio (no share
            # difference can be compared meanwhile)
            bpos = None
        if bpos is not None:
            self._retry_split_fractions(b, bpos)  # seed 2797251351: a fraction sale lost at the session start
        unsettled = {p.symbol for p in self.pos.values() if p.status != "open" or p.exit_order_id}
        unsettled |= {k[1] for x in self._md_exits.values() for k, _ in x["keys"]} | self.daily.working_symbols()
        mine = b.qty_by_symbol()
        intraday: dict[str, float] = {}
        for p in self.pos.values():
            intraday[p.symbol] = intraday.get(p.symbol, 0.0) + p.qty
        diff = () if bpos is None else tuple(sorted(
            s for s in set(mine) | set(bpos) if s not in unsettled
            and abs(float((bpos.get(s) or {}).get("qty") or 0) - intraday.get(s, 0.0) - mine.get(s, 0.0)) > 1e-9))
        # #1181 (seed 797469109): a holding the session's corporate-actions read did not see (a fill booked late).
        # On the paper venue a split leaves the count unchanged, so no share difference shows: the read runs again
        # for it, and books what applies as of the ex-date (`_split_after_buy`)
        seen = getattr(self, "_ca_seen", None)
        if seen is not None and seen[0] == self.day.day:
            fresh = tuple(sorted(s for s, q in mine.items() if q > 1e-9 and s not in seen[1] and s not in unsettled))
            if fresh:
                diff = (*diff, *(f"+{s}" for s in fresh))
        # seed 2797239635: the session's read failed; on the paper venue no share difference shows a split it
        # missed, so it is read again (every `LATE_RETRY_MIN`) until it succeeds
        fail = getattr(self, "_ca_fail", None)
        if fail is not None and str(fail[0]) == str(self.day.day):
            diff = (*diff, "!unread")
        if not diff:
            self._late_seen = None
            return
        # soak 5 Dec (run 47512922743, seed 797469109): the wait is keyed by the session too. `m` is the minute of
        # the session, so a difference last seen at yesterday's close (m 385) held the retry for the whole of the
        # next session (every m there is below 390): a split credited to a buy whose fill came late was never booked
        last = getattr(self, "_late_seen", None)
        if last is not None and last[0] == (self.day.day, diff) and 0 <= m - last[1] < self.LATE_RETRY_MIN:
            return
        self._late_seen = ((self.day.day, diff), m)
        before = dict(mine)
        self._corporate_actions(self.day.day)
        if b.qty_by_symbol() == before:
            if "!unread" in diff and getattr(self, "_ca_fail", None) is None:
                log.warning("corporate actions of %s read again after a failed read: nothing to book; adds to "
                            "held stocks allowed again", self.day.day)
            return
        self.check_account()
        self._startup_reconcile("recheck")
        # QA-Ops (#285): the drift halt is lifted only when the books really agree again (the account guard and the
        # reconciliation both clean), not merely because one symbol's count moved
        if self.kill == "drift" and self.account_clean and self._reconciled():
            self._lift_drift("a late corporate action was adopted")

    def _late_credits_flat(self, b) -> None:
        """Seed 2797244405: the run holds nothing now, but fills booked after the session's read (a buy filled
        before a split's ex-date and a fail-safe's sale of it) may have left support's split credit at the venue
        unexplained. `_adopt_split_credits_flat` runs again (at most every `LATE_RETRY_MIN` minutes, only after the
        session's read and only with a sourced record); what it adopts is checked against the venue at once."""
        seen = getattr(self, "_ca_seen", None)
        fail = getattr(self, "_ca_fail", None)  # #1487: a session read that failed (positions down) retries too
        if self.recent_actions is None or not ((seen is not None and seen[0] == self.day.day)
                                               or (fail is not None and str(fail[0]) == str(self.day.day))):
            return
        now = self.now()
        last = getattr(self, "_late_flat_at", None)
        if last is not None and last[0] == self.day.day and timedelta(0) <= now - last[1] \
                < timedelta(minutes=self.LATE_RETRY_MIN):
            return
        self._late_flat_at = (self.day.day, now)
        if self._adopt_split_credits_flat(b, self.day.day):
            self.check_account()
            self._startup_reconcile("recheck")

    def _late_actions_closed(self, now: datetime) -> None:
        """#822 (soak, seed 797355336; Product's decision of 12 Dec 2026): the late corporate actions are also read
        after the close, so the books converge in the evening and do not wait for the next open. There, a spin-off
        whose parent's fill was booked late, with the venue's positions read kept down for the whole session, was
        never booked: `_late_actions` ran only from the open-market tick. It runs here once the session's close is
        booked (after the official closes), at most every `LATE_RETRY_MIN` minutes, with the same rules: only what
        the venue's positions and its record show now is booked (point-in-time), each action once by its ref.
        An action booked here is applied as of its ex-date: the session's `ledger_position` rows are written again
        from the ledger (`_write_positions`), the parent's mark adjusted for the distribution (its value split with
        the new shares, engine/ledger.py `_spinoff`), so they agree with the corporate-action-adjusted close."""
        d = self.day
        if d is None or not d.finalized:
            return
        last = getattr(self, "_late_closed_at", None)
        if last is not None and last[0] == d.day and timedelta(0) <= now - last[1] \
                < timedelta(minutes=self.LATE_RETRY_MIN):
            return
        self._late_closed_at = (d.day, now)
        self._late_actions(int((now - d.open_utc).total_seconds() // 60))

    def _say_record_unread(self, today: date, step: str, e: Exception) -> None:
        """Alpaca's record could not be read while adopting: one `corporate_actions_error` event and one ERROR line a
        day and step (#2148: the read is tried again every few minutes, and each try used to write both)."""
        self._record_unread = True  # `_adopt_actions` answers with it, also when a step below went on without it
        said = getattr(self, "_record_unread_said", set())
        if (str(today), step) in said:
            log.info("%s: Alpaca's record still unreadable (%s)", step, type(e).__name__)
            return
        self._record_unread_said = said | {(str(today), step)}
        log.error("%s: Alpaca's record unreadable", step, exc_info=e)
        self.store.event("corporate_actions_error", {"day": str(today), "error": str(e)[:200],
                                                     "action": "nothing adopted; entries stay blocked"}, self._rid())

    def _links(self, b, today: date, symbols: list[str]) -> list:
        """Alpaca's record of these stocks' last days (`recent_actions`) and, R18-ENGINE-1, for a stock whose action
        this run reported as not applied (`_unapplied_actions`: "ask Alpaca support"), that action also when it is
        older (`RecentActions.reported`): support applies it when it gets to it. One booked already is not given
        again."""
        links = list(self.recent_actions(today, symbols) or ())
        read = getattr(self.recent_actions, "reported", None)
        told = {(e.get("symbol"), e.get("kind"), e.get("new_symbol"))
                for *_, e in self.journal.entries(kinds=("ca_unapplied",))
                if int(e.get("run_id", -1)) == int(b.run_id) and e.get("symbol") in symbols} if read else set()
        if told:
            have = {x.ref for x in links}
            links += [x for x in read(today, sorted({s for s, *_ in told})) or ()
                      if (x.symbol, x.kind, x.new_symbol) in told and x.ref not in have and x.ref not in b.booked]
        return links

    def _held_for_spin_off(self, b, x) -> float:
        """R18-ENGINE-1: the parent's shares the run held over the ex-date of the spin-off `x`, which its shares are
        for: they may come weeks later, with a part of the parent sold (or more bought) in between.

        R18-ENGINE-4: also when the parent split on the same day (HON, 29 Jun 2026: 1 for 2, and 0.5 HONA per OLD share)
        and the split is booked first: the fills are in shares of before it. When the run's fills do not tell
        (`_all_bought`: a holding taken over), today's count before the splits of that day; without one, 0. 0 is no
        count to match a share against."""
        if not self._all_bought(b, x.symbol, x.on):
            r = math.prod(float(e.get("ratio") or 0) for *_, e in self.journal.entries(kinds=("split",))
                          if int(e.get("run_id", -1)) == int(b.run_id) and e.get("symbol") == x.symbol
                          and split_ex_date(e) == x.on)
            return b.qty_by_symbol().get(x.symbol, 0.0) / r if r > 0 and r != 1.0 else 0.0
        return sum(self._held_over(b, x.symbol, x.on).values())

    def _spin_off_held_over(self, b, x) -> dict:
        """The spin-off's shares belong to the rules that held the parent over the ex-date, in proportion:
        `held_over` of the `spinoff` entry, when the fills tell and the parent's holders now are others or hold other
        counts (one rule sold, another bought afterwards). Empty: today's holders, as ever."""
        held = self._held_over(b, x.symbol, x.on) if self._all_bought(b, x.symbol, x.on) else {}
        return {"held_over": held} if held and held != {s.strategy: s.qty for s in b.holders(x.symbol)} else {}

    def _adopt_actions(self, b, today: date) -> tuple[str, str] | None:
        """#266: what Alpaca did before the open to a held multi-day position, adopted from the venue's positions and
        a sourced record (Alpaca's corporate actions of the last days), never guessed:
        - a spin-off: the new symbol is at the broker, not in the ledger, and the record names a held parent. Its
          shares (checked against the record's ratio when it has one: whole shares, +-1, for the parent's shares
          held now or over the ex-date) are booked to the parent's
          holders at Alpaca's cost basis, which moves from the parent (`spinoff`); `origin` makes the daily path
          sell them at the next closing auction;
        - a symbol change: the old symbol is gone at the broker, the new one holds exactly the ledger's shares;
        - a stock-for-stock merger (#856, audit 3 E-9): the acquired company is gone at the broker and the record
          names the acquirer and its share ratio; the acquirer's shares the venue credited (whole shares, the
          record's ratio +-1) are booked to the sleeves in place of the old ones, their cost kept, and Alpaca's
          cash in lieu of a fraction (its MA cash row) as a sale of the fraction (`stock_merger`). The acquirer is
          then a holding like any other: the rule's next decision keeps or sells it, as decided (trend_momentum.md
          Amendment 6, item 3: no sale because of the announcement).
        R18-ENGINE-4: when the record names a cash merger and one in shares for one stock, the one the venue shows
        (`_paid_in_cash`).
        R19-ENGINE-1: where the venue holds fewer shares than the books, the fills are read first (`daily.sync`): with
        no order of the run open nothing else reads them, and a fail-safe's sale (all or a part) stayed unbooked. Not
        for a stock whose own finished order still waits for its fill: `daily.sync` and the owner (#529) have rules
        for that. R19-ENGINE-3: with the sales since the run holds the shares, for one that Alpaca listed late.
        Both callers come here at most every `LATE_RETRY_MIN` minutes for a difference that stays.
        Anything else is left as it is (the account guard and the reconciliation keep entries blocked) and said.
        Returns None when everything was looked at, else (state, why) for a run about to end (`_adopt_before_end`):
        "record_unread" (the venue's positions or the record could not be read), "shares_due" (the record names a
        share merger or a ticker change, the old shares are gone and the new ones are not at the venue yet) or
        "cash_due" (`_cash_merger_waits`: Alpaca's payment is still due, or a sale the engine books by itself)."""
        self._record_unread = False
        unread = ("record_unread", "Alpaca's record of mergers, spin-offs and ticker changes could not be read")
        try:
            bpos = self.broker.positions()
        except Exception:
            log.exception("corporate actions: positions unreadable")
            return "record_unread", "Alpaca's positions could not be read"
        mine = b.qty_by_symbol()
        intraday = {p.symbol for p in self.pos.values()}
        foreign = {s: p for s, p in bpos.items() if s not in mine and s not in intraday}
        gone = {s for s, q in mine.items() if q > 0 and s not in bpos}
        short = {s for s, q in mine.items() if float((bpos.get(s) or {}).get("qty") or 0) + 1e-9 < q}
        om = getattr(self.daily, "om", None)
        own = {r.symbol for r in (list(om.settling.values()) if om is not None else ())}
        if short - own:
            if om is not None:
                om.look = {s: self._held_from(b, s) for s in short - own}
            self._daily_step("sync", lambda: self.daily.sync(force=True))
            mine = b.qty_by_symbol()  # the sets only shrink: a fill later than `bpos` is no difference
            foreign = {s: p for s, p in foreign.items() if s not in mine}
            gone = {s for s in gone if mine.get(s, 0) > 0}
        if foreign:
            for s in self._adopt_split_credits(b, today, foreign):
                foreign.pop(s, None)
        if foreign:
            for s in self._adopt_spin_offs_of_sold_parents(b, today, foreign):
                foreign.pop(s, None)
        if not foreign and not gone:
            return None  # a step above that could not read the record left its shares in `foreign`
        try:
            links = self._links(b, today, sorted(mine))
        except Exception as e:
            self._say_record_unread(today, "corporate actions", e)
            return unread
        due_cash: tuple[str, str] | None = None
        unclear: set[str] = set()  # R18-ENGINE-4: two mergers on record, and the venue does not show which
        for x in [y for y in links if y.kind == "cash_merger" and y.symbol in gone]:
            if x.symbol not in gone - unclear:
                continue  # Alpaca's second record of a merger just looked at
            other = next((y for y in links if y.symbol == x.symbol and y.kind in SHARE_MERGERS), None)
            cash = True if other is None else self._paid_in_cash(b, x, other, today, bpos, mine)
            if cash is None:
                unclear.add(x.symbol)
            if not cash:
                continue
            wait = self._cash_merger_waits(b, x, today)
            if wait is not None:
                unclear.add(x.symbol)
                if wait[0]:  # R19-ENGINE-2: one the run's end does not wait for hides none that it does
                    due_cash = due_cash or wait
                continue
            self._book_cash_merger(b, x, today)
            gone.discard(x.symbol)
        for x in [y for y in links if y.kind == "stock_merger" and y.symbol in gone - unclear]:
            if self._book_stock_merger(b, x, today, bpos, mine):
                gone.discard(x.symbol)
                foreign.pop(x.new_symbol, None)
        # #1593 (audit 6, E46-9): a stock-and-cash merger or a unit split the venue applied is not booked (no rule for
        # its cash or its second symbol): said, and the old sleeve waits for the owner. A held symbol gone from the
        # venue with no record at all is said too (it used to be silent: no link, no event)
        for x in [y for y in links if y.kind in NOT_BOOKED_KINDS and y.symbol in gone - unclear]:
            self._say_not_adopted(today, x.kind, x.symbol, x.new_symbol, x.ref,
                                  f"Alpaca applied a {x.kind.replace('_', ' ')} to {x.symbol}: the engine does not "
                                  "book this kind")
            gone.discard(x.symbol)
            foreign.pop(x.new_symbol, None)
        for sym in sorted(gone - {y.symbol for y in links}):
            wait, why = (None, "") if sym in own else self._sale_unbooked_waits(b, sym)
            why = (f"{sym} is in the ledger and gone from the broker, and Alpaca's record of the last "
                   f"{getattr(self.recent_actions, 'LOOKBACK_DAYS', 10)} days names no action of it{why}")
            self._say_not_adopted(today, "unknown", sym, "", f"gone:{sym}", why)
            due_cash = due_cash or (wait and (wait, why))
        for x in links:
            p = foreign.get(x.new_symbol)
            why = None
            if p is None:
                continue
            q = float(p.get("qty") or 0)
            if x.kind == "spin_off" and mine.get(x.symbol, 0) > 0:
                if x.ratio is None:  # QA-Ops (#275): no ratio, no count to match the venue's shares against
                    why = (f"the record gives no share ratio for {x.new_symbol}: the venue's {q:g} shares cannot "
                           "be checked")
                elif self._all_bought(b, x.symbol, x.on) and not self._held_over(b, x.symbol, x.on):
                    why = f"the run held no {x.symbol} over the ex-date {x.on}: the venue's {q:g} shares are not for it"
                elif not any(n > 0 and abs(q - math.floor(n * x.ratio + 1e-9)) <= 1
                             for n in (mine[x.symbol], self._held_for_spin_off(b, x))):
                    why = f"the venue credited {q:g} shares, the record's ratio gives {mine[x.symbol] * x.ratio:g}"
                else:
                    basis = p.get("cost_basis")
                    cost = float(basis) if basis not in (None, "") else q * float(p.get("avg_entry_price") or 0)
                    self._book("spinoff", {"run_id": b.run_id, "symbol": x.symbol, "new_symbol": x.new_symbol,
                                           "ex_date": x.on, "qty": q, "cost": round(cost, 6), "ref": x.ref,
                                           **self._spin_off_held_over(b, x)})
                    self.store.event("spin_off_adopted", {"parent": x.symbol, "symbol": x.new_symbol, "qty": q,
                                                          "cost_basis": round(cost, 2), "ex_date": x.on,
                                                          "ref": x.ref, "action": "sold at the next closing auction"},
                                     self._rid())
                    foreign.pop(x.new_symbol)
                    continue
            elif x.kind == "symbol_change" and x.symbol in gone:
                if abs(q - mine[x.symbol]) > 1e-9:
                    why = f"the venue holds {q:g} shares of {x.new_symbol}, the ledger {mine[x.symbol]:g} of {x.symbol}"
                else:
                    self._book("symbol_change", {"run_id": b.run_id, "symbol": x.symbol, "new_symbol": x.new_symbol,
                                                 "ex_date": x.on, "ref": x.ref})
                    self.store.event("symbol_change_adopted", {"symbol": x.symbol, "new_symbol": x.new_symbol,
                                                               "qty": q, "ex_date": x.on, "ref": x.ref}, self._rid())
                    foreign.pop(x.new_symbol)
                    gone.discard(x.symbol)
                    continue
            if why:
                self._say_not_adopted(today, x.kind, x.symbol, x.new_symbol, x.ref, why)
        if self._record_unread:
            return unread
        due = sorted({f"{x.new_symbol} (for {x.symbol})" for x in links if x.symbol in gone
                      and (x.kind == "symbol_change" or (x.kind == "stock_merger" and x.ratio is not None)
                           or (x.kind in SHARE_MERGERS and x.symbol in unclear))  # beside a cash merger, neither shown
                      and float((bpos.get(x.new_symbol) or {}).get("qty") or 0) <= mine.get(x.new_symbol, 0.0) + 1e-9})
        if due:
            return "shares_due", f"Alpaca has not credited the new shares yet: {', '.join(due)}"
        return due_cash

    def _adopt_before_end(self) -> tuple[str, str] | None:
        """DST seed 611082: a "Flatten and stop" (or a new run) finds a sleeve the venue holds nothing of. The run used
        to end at once; when a merger or a ticker change had removed the shares and no session start had booked it
        yet, no later step ever did (they all need a run): the ended ledger kept the shares and missed the cash, and
        the acquirer's or renamed shares stayed at the venue unsold. So the venue's actions are adopted here, before
        the run may end, by the session start's own rules and refs (`_adopt_actions`, booked once).

        #2148: also for a flat ledger, when the run traded in the last days (`_traded_lately`, from the journal, no
        broker call): a parent sold while the record was unreadable leaves its spun-off shares at the venue
        (`_adopt_spin_offs_of_sold_parents`). A run that did not is never looked at and never waits.

        None: looked at (or there is nothing to look at). Else (state, why) as `_adopt_actions` gives them: the
        command waits (`Commands._end_must_wait` has its limit) and it is read again every `LATE_RETRY_MIN` minutes.
        A sleeve the record names no action for is said (`corporate_action_not_adopted`) and does not keep the run,
        as before. Raises what a booking raised (then too it is tried again after `LATE_RETRY_MIN` minutes)."""
        if self.daily is None or self.corporate_actions is not None or self.recent_actions is None or not self.run:
            return None
        b = self.ledger.book(self._rid())
        if b is None:
            return None
        held = b.qty_by_symbol()
        if not any(q > 1e-9 for q in held.values()) and not self._traded_lately(b):
            return None
        now, last = self.now(), getattr(self, "_adopt_end_wait", None)
        if last is not None and last[0] == b.run_id and timedelta(0) <= now - last[1] \
                < timedelta(minutes=self.LATE_RETRY_MIN):
            return last[2]
        today = now.astimezone(_et()).date()
        self._adopt_end_wait = (b.run_id, now, ("booking_failed", "a corporate action could not be booked"))
        try:
            wait = self._adopt_actions(b, today)
        finally:  # also what was booked before a failure: the fail-safes read these rows
            if b.qty_by_symbol() != held:
                try:
                    self._write_positions(b, today, why="corporate action before the run's end")
                except Exception:
                    log.exception("corporate action before the run's end: the positions rows were not written")
        self._adopt_end_wait = None if wait is None else (b.run_id, now, wait)
        return wait

    def _say_not_adopted(self, today: date, kind: str, symbol: str, new_symbol: str, ref: str, why: str) -> None:
        """`corporate_action_not_adopted`, once a session per (ref, why) (#285: the late retry runs again)."""
        said = getattr(self, "_not_adopted_said", set())
        if (str(today), ref, why) in said:
            return
        self._not_adopted_said = said | {(str(today), ref, why)}
        self.store.event("corporate_action_not_adopted", {"kind": kind, "symbol": symbol, "new_symbol": new_symbol,
                                                          "why": why, "action": "entries stay blocked: check the "
                                                                                "paper account"}, self._rid())

    UNAPPLIED_AFTER_SESSIONS = 2  # #1204: weekdays after its date before an action the venue ignores is raised

    def _unapplied_actions(self, b, today: date) -> None:
        """#1204 (audit 4, E-12): `_adopt_actions` adopts a symbol change, a merger or a spin-off from what the venue
        shows, and the paper venue applies none (Alpaca support, 12 Dec, #868). Here, any such action on record for
        a held stock, from either source (Alpaca's record `recent_actions`, 10 days back; the daily store's action
        table `store_actions`, 60 days back), that the venue has not applied UNAPPLIED_AFTER_SESSIONS weekdays after
        its date, or after its process date when that is later (R18-ENGINE-1: the shares are not due before)
        (the old symbol is still at the venue; for a spin-off, the new one is not):
        - one `corporate_action_not_adopted` event per action, ever (journalled `ca_unapplied` first), naming the
          support request to make;
        - no buy and no add of that stock while it lasts (`_ca_unapplied`, read by the daily path's corporate-action
          guard, `LiveDaily._ca_cut`). Sales are never touched; the next decision keeps or sells it as before.
        R4-ENGINE-2: not a spin-off that is booked, nor one the run held no share over (`_spin_off_settled`).
        Rebuilt at every corporate-action read, so it ends once the venue applies the action. Never raises."""
        held = {s for s, q in b.qty_by_symbol().items() if q > 1e-9}
        out: dict[str, str] = {}
        store_actions = getattr(self, "store_actions", None)
        if not held or (self.recent_actions is None and store_actions is None):
            self._ca_unapplied = out
            return
        try:
            bpos = dict(self.broker.positions())
        except Exception as e:
            log.info("unapplied corporate actions: positions unreadable (%s): kept as they were", type(e).__name__)
            return
        links: list = []
        failed = False
        for name, src in (("alpaca", self.recent_actions), ("store", store_actions)):
            if src is None:
                continue
            try:
                links += [(name, x) for x in src(today, sorted(held)) or ()]
            except Exception as e:
                failed = True  # a hold already raised stays until a read answers
                log.warning("unapplied corporate actions: the %s record is unreadable (%s)", name, e)
        if failed:
            out.update({s: w for s, w in getattr(self, "_ca_unapplied", {}).items() if s in held and s in bpos})
        said = {(x.get("symbol"), x.get("kind"), x.get("on"))
                for *_, x in self.journal.entries(kinds=("ca_unapplied",)) if x.get("run_id") == b.run_id}
        for name, x in links:
            if x.kind == "split" or x.symbol not in held or not x.on or x.on > str(today):
                continue  # splits: #1180/#1181
            if x.symbol not in bpos or (x.kind == "spin_off" and x.new_symbol in bpos):
                continue  # applied (or being adopted)
            if x.kind == "spin_off" and self._spin_off_settled(b, x):
                continue
            try:
                due = max(x.on, getattr(x, "paid", ""))
                waited = int(np.busday_count(date.fromisoformat(due), today))
            except ValueError:
                continue
            if waited < self.UNAPPLIED_AFTER_SESSIONS:
                continue
            what = x.kind.replace("_", " ") + (f" into {x.new_symbol}" if x.new_symbol else "")
            out[x.symbol] = f"{what} of {x.on} not applied by the venue"
            key = (x.symbol, x.kind, x.on)
            if key in said:
                continue
            said.add(key)
            body = {"run_id": b.run_id, "symbol": x.symbol, "kind": x.kind, "new_symbol": x.new_symbol, "on": x.on,
                    "ratio": x.ratio, "ref": x.ref, "source": name, "day": str(today)}
            self.journal.append("ca_unapplied", body)
            self.store.event("corporate_action_not_adopted", {
                "kind": x.kind, "symbol": x.symbol, "new_symbol": x.new_symbol, "on": x.on, "source": name,
                "why": f"the venue has not applied the {what} of {x.on}{f', due {due},' if due != x.on else ''} after "
                       f"{waited} sessions",
                "action": f"no buys of {x.symbol} until it is applied; ask Alpaca support to apply the {what} of "
                          f"{x.symbol} to the paper account, and whether {x.symbol} stays sellable there"},
                self._rid())
        self._ca_unapplied = out

    def _spin_off_settled(self, b, x) -> bool:
        """R4-ENGINE-2: this run waits for no shares of the spin-off `x`: it is booked (also from the other source, with
        another ref), or the run bought the parent on or after its date. Only a spin-off: a merger or a symbol change
        ends the old ticker, so an old ticker at the venue is open whenever it was bought. Shares
        whose fills do not tell what was held over it (`_all_bought`): open."""
        if x.ref and x.ref in b.booked:
            return True
        if any(int(e.get("run_id", -1)) == int(b.run_id) and (e.get("symbol"), e.get("new_symbol")) == (
                x.symbol, x.new_symbol) and str(e.get("ex_date"))[:10] == str(x.on)[:10]
               for *_, e in self.journal.entries(kinds=("spinoff",))):
            return True
        return self._all_bought(b, x.symbol, x.on) and not self._held_over(b, x.symbol, x.on)

    def _adopt_split_credits(self, b, today: date, foreign: Mapping[str, dict]) -> list[str]:
        """#1181 (seed 797469109 under #1179's `paper_split_unapplied`): the paper venue did not apply a split,
        the run sold the stock, and Alpaca support's correction then credited the split's new shares to the holder
        of record. The venue holds shares of a stock the ledger no longer holds. They are adopted only when they are
        exactly the new shares of a split Alpaca's record announces, for the shares the run held over its ex-date
        (`_held_over`), and the ledger never booked that split (its key, #1158): booked as a `split_credit` to the
        sleeves that held it then (no cost: the old shares' sale realised their whole cost), one `split_booked`
        event, sold at the next closing auction. Never as foreign trading; any other count is said once and left
        to the share check (entries blocked). Returns the symbols adopted."""
        cands = sorted(s for s in foreign if self._run_trades(b, s))
        if not cands or self.recent_actions is None:
            return []
        try:
            links = [x for x in self.recent_actions(today, cands) if x.kind == "split" and x.symbol in foreign]
        except Exception as e:
            self._say_record_unread(today, "split credits", e)
            return []
        done: list[str] = []
        for x in sorted(links, key=lambda y: (y.symbol, str(y.on))):
            if x.symbol in done or not x.ratio or not x.on or str(x.on)[:10] > str(today):
                continue
            r = float(x.ratio)
            key = split_key(x.symbol, x.on, r)
            if key in b.booked or not (math.isfinite(r) and r > 1.0):
                continue
            q = float(foreign[x.symbol].get("qty") or 0)
            held = self._held_over(b, x.symbol, str(x.on)[:10])
            had = sum(held.values())
            if not had:
                continue
            new = (rounded_split_count(had * r, had, r, had + q) or math.floor(had * r + 1e-9)) - had  # R17-QA-2
            if abs(q - new) > 1e-9:
                why = (f"the venue holds {q:g} shares of {x.symbol}, which the run sold; the split of {r:g} on "
                       f"{str(x.on)[:10]} credits {new:g} new shares for the {had:g} held over its ex-date")
                said = getattr(self, "_not_adopted_said", set())
                if (str(today), key, why) not in said:
                    self._not_adopted_said = said | {(str(today), key, why)}
                    self.store.event("corporate_action_not_adopted", {"kind": "split", "symbol": x.symbol,
                                                                      "new_symbol": "", "why": why,
                                                                      "action": "entries stay blocked: check the "
                                                                                "paper account"}, self._rid())
                continue
            self._book("split_credit", {"run_id": b.run_id, "symbol": x.symbol, "ex_date": str(x.on)[:10],
                                        "ratio": r, "qty": q, "cost": 0.0, "sleeves": held, "ref": key})
            self.store.event("split_booked", {"symbol": x.symbol, "ex_date": str(x.on)[:10], "ref": key, "ratio": r,
                                              "credited": q, "sleeves": held,
                                              "note": "Alpaca support's correction of a split the paper account did "
                                                      "not apply, credited after the shares were sold: sold at the "
                                                      "next closing auction"}, self._rid())
            done.append(x.symbol)
        return done

    def _adopt_split_credits_flat(self, b, today: date) -> list[str]:
        """#1181: `_adopt_split_credits` for a run that holds nothing (only stocks it traded are looked at). Returns
        the symbols adopted."""
        try:
            bpos = self.broker.positions()
        except Exception:
            log.exception("split credits: positions unreadable")
            return []
        foreign = {s: p for s, p in bpos.items() if s not in {p.symbol for p in self.pos.values()}}
        done = self._adopt_split_credits(b, today, foreign) if foreign else []
        rest = {s: p for s, p in foreign.items() if s not in done}
        done += self._adopt_spin_offs_of_sold_parents(b, today, rest) if rest else []  # #1487
        if done:
            self._write_positions(b, today)
        return done

    def _adopt_spin_offs_of_sold_parents(self, b, today: date, foreign: Mapping[str, dict]) -> list[str]:
        """#1487 (DST seed 2797259890): the run held a parent over a spin-off's ex-date and sold it before any
        corporate-actions read could adopt the new shares (the engine down over the ex-date, then the venue's
        positions read down at the next session start, the parent sold that session). `_adopt_actions` adopts only
        for a parent held now, so the venue kept the new shares and the ledger none (every buy blocked).
        Here they are adopted from the venue's positions and Alpaca's record, never guessed: the record names a
        parent the run no longer holds but held over the ex-date (`_held_over`: its fills before that session), the
        venue holds the record's new symbol, which the run does not, and its count matches the record's ratio
        (whole shares, +-1). Booked (`spinoff`, once by its ref) to the sleeves that held the parent then, at no
        cost (the parent's sale realised its whole cost), with the spin-off origin: the daily path sells them at
        the next closing auction. Any other count is said once and left to the share check (entries blocked).
        Returns the new symbols adopted."""
        if self.recent_actions is None:
            return []
        mine = b.qty_by_symbol()
        traded = {str(body.get("symbol")) for _, _, _, body in self.journal.entries(kinds=("fill", "position"))
                  if int(body.get("run_id", -1)) == int(b.run_id) and body.get("symbol")}
        parents = sorted(s for s in traded if mine.get(s, 0.0) <= 1e-9 and s not in foreign)
        if not parents:
            return []
        try:
            links = [x for x in self._links(b, today, parents)
                     if x.kind == "spin_off" and x.symbol in parents and x.new_symbol in foreign]
        except Exception as e:
            self._say_record_unread(today, "spin-offs of sold parents", e)
            return []
        done: list[str] = []
        for x in sorted(links, key=lambda y: (y.new_symbol, str(y.on), y.ref)):
            if x.new_symbol in done or not x.on or str(x.on)[:10] > str(today) or (x.ref and x.ref in b.booked):
                continue
            held = self._held_over(b, x.symbol, str(x.on)[:10])
            had = sum(held.values())
            if not had:
                continue  # not the run's parent over the ex-date: not its shares
            q = float(foreign[x.new_symbol].get("qty") or 0)
            why = None
            if x.ratio is None:
                why = (f"the record gives no share ratio for {x.new_symbol}: the venue's {q:g} shares cannot "
                       "be checked")
            elif abs(q - math.floor(had * x.ratio + 1e-9)) > 1:
                why = (f"the venue holds {q:g} shares of {x.new_symbol}; the record's ratio gives "
                       f"{had * x.ratio:g} for the {had:g} {x.symbol} held over the ex-date {x.on}")
            if why is not None:
                said = getattr(self, "_not_adopted_said", set())
                if (str(today), x.ref, why) not in said:
                    self._not_adopted_said = said | {(str(today), x.ref, why)}
                    self.store.event("corporate_action_not_adopted", {"kind": x.kind, "symbol": x.symbol,
                                                                      "new_symbol": x.new_symbol, "why": why,
                                                                      "action": "entries stay blocked: check the "
                                                                                "paper account"}, self._rid())
                continue
            self._book("spinoff", {"run_id": b.run_id, "symbol": x.symbol, "new_symbol": x.new_symbol,
                                   "ex_date": x.on, "qty": q, "cost": 0.0, "ref": x.ref, "sleeves": held})
            self.store.event("spin_off_adopted", {"parent": x.symbol, "symbol": x.new_symbol, "qty": q,
                                                  "cost_basis": 0.0, "ex_date": x.on, "ref": x.ref,
                                                  "action": "the parent was sold before the adoption: sold at "
                                                            "the next closing auction"}, self._rid())
            done.append(x.new_symbol)
        return done

    SOLD_SPIN_RETRY_MIN = 5  # a fail-safe sale of shares the ledger lacks: the record is read again at most so often

    def _adopt_sold_spin_off(self, symbol: str, qty: float, px: float | None, session: str) -> bool:
        """Soak of 5 Dec 2026 (run 47512922743, seed 797469145): a fail-safe (the watchdog, the dead-man) sold the
        new shares of a spin-off that `_adopt_actions` never adopted, because the ledger did not hold the parent at
        any check while they were at the venue (the parent's buy filled before the ex-date, its activity came after
        the close; or the engine was down over the ex-date and the fail-safe sold the parent and the new shares).
        The sale then waited as a fill on an unknown order, its proceeds a cash difference that blocked every buy.
        Here the spin-off is adopted from the sale itself and the sourced record, never guessed: Alpaca's record
        names `symbol` as the new symbol of a parent the run held over the ex-date (its fills before that session),
        and the shares sold match the record's ratio (whole shares, +-1). They are booked to the parent's sleeves
        (`spinoff`): at the cost basis moved by the sale's value when the parent is still held, else at no cost
        (the parent's sale realised its whole cost). True when the run now holds the shares to book the sale to."""
        b = self.ledger.book(self._rid())
        if b is None or self.recent_actions is None or not qty > 0:
            return False
        if sum(s.qty for s in b.holders(symbol)) + 1e-9 >= qty:
            return True
        tried = getattr(self, "_sold_spin_tried", {})
        now = self.now()
        last = tried.get(symbol)
        if last is not None and now - last < timedelta(minutes=self.SOLD_SPIN_RETRY_MIN):
            return False
        self._sold_spin_tried = {**tried, symbol: now}
        rid = int(b.run_id)
        fills = [body for _, _, _, body in self.journal.entries(kinds=("fill",))
                 if int(body.get("run_id", -1)) == rid and body.get("symbol") != symbol]
        parents = sorted({str(f["symbol"]) for f in fills if f.get("symbol")})
        if not parents:
            return False
        today = now.astimezone(_et()).date()
        try:
            links = self._links(b, today, parents)
        except Exception as e:
            log.exception("corporate actions: Alpaca's record unreadable")
            self.store.event("corporate_actions_error", {"day": str(today), "error": str(e)[:200],
                                                         "action": f"the fail-safe's sale of {symbol} waits; "
                                                                   "read again at the next check"}, self._rid())
            return False
        for x in links:
            if x.kind in ("stock_merger", "symbol_change") and x.new_symbol == symbol and x.symbol in parents \
                    and x.on and session >= x.on:
                # #1510 (soak seeds 760524406, 934843238): a ticker change of a buy booked late, its new shares
                # sold by the fail-safe before any read could adopt it
                if self._adopt_sold_ticker_change(b, x, qty, today):
                    return sum(s.qty for s in b.holders(symbol)) + 1e-9 >= qty
                continue
            if x.kind != "spin_off" or x.new_symbol != symbol or x.symbol not in parents or not x.on \
                    or session < x.on:
                continue
            held: dict[str, float] = {}  # the parent's shares each rule held over the ex-date
            for f in fills:
                if f.get("symbol") == x.symbol and str(f.get("session") or "") < x.on:
                    sign = 1.0 if f.get("side") == "buy" else -1.0
                    held[str(f["strategy"])] = held.get(str(f["strategy"]), 0.0) + sign * float(f["qty"])
            held = {k: v for k, v in held.items() if v > 1e-9}
            had = sum(held.values())
            why = None
            if not had:
                why = f"the run held no {x.symbol} over the ex-date {x.on}"
            elif x.ratio is None:
                why = f"the record gives no share ratio for {symbol}: the {qty:g} shares sold cannot be checked"
            elif abs(qty - math.floor(had * x.ratio + 1e-9)) > 1:
                why = f"a fail-safe sold {qty:g} shares of {symbol}, the record's ratio gives {had * x.ratio:g}"
            if why is not None:
                said = getattr(self, "_not_adopted_said", set())
                if (str(today), x.ref, why) not in said:
                    self._not_adopted_said = said | {(str(today), x.ref, why)}
                    self.store.event("corporate_action_not_adopted", {"kind": x.kind, "symbol": x.symbol,
                                                                      "new_symbol": symbol, "why": why,
                                                                      "action": "entries stay blocked: check the "
                                                                                "paper account"}, self._rid())
                continue
            holders = b.holders(x.symbol)
            cost = 0.0
            if holders:  # the parent is still held: the cost basis moves by the values (the sale's, the parent's)
                ppx = self._md_price(x.symbol)
                pq = sum(s.qty for s in holders)
                pcost = sum(s.cost for s in holders)
                if px and ppx and pq > 0:
                    cost = pcost * qty * px / (qty * px + pq * ppx)
            self._book("spinoff", {"run_id": b.run_id, "symbol": x.symbol, "new_symbol": symbol, "ex_date": x.on,
                                   "qty": float(qty), "cost": round(cost, 6), "ref": x.ref,
                                   **(self._spin_off_held_over(b, x) if holders else {"sleeves": held})})
            self.store.event("spin_off_adopted", {"parent": x.symbol, "symbol": symbol, "qty": float(qty),
                                                  "cost_basis": round(cost, 2), "ex_date": x.on, "ref": x.ref,
                                                  "action": "already sold by a fail-safe: the sale is booked to "
                                                            "these shares"}, self._rid())
            return sum(s.qty for s in b.holders(symbol)) + 1e-9 >= qty
        return False

    def _adopt_sold_ticker_change(self, b, x, qty: float, today: date) -> bool:
        """#1510 (nightly soak 18-21 Dec, seeds 760524406, 934843238): the run bought `x.symbol` before a ticker
        change (a stock merger or a symbol change) the venue applied, the buy's activity came after it, and a
        fail-safe (the watchdog, the dead-man) sold the new shares (`x.new_symbol`) before the ledger booked the buy.
        `_adopt_actions` never saw the new shares and the old ones together, so the late buy stayed in the ledger
        under the old ticker against a flat venue, and the sale a fill on an unknown order (every buy blocked).
        Here the change is adopted from the sale and Alpaca's record, never guessed, as `_adopt_sold_spin_off` does
        for a spin-off: the ledger holds the old ticker now and nothing of the new one, all of it held over the
        ex-date (`_held_over`), the venue holds none of the old ticker (it applied the change), and the shares sold
        match the record (a merger: its ratio, whole shares +-1; a symbol change: the same count). Booked as
        `_adopt_actions` books it (`stock_merger` with the cash in lieu Alpaca posted, or `symbol_change`); the
        fail-safe's sale is then booked to the new shares by the caller. Anything else is said once a session and
        left as it is (entries blocked). True when booked."""
        if (x.ref and x.ref in b.booked) or b.holders(x.new_symbol):
            return False
        had = sum(s.qty for s in b.holders(x.symbol))
        over = sum(self._held_over(b, x.symbol, str(x.on)[:10]).values())
        why = None
        try:
            venue_old = float((self.broker.positions().get(x.symbol) or {}).get("qty") or 0.0)
        except Exception as e:  # fail closed: read again at the next check
            log.info("ticker change %s -> %s: the venue's positions unreadable (%s)", x.symbol, x.new_symbol,
                     type(e).__name__)
            return False
        if had <= 1e-9:
            return False  # the old ticker's buy is not booked yet: the sale waits for it
        if abs(over - had) > 1e-9:
            why = (f"the ledger holds {had:g} {x.symbol}, {over:g} of them over the ex-date {x.on}: the change "
                   "cannot be matched to the fail-safe's sale")
        elif venue_old > 1e-9:
            why = f"the venue still holds {venue_old:g} {x.symbol}: the change is not applied there"
        elif x.kind == "stock_merger" and x.ratio is None:
            why = f"the record gives no share ratio for {x.new_symbol}: the {qty:g} shares sold cannot be checked"
        elif x.kind == "stock_merger" and abs(qty - math.floor(had * float(x.ratio) + 1e-9)) > 1:
            why = (f"a fail-safe sold {qty:g} shares of {x.new_symbol}, the record's ratio gives "
                   f"{had * float(x.ratio):g}")
        elif x.kind == "symbol_change" and abs(qty - had) > 1e-9:
            why = f"a fail-safe sold {qty:g} shares of {x.new_symbol}, the ledger holds {had:g} of {x.symbol}"
        if why is not None:
            self._say_not_adopted(today, x.kind, x.symbol, x.new_symbol, x.ref, why)
            return False
        if x.kind == "stock_merger":
            return self._book_stock_merger(b, x, today, {x.new_symbol: {"qty": qty}}, b.qty_by_symbol())
        self._book("symbol_change", {"run_id": b.run_id, "symbol": x.symbol, "new_symbol": x.new_symbol,
                                     "ex_date": x.on, "ref": x.ref})
        self.store.event("symbol_change_adopted", {"symbol": x.symbol, "new_symbol": x.new_symbol, "qty": qty,
                                                   "ex_date": x.on, "ref": x.ref,
                                                   "action": "already sold by a fail-safe: the sale is booked to "
                                                             "these shares"}, self._rid())
        return True

    def _book_stock_merger(self, b, x, today: date, bpos: Mapping, mine: Mapping) -> bool:
        """#856 (audit 3 E-9): adopt a stock-for-stock merger the venue applied (see `_adopt_actions`). True when it
        was booked; else it is said once a session and the books stay as they are (entries blocked)."""
        p = bpos.get(x.new_symbol)
        had = float(mine.get(x.symbol, 0.0))
        credited = float(p.get("qty") or 0) - float(mine.get(x.new_symbol, 0.0)) if p is not None else 0.0
        why = None
        if x.ratio is None:
            why = f"the record gives no share ratio for {x.new_symbol}: the venue's shares cannot be checked"
        elif p is None or credited <= 0:
            why = f"the venue holds no new shares of {x.new_symbol} for the {had:g} of {x.symbol}"
        elif abs(credited - math.floor(had * x.ratio + 1e-9)) > 1:
            why = (f"the venue credited {credited:g} shares of {x.new_symbol}, "
                   f"the record's ratio gives {had * x.ratio:g}")
        if why is not None:
            said = getattr(self, "_not_adopted_said", set())
            if (str(today), x.ref, why) not in said:
                self._not_adopted_said = said | {(str(today), x.ref, why)}
                self.store.event("corporate_action_not_adopted", {"kind": x.kind, "symbol": x.symbol,
                                                                  "new_symbol": x.new_symbol, "why": why,
                                                                  "action": "entries stay blocked: check the "
                                                                            "paper account"}, self._rid())
            return False
        cash = 0.0
        if had * x.ratio - credited > 1e-9:  # a fraction: Alpaca's cash in lieu, when it has posted it
            try:
                for r in self.broker.activities(self.now() - timedelta(days=10), types=("MA",)):
                    if r.get("symbol") in (x.symbol, x.new_symbol) and float(r.get("qty") or 0) == 0:
                        amt = payloads.number(r.get("net_amount"), "net_amount")
                        cash += amt if amt > 0 else 0.0
            except Exception:
                log.exception("stock merger %s: Alpaca's MA rows unreadable (no cash in lieu booked)", x.symbol)
                cash = 0.0
        self._book("stock_merger", {"run_id": b.run_id, "symbol": x.symbol, "new_symbol": x.new_symbol,
                                    "ex_date": x.on, "ratio": float(x.ratio), "qty": credited,
                                    "cash": round(cash, 6), "ref": x.ref})
        # the registered event of an adopted ticker change (event_names, kb_health 0055), with the kind said
        self.store.event("symbol_change_adopted", {"kind": "stock_merger", "symbol": x.symbol,
                                                   "new_symbol": x.new_symbol, "qty": credited,
                                                   "ratio": float(x.ratio), "cash_in_lieu": round(cash, 2),
                                                   "ex_date": x.on, "ref": x.ref,
                                                   "action": "held as the acquirer; the rule's next decision "
                                                             "keeps or sells it"}, self._rid())
        return True

    def _merger_cash_px(self, x, qty: float) -> float | None:
        """The cash a share Alpaca paid for the merger `x`: its MA cash rows over the shares they removed (else over the
        ledger's `qty`). None: it posted none that can be read. Raises when the rows cannot be read at all."""
        paid, removed = self._merger_rows(x)
        # triage 4 (seed 2797266896): Alpaca's cash is for every share it removed, not for the ledger's: a
        # part booked late (an execution whose activity came after the merger) is priced the same, so the
        # cash is paid once in all, not once per part
        if paid > 0 and removed > 1e-9:
            return paid / removed
        if paid > 0 and qty > 0:
            return paid / qty
        return None

    def _merger_rows(self, x) -> tuple[float, float]:
        """The cash paid and the shares removed in Alpaca's MA rows of `x.symbol`, of the last 10 days or, when that is
        longer ago, since the merger's date (round 18: one can be on record for 60 days), but no old row of before the
        run held these shares: it is not for them. Raises when they cannot be read."""
        since = self.now() - timedelta(days=10)
        if len(x.on) == 10:  # a day early: a row has only a date
            on = datetime.fromisoformat(x.on).replace(tzinfo=_et()) - timedelta(days=1)
            if on < since:
                since = min(since, max(on, self._held_from(self.ledger.book(self._rid()), x.symbol)))
        rows = self.broker.activities(since, types=("MA",))
        paid = removed = 0.0
        for r in rows:
            if r.get("symbol") != x.symbol:
                continue
            try:  # QA-Ops on #545: only a finite amount is Alpaca's cash (else the record's rate is used)
                amt = payloads.number(r.get("net_amount"), "net_amount")
            except PayloadError as e:
                self._payload_refused(f"alpaca:{r.get('id')}", f"cash merger {x.symbol}: {e}")
                paid = 0.0
                break
            paid += amt if amt > 0 else 0.0
            try:  # the removal row names the shares removed (a negative quantity)
                q = float(r.get("qty") or 0.0)
            except (TypeError, ValueError):
                q = 0.0
            removed += -q if math.isfinite(q) and q < 0 else 0.0
        return paid, removed

    def _held_from(self, b, symbol: str) -> datetime:
        """Since when the run can hold its shares of `symbol`: the first day of its holdings, else the run's start."""
        since = self._run_started()
        opened = [str(s.opened)[:10] for s in b.holders(symbol)]
        if opened and all(len(d) == 10 for d in opened):
            since = max(since, datetime.fromisoformat(min(opened)).replace(tzinfo=_et()))
        return since

    def _unbooked_sale(self, b, symbol: str) -> tuple[str, float | None] | None:
        """A sale of `symbol` at the venue, since the run holds it, that the books do not have: the reason its shares
        are gone. (what, None) when the engine books it by itself (its own order, or a fail-safe's; also while its
        order cannot be read), else (what, the shares of all such sales), else None. Raises when the venue's fills
        cannot be read."""
        om = getattr(self.daily, "om", None)
        orders = list(om.orders.values()) if om is not None else []
        if any(r.symbol == symbol and r.side == "sell" and r.cum > max(r.booked, r.waived) + 1e-9 for r in orders):
            return f"the run's own sale of {symbol}", None
        done = {str(e.get("activity")) for *_, e in self.journal.entries(kinds=("fill", "om_fill", "om_covered"))}
        booked = self._own() - set(self._md_exits)  # the engine's own orders outside the order manager
        booked |= {i for i, c in om.by_id.items() if c in om.owner_booked} if om is not None else set()
        other: dict[str, tuple[str, float]] = {}  # activity -> (what, shares)
        for a in self.broker.activities(self._held_from(b, symbol), types=("FILL",)):  # not of shares held before these
            oid = str(a.get("order_id"))
            if a.get("symbol") != symbol or not str(a.get("side")).startswith("sell") or str(a.get("id")) in done \
                    or oid in booked:
                continue
            own = oid in self._md_exits or (om is not None and oid in om.by_id) \
                or oid in self.daily._watchdog_closes() or self.daily._failsafe_sale_id(oid, symbol) is not None \
                or bool(self.daily._failsafe_stops.get(oid))
            unread = not own and oid not in self.daily._failsafe_ids  # a failed read of the order: whose, not known yet
            what = (f"a sale of {a.get('qty')} {symbol} at ${a.get('price')} (order {oid}"
                    f"{', which could not be read' if unread else ''})")
            if own or unread:
                return what, None
            other[str(a.get("id"))] = what, float(a.get("qty") or 0)
        if not other:
            return None
        first, total = next(iter(other.values()))[0], sum(q for _, q in other.values())
        return first if len(other) == 1 else f"sales of {total:g} {symbol} in all, the first {first}", total

    def _sale_unbooked_waits(self, b, symbol: str) -> tuple[str | None, str]:
        """R19-ENGINE-1: no action on record explains why `symbol` is gone from the venue, and the read of the fills
        did not either. (the state in which the run's end waits, or None; what to add to the alarm)."""
        try:
            sale = self._unbooked_sale(b, symbol)
        except Exception as e:
            log.warning("%s is gone from the broker: its fills unreadable (%s)", symbol, type(e).__name__)
            return "record_unread", ". The broker's sales could not be read: read again"
        if sale is None:
            return None, ""
        if sale[1] is None:
            return "cash_due", (f". The books do not have {sale[0]}: the engine books it by itself and could not yet: "
                                "tried again")
        return None, f". The books do not have {sale[0]}, and it is not the engine's or a fail-safe's: check who sold"

    def _cash_merger_waits(self, b, x, today: date) -> tuple[str, str] | None:
        """Round 18: the stock of the cash merger `x` is gone from the venue; must its cash wait? Not when Alpaca's MA
        rows show that it removed the shares. A merger that Alpaca left undone can be on record for weeks while the
        stock is sold at market (a fail-safe, or by hand): that sale explains the missing shares, and is never booked
        at the merger's price. One this run reported as not applied waits for the MA rows, because the fill of such a
        sale can come late. Any other is booked before its rows show, as ever. A sale the engine books by itself was
        tried just before (`_adopt_actions`). None: book the merger. Else what `_adopt_actions` answers for a run
        about to end ("": the run's end does not wait for it), said once a session; read again at the next check."""
        end, sale, unread = "", None, False
        paid = removed = 0.0
        held = sum(s.qty for s in b.holders(x.symbol))
        try:
            paid, removed = self._merger_rows(x)
        except Exception:
            unread = True
            log.exception("cash merger %s: Alpaca's MA rows unreadable", x.symbol)
        try:
            sale = self._unbooked_sale(b, x.symbol)
        except Exception as e:
            log.warning("cash merger %s: the broker's fills unreadable (%s)", x.symbol, type(e).__name__)
            why, end = "the broker's sales could not be read, so the missing shares may have been sold", "record_unread"
        else:
            if sale is not None and removed + 1e-9 < held:
                why = f"the books do not have {sale[0]}, which explains the missing shares"
                if sale[1] is None:
                    end, why = "cash_due", f"{why}. The engine books it by itself and could not yet: tried again"
                elif sale[1] + 1e-9 < held:
                    why = (f"the books do not have {sale[0]}, which explains at most {sale[1]:g} of the {held:g} "
                           "missing shares")
            elif sale is None and not paid > 0 and not removed > 0 and any(
                    (e.get("run_id"), e.get("symbol"), e.get("kind")) == (b.run_id, x.symbol, x.kind)
                    for *_, e in self.journal.entries(kinds=("ca_unapplied",))):
                why, end = "the broker shows no payment for it yet (no MA row): booked when it does", "cash_due"
                if unread:
                    why, end = "the broker's payment rows (MA) could not be read: read again", "record_unread"
            else:
                return None
        why = f"{x.symbol} is gone from the broker, but its cash merger at ${float(x.ratio):g} is not booked: {why}"
        self._say_not_adopted(today, x.kind, x.symbol, "", x.ref, why)
        return end, why

    def _paid_in_cash(self, b, x, other, today: date, bpos: Mapping, mine: Mapping) -> bool | None:
        """R18-ENGINE-4: Alpaca's record names a cash merger `x` AND one in shares (`other`) for one stock (PARA, 7 Aug
        2025: $15 for who asked for cash, else one PSKY a share). Which one it was is read off the venue, never
        guessed: True when it paid the record's cash (its MA rows, within 1%) and holds no new shares; False when
        it holds new shares: the merger in shares is looked at instead. None when it shows neither yet, or both: said
        once a session, nothing is booked and it is read again."""
        new = float((bpos.get(other.new_symbol) or {}).get("qty") or 0) - float(mine.get(other.new_symbol, 0.0))
        px = None
        try:
            px = self._merger_cash_px(x, float(mine.get(x.symbol, 0.0)))
        except Exception:
            log.exception("merger of %s: Alpaca's MA rows unreadable", x.symbol)
        cash = px is not None and abs(px - float(x.ratio)) <= 0.01 * float(x.ratio)
        if new > 1e-9 and not cash:
            return False
        if cash and not new > 1e-9:
            return True
        self._say_not_adopted(today, x.kind, x.symbol, other.new_symbol, x.ref,
                              f"Alpaca's record names two mergers of {x.symbol}, for ${float(x.ratio):g} in cash "
                              f"and for shares of {other.new_symbol}, and the broker shows "
                              f"{'both' if cash else 'neither'}: nothing is booked")
        return None

    def _book_cash_merger(self, b, x, today: date) -> None:
        """#266: Alpaca removed a held position and paid cash for it under a sourced cash-merger record: every
        sleeve of the stock is closed at the cash price (a `fill` sale with no fee, reason `cash_merger`), so the
        cash is in the ledger, the sleeve is gone and nothing tries to sell it. The price is Alpaca's own cash
        (its MA cash row over the shares held) when it has posted it, else the record's rate."""
        qty = sum(s.qty for s in b.holders(x.symbol))
        px = float(x.ratio)
        try:
            px = self._merger_cash_px(x, qty) or px
        except Exception:
            log.exception("cash merger %s: Alpaca's MA rows unreadable (the record's rate is used)", x.symbol)
        for s in list(b.holders(x.symbol)):
            self._book("fill", {"run_id": b.run_id, "strategy": s.strategy, "symbol": x.symbol, "side": "sell",
                                "qty": s.qty, "px": px, "fees": 0.0, "reason": "cash_merger", "ref": x.ref,
                                "session": str(today), "ts": self.now()})
        self.store.event("cash_merger_booked", {"symbol": x.symbol, "qty": qty, "price": round(px, 6),
                                                "cash": round(qty * px, 2), "ex_date": x.on, "ref": x.ref},
                         self._rid())
        # soak of 30 Nov 2026 (seed 797022191): the stock is gone, so a stop of the daily path resting in it (an
        # adopted fail-safe stop) protects nothing; Alpaca cancels such orders only for some correspondents
        if self.daily is not None and hasattr(self.daily, "cancel_symbol"):
            try:
                self.daily.cancel_symbol(x.symbol, "cash_merger")
            except Exception:
                log.exception("cash merger %s: its working orders not cancelled", x.symbol)

    def _dividends_read(self, b, day: date) -> None:
        """R19-ENGINE-4: the ex-dates of the session `day` are read for this run (journalled once): `_missed_dividends`
        never reads them again, so a rate that Alpaca corrects later is not booked beside the first."""
        if self.corporate_actions is None and self.ex_dividends is not None and str(day) not in self._days_read(b):
            self.journal.append("div_read", {"run_id": b.run_id, "day": str(day)})

    def _days_read(self, b) -> set[str]:
        return {str(e["day"]) for *_, e in self.journal.entries(kinds=("div_read",)) if e.get("run_id") == b.run_id}

    MISSED_DAYS = 45  # an ex-date missed longer ago is not read any more (at most one request per session)

    def _missed_dividends(self, b, before: date) -> None:
        """R19-ENGINE-4: the ex-dates of the sessions before `before` whose dividends this run never read, because the
        engine was off (or Alpaca unreadable) for all of them: each read and accrued as on its day, for the shares held
        at its open (`_held_at_missed`), also of a stock sold since. Alpaca's paper account never pays them, so no
        later payment would have booked them. Only sessions after the first one read: a run without any (from before
        this was journalled, or taken over with a new journal) looks at nothing older than its next session.

        The fills are read first (a fail-safe may have sold while the engine was off). While the venue's count of a
        stock is not the books', what was held is not known: that session is read again at the next read. Never raises:
        a failed read is said and tried again then, and holds nothing (today's own read has its rules)."""
        if b is None or self.corporate_actions is not None or self.ex_dividends is None:
            return
        read = self._days_read(b)
        if not read:
            return
        d = max(date.fromisoformat(min(read)), before - timedelta(days=self.MISSED_DAYS)) + timedelta(days=1)
        days = [x for x in (d + timedelta(days=k) for k in range((before - d).days))
                if str(x) not in read and x.weekday() < 5 and local_session(x) is not False]
        if not days:
            return
        self._daily_step("sync", lambda: self.daily.sync(force=True))
        try:
            bpos = self.broker.positions()
            other = {s for s, q in b.qty_by_symbol().items()
                     if abs(float((bpos.get(s) or {}).get("qty") or 0) - q) > 1e-9}
            for x in days:
                if self._accrue_dividends(b, before, missed=x, unclear=other):
                    self._dividends_read(b, x)
        except Exception as e:
            log.exception("the dividends of missed sessions (%s to %s) not read", days[0], days[-1])
            self.store.event("corporate_actions_error", {
                "day": str(before), "error": str(e)[:200],
                "action": f"the dividends of the missed sessions {days[0]} to {days[-1]} are read again at the next "
                          "session start"}, self._rid())

    def _held_at_missed(self, b, symbol: str, on: str) -> dict[str, float]:
        """R19-ENGINE-4: strategy -> the shares of `symbol` held at the open of the past ex-date `on`, in shares of
        that day. From the run's fills before it when they tell all (`_all_bought`: then a split booked since does not
        matter), else what is held now less the trades since (`_held_at_open`). A split of the days before `on` that
        the engine missed too is on Alpaca's record and not in the books yet: the shares held over it are counted
        after it. One on the day itself is not, as on any other ex-date (the dividend is booked first)."""
        told = self._all_bought(b, symbol, on)
        if not told and any(e.get("run_id") == b.run_id and e.get("symbol") == symbol and split_ex_date(e) > on
                            for *_, e in self.journal.entries(kinds=("split",))):
            log.warning("dividend of %s, ex-date %s: a split was booked since and the fills do not tell what was held: "
                        "not booked", symbol, on)
            return {}
        out = self._held_over(b, symbol, on) if told else self._held_at_open(b, symbol, on)
        if not out or self.recent_actions is None:
            return out
        for x in self.recent_actions(self.now().astimezone(_et()).date(), [symbol]) or ():
            if x.kind == "split" and x.symbol == symbol and x.ratio and x.on < on \
                    and split_key(symbol, x.on, x.ratio) not in b.booked:
                for k, q in self._held_over(b, symbol, x.on).items():
                    if k in out:
                        out[k] += min(q, out[k]) * (float(x.ratio) - 1)
        return out

    def _accrue_dividends(self, b, today: date, missed: date | None = None, unclear=()) -> bool:
        """S78 (#118): the dividends going ex today, booked to the sleeves holding the stock at this open (they held
        it over the last close) and journalled as receivables until Alpaca pays them.

        #1395: only the shares held over the last close are entitled. This step also runs inside the ex-date session
        (`_late_actions` for a fresh holding, a restart), when the sleeves already hold the session's own buys: the
        accrual is taken on the shares as of the open (`_held_at_open`). Nothing held at the open: no accrual (the
        venue pays none). A book that traded the stock in the session is booked by amount in that split (`by`, the
        ledger's #1307 form); an untouched book exactly as before (per share).

        R19-ENGINE-4: `missed`, a past session instead of today (`_missed_dividends`): also for the stocks sold since,
        always by amount. False when a dividend of a stock in `unclear` was left for the next read."""
        held = {sym for (_, sym), sl in b.sleeves.items() if sl.qty > 0}
        if missed is not None:
            held |= {str(f.get("symbol")) for *_, f in self.journal.entries(kinds=("fill",))
                     if f.get("run_id") == b.run_id and _trade_day(f) >= str(missed)}
        done = True
        known = {e[3]["ref"] for e in self.journal.entries(kinds=("div_accrual",))}  # ever accrued (review B3)
        booked = {(e.get("run_id"), e.get("symbol"), e.get("ex_date"), e.get("per_share"))
                  for *_, e in self.journal.entries(kinds=("div_accrual",))}
        for x in self.ex_dividends(missed or today, sorted(held)) or ():
            if x.ref in known or (missed is None and not b.holders(x.symbol)):
                continue
            if missed is not None and venue_pays(self.broker) and any(
                    e.get("run_id") == b.run_id and e.get("symbol") == x.symbol and str(e.get("ex_date")) >= x.ex_date
                    and str(e.get("ref")).startswith("alpaca:") for *_, e in self.journal.entries(kinds=("dividend",))):
                continue  # paid, and booked at its payment, before its ex-date could be read
            if x.symbol in unclear:
                log.warning("dividend %s: the broker's count of %s is not the books': read again later", x.ref,
                            x.symbol)
                done = False
                continue
            now = {s.strategy: s.qty for s in b.holders(x.symbol)}
            at_open = self._held_at_open(b, x.symbol, x.ex_date) if missed is None \
                else self._held_at_missed(b, x.symbol, x.ex_date)
            tq = sum(at_open.values())
            if tq <= 1e-9:
                log.info("dividend %s: no shares of %s held over the close before its ex-date %s: nothing accrued",
                         x.ref, x.symbol, x.ex_date)
                continue
            amount = x.per_share * tq
            by = {k: q / tq for k, q in at_open.items()}  # #1307: the accrual's split, for the payment's difference
            note, what = None, (b.run_id, x.symbol, x.ex_date, x.per_share)
            if what in booked:  # R18-ENGINE-3: real (F, 18 Feb 2025) or one listed twice (TDG): never dropped
                note = (f"Alpaca lists two dividends of ${x.per_share:g} a share for this stock and ex-date, and both "
                        "are booked. Two can be right (a regular and a special one); if the company paid only one, "
                        "this one is too much")
                log.warning("dividend %s: %s", x.ref, note)
            booked.add(what)
            if missed is not None:  # a session closed already without it: no gain of today
                self._book_dividend_by(b, x.symbol, x.ex_date, round(amount, 6), by, x.ref,
                                       note or f"the engine did not run on its ex-date {x.ex_date}: booked now",
                                       closed=bool(b.closes) and b.closes[-1].session >= x.ex_date)
            elif at_open == now:
                self._book_action(b, Action(x.symbol, x.ex_date, "dividend", per_share=x.per_share, ref=x.ref), note)
            else:
                self._book_dividend_by(b, x.symbol, x.ex_date, round(amount, 6), by, x.ref, note)
            self.journal.append("div_accrual", {"ref": x.ref, "symbol": x.symbol, "ex_date": x.ex_date,
                                                "pay_date": x.pay_date, "per_share": x.per_share,
                                                "amount": round(amount, 6), "run_id": b.run_id, "by": by})
        if missed is None:
            self._dividends_read(b, today)
        return done

    def _held_at_open(self, b, symbol: str, ex_date: str) -> dict[str, float]:
        """#1395: strategy -> the shares of `symbol` each sleeve held at the ex-date's open: its quantity now, less
        the run's journalled fills that traded on or after the ex-date (buys out, sales back: a share sold on the
        ex-date was held over the close). A fill whose trade day is unknown counts as held over (as `_held_over`)."""
        out = {s.strategy: s.qty for s in b.holders(symbol)}
        on = str(ex_date)[:10]
        for f in self._run_trades(b, symbol):
            day = _trade_day(f)
            if f["_kind"] != "fill" or not day or day < on:
                continue
            k = str(f.get("strategy"))
            q = float(f.get("qty") or 0)
            out[k] = out.get(k, 0.0) + (-q if f.get("side") == "buy" else q)
        # #1779 (DST seed 130): shares a spin-off or a stock merger delivered on or after the ex-date were not held
        # over the last close either (the venue entitles none of them). Their split among the rules: the entry's
        # `sleeves` when it names them, else the rules' holdings now.
        rid = int(b.run_id)
        for *_, e in self.journal.entries(kinds=("spinoff", "stock_merger")):
            if e.get("new_symbol") != symbol or int(e.get("run_id", -1)) != rid or str(e.get("ex_date"))[:10] < on:
                continue
            q = float(e.get("qty") or 0)
            w = {str(k): float(v) for k, v in dict(e.get("sleeves") or {}).items() if float(v) > 0} \
                or {k: v for k, v in out.items() if v > 1e-9}
            tw = sum(w.values())
            for k, v in w.items():
                out[k] = out.get(k, 0.0) - q * v / tw if tw > 0 else out.get(k, 0.0)
        return {k: q for k, q in out.items() if q > 1e-9}

    def _book_dividend_by(self, b, symbol: str, ex_date: str, amount: float, by: Mapping, ref: str,
                          note: str | None = None, closed: bool = False) -> None:
        """#1395: an ex-date dividend booked as an amount in the split `by` (the ledger's `dividend` with `by`), with
        the day's adjustment and the `dividend_booked` event of `_book_action`. `closed` (R19-ENGINE-4): it belongs to
        a session that is closed, so it moves today's start equity, not today's result (`Book.late_dividends`)."""
        if ref in b.booked:
            return
        div0 = b.dividends_total
        self._book("dividend", {"run_id": b.run_id, "symbol": symbol, "ex_date": ex_date, "amount": amount,
                                "ref": ref, "by": dict(by), **({"closed": True} if closed else {})})
        if self.day is not None and closed:
            self.day.start_equity += b.dividends_total - div0
        elif self.day is not None:
            self.day.adjust += b.dividends_total - div0
        if b.dividends_total != div0:
            self.store.event("dividend_booked", {"symbol": symbol, "ex_date": ex_date, "ref": ref, "ratio": None,
                                                 "cash": round(b.dividends_total - div0, 4), "note": note},
                             self._rid())

    ACTIVITY_DAYS = 10  # the activities read's window (`_corporate_activities`)

    def _traded_lately(self, b) -> bool:
        """#1547 (E46-3): the run has a fill or an imported position within the activities read's window, so a
        dividend of a stock it sold since may still be paid into its cash."""
        since = (self.now() - timedelta(days=self.ACTIVITY_DAYS)).astimezone(_et()).date().isoformat()
        rid = int(b.run_id)
        return any(int(body.get("run_id", -1)) == rid and (not _trade_day(body) or _trade_day(body) >= since)
                   for _, _, _, body in self.journal.entries(kinds=("fill", "position")))

    def _flat_dividends(self, b, today: date) -> None:
        """#1547 (audit 6, E46-3): the book is flat but traded within the activities read's window: the dividend
        activities are read and those of stocks sold since are booked (`_book_unheld_dividend`). Before, nothing was
        read while the book was flat and such a payment was never booked. A failed read is one
        `corporate_actions_error` event; the next session start reads again (no buy is held: nothing is held)."""
        try:
            rows = self._match_dividend_payments(self._corporate_activities(today))
            self._say_overdue_dividends(today)
            acts = actions_from_activities([r for r in rows if not share_row(r)],
                                           {}, {})
        except Exception as e:
            log.exception("dividend activities unavailable (flat book)")
            self.store.event("corporate_actions_error", {"day": str(today), "error": str(e)[:200],
                                                         "action": "read again at the next session start"},
                             self._rid())
            return
        for a in acts:
            if a.kind == "dividend":
                self._book_unheld_dividend(b, a, rows)

    def _book_unheld_dividend(self, b, a: Action, rows: list[dict]) -> None:
        """#1547 (audit 6, E46-3): a dividend activity (a DIV payment with no ex-date accrual, or its DIVNRA / DIVFEE
        rows) of a stock no sleeve holds any more. The venue paid it into the account's cash after the run began, so
        it is booked to the run's cash, once by its activity id, in the ledger's amount form (`by`, #1307): split
        over the strategies by the shares each bought of the stock in this run (none: the run's cash only). Before,
        `_book_action` dropped it for want of a holder and the ledger's cash stayed below the broker's for good.
        A row posted before the run's cash baseline is already in that baseline and is not booked. Live only:
        research's daily-store actions pay only holders (`_book_action`)."""
        if a.amount is None or not a.ref.startswith("alpaca:") or a.ref in b.booked:
            return
        row = next((r for r in rows if f"alpaca:{r.get('id')}" == a.ref), None)
        if row is None or not _posted_since(row, self._run_started()):
            return
        bought: dict[str, float] = {}
        for f in self._run_trades(b, a.symbol):
            if f["_kind"] == "position" or f.get("side") == "buy":
                k = str(f.get("strategy"))
                bought[k] = bought.get(k, 0.0) + float(f.get("qty") or 0)
        tot = sum(q for q in bought.values() if q > 0)
        by = {k: q / tot for k, q in bought.items() if q > 0} if tot > 0 else {}
        div0 = b.dividends_total
        self._book("dividend", {"run_id": b.run_id, "symbol": a.symbol, "ex_date": a.ex_date,
                                "amount": float(a.amount), "ref": a.ref, "by": by})
        if self.day is not None:
            self.day.adjust += b.dividends_total - div0
        if b.dividends_total != div0:
            self.store.event("dividend_booked", {"symbol": a.symbol, "ex_date": a.ex_date, "ref": a.ref,
                                                 "ratio": None, "cash": round(b.dividends_total - div0, 4),
                                                 "note": "paid for shares no longer held (no ex-date accrual)"},
                             self._rid())

    def _say_overdue_dividends(self, today: date) -> None:
        """#1593 (audit 6, E46-7): an accrual still unpaid long after its pay date (`dividends.overdue_accruals`)
        is said once, ever (journalled `div_overdue` first): a `dividend_difference` event, paid 0. From then on it
        no longer counts as receivable (`receivable(..., as_of)`), so the reconciliation shows the missing cash; the
        owner's acceptance of that difference is its write-off. A late payment still matches the accrual.

        R8-ENGINE-1: at a venue that never pays dividends (`dividends.venue_pays`) nothing is missing: the accrual
        stays in the expected cash and is said once as information (`dividend_unpaid`)."""
        pays = venue_pays(self.broker)
        entries = self.journal.entries(kinds=("div_accrual", "div_paid", "div_overdue"))
        said = {e[3].get("ref") for e in entries if e[2] == "div_overdue"}
        for acc in overdue_accruals([e for e in entries if e[2] != "div_overdue"], today):
            if acc["ref"] in said:
                continue
            self.journal.append("div_overdue", {"ref": acc["ref"], "run_id": acc.get("run_id"), "day": str(today)})
            if not pays:
                self.store.event("dividend_unpaid", {
                    "ref": acc["ref"], "symbol": acc.get("symbol"), "ex_date": acc.get("ex_date"),
                    "accrued": round(float(acc.get("amount") or 0), 2), "pay_date": acc.get("pay_date"),
                    "note": "the paper account does not pay dividends: this one stays in the run's value and is not "
                            "in the broker's cash. Nothing to do"}, self._rid())
                continue
            self.store.event("dividend_difference", {
                "ref": acc["ref"], "symbol": acc.get("symbol"), "accrued": round(float(acc.get("amount") or 0), 2),
                "paid": 0.0, "booked": 0.0, "overdue": True, "ex_date": acc.get("ex_date"),
                "pay_date": acc.get("pay_date"),
                "action": "the accrued dividend was never paid: the reconciliation now shows it as a cash "
                          "difference; check the paper account, then accept the difference (its write-off)"},
                self._rid())

    def _match_dividend_payments(self, rows: list[dict]) -> list[dict]:
        """S78: a DIV payment that pays an accrual is not booked again (journalled as `div_paid`); every other row
        goes on to be booked as before (a payment with no accrual is booked when paid)."""
        entries = self.journal.entries(kinds=("div_accrual", "div_paid"))
        paid = {e[3].get("activity") for e in entries if e[2] == "div_paid"}
        acc = open_accruals(entries)
        out = []
        seen: set[str] = set()  # #1394: a DIV row the read lists twice (one id) is matched or passed on once
        for r in rows:
            aid = f"alpaca:{r.get('id')}"
            if r.get("activity_type") != "DIV" or share_row(r):
                out.append(r)
                continue
            if aid in paid or aid in seen:
                continue  # matched on an earlier day; #1394: or listed again in this read
            seen.add(aid)
            ref = match_payment(r, acc)
            if ref is None:
                out.append(r)
                continue
            try:  # QA-Ops on #545: a payment that is not a finite amount does not close its accrual
                net = payloads.dividend_amount(r)
            except PayloadError as e:
                self._payload_refused(aid, f"dividend payment {aid} of {r.get('symbol')}: {e}")
                continue  # the accrual stays a receivable; the row is not booked either
            accrued = float(acc[ref]["amount"])
            booked = self._true_up_dividend(acc[ref], aid, net - accrued)
            self.journal.append("div_paid", {"ref": ref, "activity": aid, "net_amount": net, "accrued": accrued})
            acc.pop(ref)
            if abs(net - accrued) > 0.01:
                self.store.event("dividend_difference", {"ref": ref, "accrued": round(accrued, 2),
                                                         "paid": round(net, 2), "booked": round(booked, 2)},
                                 self._rid())
        return out

    def _true_up_dividend(self, accrual: Mapping, aid: str, diff: float) -> float:
        """#1307: a payment at a different net amount than its accrual (a withholding, a correction): the difference
        is booked once, under the payment's ref (`divpaid:<activity>`), to the strategies of the accrual in its split
        (`by`), held or not, so the ledger's cash ends at what the venue paid. Booked before its `div_paid` (a crash
        in between books it again under the same ref: skipped). An accrual journalled before its split was: the
        run's cash and dividends only, no strategy. Returns what was booked (0.0: nothing)."""
        if abs(diff) < 1e-9 or not math.isfinite(diff):
            return 0.0
        b = self.ledger.book(accrual.get("run_id") or self._rid())
        if b is None:
            return 0.0
        ref = f"divpaid:{aid}"
        if ref in b.booked:
            return diff
        by = accrual.get("by")
        if not isinstance(by, Mapping):
            by = {}
            log.warning("dividend %s paid %+.2f off its accrual, which has no split: booked to the run only",
                        accrual.get("ref"), diff)
        div0 = b.dividends_total
        self._book("dividend", {"run_id": b.run_id, "symbol": accrual.get("symbol"),
                                "ex_date": accrual.get("ex_date"), "amount": round(diff, 6), "ref": ref,
                                "by": dict(by)})
        if self.day is not None:
            self.day.adjust += b.dividends_total - div0
        return diff

    def _split_leaves_fraction(self, b, a: Action) -> bool:
        """#1510: the split leaves a fraction of a share in a sleeve (the shares held over its ex-date times the
        ratio are not whole)."""
        if a.ratio is None:
            return True
        on = a.ref.split(":")[2] if a.ref.startswith("split:") and a.ref.count(":") >= 3 else str(a.ex_date)[:10]
        return any(abs(x - round(x)) > 1e-9 for x in
                   (max(b.split_exact(s, on, float(a.ratio)), 0.0) for s in b.holders(a.symbol)))

    def _whole_split(self, b, a: Action, bpos: Mapping[str, dict], rows: list[dict]) -> Action:
        """Audit v1 #1: a live split that leaves a fraction of a share in any sleeve is booked whole
        (`Ledger._split_whole`): the sleeves end in whole shares that add up to the venue's. The venue either paid
        cash in lieu of the account's fraction (its count is whole) or kept it (its count has the fraction: `kept`,
        sold by `_sell_split_fractions`). The price of the parts that move: Alpaca's cash in lieu over the
        account's fraction when a row of the symbol carries it, else the first price after the split (the venue's
        `current_price`, then the last price, then the split-adjusted last mark). No price at all: booked as
        before (a fraction stays; the order policy refuses it and the reconciliation shows it)."""
        if a.kind != "split" or a.ratio is None or a.whole or (a.ref and a.ref in b.booked) \
                or (a.row_ref and a.row_ref in b.booked):
            return a
        r = float(a.ratio)
        holders = b.holders(a.symbol)
        on = a.ref.split(":")[2] if a.ref.startswith("split:") and a.ref.count(":") >= 3 else str(a.ex_date)[:10]
        exact = [max(b.split_exact(s, on, r), 0.0) for s in holders]  # #1446: the shares held over the ex-date
        if not holders or all(abs(x - round(x)) <= 1e-9 for x in exact):
            return a
        total = sum(exact)
        venue = (bpos.get(a.symbol) or {}).get("qty")
        now, after = sum(s.qty for s in holders), sum(b.split_exact(s, on, 0.0) for s in holders)
        blind = venue is None or abs(float(venue)) <= 1e-9 or abs(float(venue) - now) <= 1e-6
        cil = 0.0
        for row in rows:
            if row.get("symbol") == a.symbol and (share_row(row) or row.get("activity_type") == "CIL"):
                try:
                    cil += max(float(row.get("net_amount") or 0.0), 0.0)
                except (TypeError, ValueError):
                    continue
        n = None
        # R17-QA-2: not when Alpaca paid for the fraction (it was a real one), nor when a sleeve sold more than the
        # split left it (`total` counts it as none, the sum over all of them as less than none)
        if not cil > 0 and abs(total - ((now - after) * r + after)) <= 1e-9:
            n = rounded_split_count(total, now - after, r, None if blind else float(venue))
        if n is not None:  # the ratio that gives the true count; the journal keeps it, under the same key
            r = (n - after) / (now - after)
            a = replace(a, ratio=r)
            exact = [max(b.split_exact(s, on, r), 0.0) for s in holders]
            if all(abs(x - round(x)) <= 1e-9 for x in exact):
                return a
            total = float(n)
        frac = total - math.floor(total + 1e-9)
        kept = venue is not None and abs(float(venue) - round(float(venue))) > 1e-9
        px = None
        if not cil > 0 and frac > 1e-9 and (venue is None or abs(float(venue)) <= 1e-9):
            # triage 4 (seed 2797267813): the venue no longer holds the stock (a fail-safe sold it before this
            # late booking) and Alpaca paid no cash in lieu: its flat count says nothing about the fraction. The
            # fraction stays in the ledger, so the venue's sale of it (34.5, not 34) is booked against it
            kept = True
        if not cil > 0 and frac > 1e-9 and venue is not None and abs(r - 1.0) > 1e-9 \
                and abs(float(venue) - sum(s.qty for s in holders)) <= 1e-6:
            # #1593 E46-6: the venue still holds the pre-split count (the paper account does not apply splits,
            # #1179): it paid no cash in lieu, so none is booked at a guessed price. The fraction stays in the
            # ledger (not sold: the venue's count is whole) and the share check shows the split it has not applied
            kept = True
        if cil > 0 and frac > 1e-9 and not kept:
            px = cil / frac
        if px is None:
            cp = (bpos.get(a.symbol) or {}).get("current_price")
            try:
                px = float(cp) if cp not in (None, "") else None
            except (TypeError, ValueError):
                px = None
        if not (px and math.isfinite(px) and px > 0):
            px = self._md_price(a.symbol) if hasattr(self, "_md_price") else None
        if not (px and math.isfinite(px) and px > 0):
            marks = [s.mark / r for s in holders if s.mark]
            px = marks[0] if marks else None
        if not (px and math.isfinite(px) and px > 0):
            log.error("split of %s leaves a fraction and has no price: booked with the fraction", a.symbol)
            return a
        return replace(a, whole=True, kept=kept, price=float(px))

    def _sell_split_fractions(self, b, today: date, bpos: Mapping[str, dict]) -> None:
        """Audit v1 #1: the venue kept the account's fraction of a split (its count is not whole). The sleeve that
        holds it (`Ledger._split_whole`) sells it at the venue: one fractional DAY market sale through the order
        manager (`split_fraction`, its intent journalled first; an open one is reused, never doubled). Its fill is
        booked as any sale, and the books and the venue are whole again. Never raises.

        #1203 (audit 4, E-8): sent only inside the regular session of `today` (`_fraction_session_open`; the
        corporate-action read also runs after the close, where Alpaca would queue a DAY order for the next open),
        and an open `split_fraction` order of the sleeve is reused whatever its day (its client id carries the day
        it was sent, so a new day's id would have been a second sale).

        10,000-seed run of 14 Dec (seeds 2797258628, 2797258759): only while the session is open. The after-close
        read of the late corporate actions (`_late_actions_closed`) sent this market sale with the market closed;
        once the session's close is booked (`Day.finalized`) nothing is sent: the next open sells it (its session
        start, then `_retry_split_fractions`)."""
        d = getattr(self, "day", None)
        if d is not None and getattr(d, "finalized", False):
            if any(s.qty - math.floor(s.qty + 1e-9) > 1e-9 for s in b.sleeves.values()):
                log.info("split fraction of %s: the session is closed, sold at the next open", today)
            return
        rid = self._rid()
        session = str(today)
        in_session: bool | None = None
        for (strategy, sym), s in list(b.sleeves.items()):
            part = s.qty - math.floor(s.qty + 1e-9)
            venue = (bpos.get(sym) or {}).get("qty")
            if part <= 1e-9 or venue is None or abs(float(venue) - round(float(venue))) <= 1e-9:
                continue
            if in_session is None:
                in_session = self._fraction_session_open(today)
            if not in_session:
                log.info("split fraction of %s (%s): %g kept until the regular session", sym, strategy, part)
                continue
            try:
                om = self._md_om(rid)
                if om is None:
                    raise RuntimeError("no order manager for the run")
                if om.working(symbol=sym, strategy=strategy, purposes=("split_fraction",)):
                    continue  # an open sale of the fraction, of this or an earlier day: reused, never doubled
                coid = om.next_coid(rid, strategy, sym, session, "split_fraction", side="sell")
                om.submit(OrderRequest(sym, "sell", round(part, 9), "market", "day", coid), strategy=strategy,
                          purpose="split_fraction", session=session, meta={"reason": "split_fraction"},
                          override_block=True)
                log.info("split fraction of %s (%s): %g sold at the venue under %s", sym, strategy, part, coid)
            except Exception as e:
                log.exception("split fraction of %s not sold", sym)
                self.store.event("corporate_actions_error", {"day": session, "symbol": sym,
                                                             "error": f"split fraction not sold: {e}"[:200],
                                                             "action": "sold again at the next check"}, rid)

    def _fraction_session_open(self, today: date) -> bool:
        """#1203: is now inside the regular session of `today` (the engine's session: its open, up to a minute
        before its close, early closes included)? False without a session of that day. Never raises."""
        try:
            d = self.day
            if d is None or d.day != today:
                return False
            now = self.now()
            return d.open_utc <= now < d.open_utc + timedelta(minutes=int(d.n_min) - 1)
        except Exception:
            return False

    def _retry_split_fractions(self, b, bpos: Mapping[str, dict]) -> None:
        """Seed 2797251351 (10,000-seed run of 14 Dec): the session start's fraction sale was killed before its
        submit and called lost; nothing sold it again that session, the sleeve kept its fraction and the due full
        sale was refused all window ("whole shares only"). While the session is open, a fraction the venue still
        keeps (its count is not whole) is sold again, at most every `LATE_RETRY_MIN` minutes, through
        `_sell_split_fractions`: an open sale is reused, an attempt called lost is sent again under its own client
        id (`OrderManager.next_coid`), never two."""
        if not any(s.qty - math.floor(s.qty + 1e-9) > 1e-9 and (bpos.get(sym) or {}).get("qty") is not None
                   and abs(float(bpos[sym]["qty"]) - round(float(bpos[sym]["qty"]))) > 1e-9
                   for (_, sym), s in b.sleeves.items()):
            return
        d = getattr(self, "day", None)
        if d is None or getattr(d, "finalized", False):
            return
        now = self.now()
        last = getattr(self, "_frac_at", None)
        if last is not None and last[0] == d.day and timedelta(0) <= now - last[1] \
                < timedelta(minutes=self.LATE_RETRY_MIN):
            return
        self._frac_at = (d.day, now)
        self._sell_split_fractions(b, d.day, bpos)

    def _book_action(self, b, a: Action, note: str | None = None) -> None:
        if not b.holders(a.symbol):
            return
        if a.kind == "split" and ((a.ref and a.ref in b.booked) or (a.row_ref and a.row_ref in b.booked)):
            return  # audit 3 (#822): booked already (the late retry reads the same row again): not journalled twice
        div0, qty0 = b.dividends_total, b.qty_by_symbol().get(a.symbol, 0.0)
        self._book(*a.entry(b.run_id))
        if a.kind == "dividend" and self.day is not None:
            self.day.adjust += b.dividends_total - div0
        if a.kind == "split" and b.qty_by_symbol().get(a.symbol, 0.0) != qty0:
            today = str(self.day.day) if self.day else str(self.now().astimezone(_et()).date())
            if self._splits_booked[0] != today:
                self._splits_booked = (today, set())
            self._splits_booked[1].add(a.symbol)  # M9 1.1: no book-end check on that symbol's prices today
            r = float(a.ratio)
            for p in self.pos.on(a.symbol):
                s = b.sleeves.get(p.key)
                if s is None:
                    continue
                p.qty = int(round(s.qty))
                for f in ("fill", "ref", "stop", "target", "risk_ps", "atr", "shadow_entry"):
                    if getattr(p, f) is not None:
                        setattr(p, f, getattr(p, f) / r)
                self.store.update("trade", {"id": p.trade_id}, {"qty": p.qty, "features": p.features()})
        if b.qty_by_symbol().get(a.symbol, 0.0) != qty0 or b.dividends_total != div0:
            self.store.event(f"{a.kind}_booked", {"symbol": a.symbol, "ex_date": a.ex_date, "ref": a.ref,
                                                  "ratio": a.ratio, "cash": round(b.dividends_total - div0, 4),
                                                  "note": "protective orders are re-created by the order manager"
                                                  if a.kind == "split" else note}, self._rid())
