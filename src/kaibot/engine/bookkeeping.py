"""The engine's books (#694, audit 2 ticket 5.14): the ledger it attaches and journals every order call to, the
minute's ledger and the multi-day sleeves' marks, the venue's fees, the session's close (`_finalize_day`,
`_close_ledger`, a session finalised late after a restart) and the reconciliation of the ledger with the broker.

`Bookkeeping` is a mixin of `core.Engine` and holds no state of its own: every method reads and writes the
engine's attributes as before. The methods moved from engine/core.py unchanged.

Third audit, W-1 and W-5: the close `_finalize_day` books is provisional (the last minute bar before the close);
`_official_closes` books the session's official closes over it once the daily bars are in (engine/official_close.py).
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Mapping
from datetime import date, datetime, timedelta

from kaibot.broker import payloads
from kaibot.broker.payloads import PayloadError
from kaibot.engine import official_close
from kaibot.engine.clock import session_minutes
from kaibot.engine.config import ROOT
from kaibot.engine.core_common import (
    CASH_TOLERANCE_PCT,
    CASH_TOLERANCE_USD,
    MD_BAR_DEAD_MIN,
    MD_BLIND_HOLD_PCT,
    MD_BROKER_MAX_AGE_S,
    MD_SPLIT_TOL_PCT,
    Day,
    Pos,
    _close_ts,
    _et,
    _et_date,
    _holding,
    _iso,
    log,
)
from kaibot.engine.dividends import receivable, receivable_date
from kaibot.engine.execution import flatten_at_close
from kaibot.engine.failsafe import SPLIT_RATIOS, split_like
from kaibot.engine.journal import canon
from kaibot.engine.ledger import LEDGER_KINDS, Ledger, fill_trade_day, price_key
from kaibot.evaluation import gate_report

ENDED_OFFICIAL_DAYS = 10  # R3-ENGINE-1: how long the official close of an ended run's last session is asked for
OFFICIAL_STATE = ("_official_synced", "_official_next", "_official_rebase", "_official_error")  # one run's


def _price(x) -> float | None:
    """Audit 6, R6-5: `x` as a usable price (finite and above zero), else None. `if px:` let a NaN through."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


class Bookkeeping:
    # ================= multi-day sleeves (S80, #120) =================
    def _md_sleeves(self, run_id=None) -> dict:
        """The run's multi-day sleeves that are not a `Pos` of this engine: the ledger's (strategy, symbol) books of
        rules that hold across sessions (their fills come from the order manager's daily path). Empty for an
        intraday-only book, so nothing in the intraday path changes while no multi-day rule holds anything.
        `run_id`: that run's, for a caller with no started run (`daily_path_refusal` under `--check`)."""
        rid = run_id if run_id is not None else (self._rid() or (self.day.run_id if self.day else None))
        b = self.ledger.book(rid) if rid is not None else None
        if b is None:
            return {}
        return {k: sl for k, sl in b.sleeves.items()
                if sl.qty > 1e-9 and k not in self.pos and not flatten_at_close(_holding(k[0]))}

    def _md_price(self, symbol: str) -> float | None:
        """The last price of a multi-day holding: the minute bars if the symbol is in the live universe, else the
        broker's own `current_price` (Alpaca marks positions)."""
        px = _price(self.market.last_close(symbol))  # audit 6, R6-5: a NaN, an infinity or a zero is no price
        if px is not None:
            return px
        return _price((self._bpos.get(symbol) or {}).get("current_price"))

    def _close_base(self, sl) -> float:
        """The price a multi-day holding stands at without a live one: its last close (`Book.close_mark`), else its
        cost."""
        ledger = getattr(self, "ledger", None)
        b = ledger.book(self._rid() or (self.day.run_id if self.day else None)) if ledger is not None else None
        px = b.close_mark(sl) if b is not None else sl.mark
        return px if px is not None else sl.avg_cost

    def _md_live(self, symbol: str, base: float,
                 now: datetime | None = None) -> tuple[float, str, datetime | None, bool]:
        """Engine audit A3, D2: the price a multi-day holding counts at in this minute's equity (the daily loss stop,
        the book's P&L beside it, the minute row): (price, source, when it is from, fresh). `base`: its last close
        mark, else its cost.

        A minute bar that ended at most MD_BAR_DEAD_MIN minutes ago is used, as always. An older one is no price any
        more (the market data is down, or the stock is silent on IEX): the broker's own price, read at most
        MD_BROKER_MAX_AGE_S ago, is used instead, as the book's run-end check does. With neither, the holding is
        not priced now (`fresh` False) and counts at the LOWEST of the old bar, the old broker price and `base`: a
        doubtful price can show a loss, never hide one behind a gain nobody can confirm.

        A broker price that a split explains is not fresh (`_split_doubt`): with the split booked today it is not used
        at all; without one it can only show a loss.

        R1-ENGINE-2: a minute bar a split's factor away from `base`, with no split booked today (`_split_unbooked`), is
        most likely a split whose row is late: old share count, new price. It is no price then, and neither is a broker
        price that says the same: the holding counts at `base`, not fresh, and `_md_blind_check` holds new buys until
        it is clear, whatever the holding's size (a real fall of just that size is held the same way). A broker price
        that no split explains still shows its loss.

        `now`: the tick's one time, so that the equity, the book's P&L and the minute row judge the same bar and
        broker price alike (a bar crossed the 15 minutes between two of them). None: this moment."""
        now, end = now or self.now(), getattr(self.market, "last_bar_end", None)
        bar = _price(self.market.last_close(symbol))
        t = end(symbol) if bar is not None and end is not None else None
        live = bar is not None and t is not None and (now - t).total_seconds() <= MD_BAR_DEAD_MIN * 60
        split = Bookkeeping._split_unbooked(self, symbol, float(base), now)
        if live and not split:
            return bar, "minute_bar", t, True
        cp = _price((self._bpos.get(symbol) or {}).get("current_price"))
        off = Bookkeeping._split_doubt(self, symbol, float(base), cp, now) if cp is not None else None
        if off == "booked" or (off == "like" and split):
            cp = None  # the price of the old shares: neither a loss nor a gain
        if cp is not None and off is None and not (live and split) and self._bpos_ts is not None \
                and abs((now - self._bpos_ts).total_seconds()) <= MD_BROKER_MAX_AGE_S:
            return cp, "broker", self._bpos_ts, True
        old = [(float(base), "base", None)]
        old += [(bar, "minute_bar", t)] if bar is not None and not split else []
        old += [(cp, "broker", self._bpos_ts)] if cp is not None else []
        return (*min(old, key=lambda x: x[0]), False)

    def _split_doubt(self, symbol: str, base: float, cp: float, now: datetime) -> str | None:
        """Is the broker's price `cp` of a holding the price before (or after) a split, against `base`, the ledger's?
        "booked": a split of it was booked today (`_splits_booked`; after a restart, the ledger's split of today) and
        `cp` is nearer to the other side of it than to `base`: the broker has not adjusted its price yet. "like": none
        is booked, but the two are a split's factor apart (failsafe.SPLIT_RATIOS or the inverse, within
        MD_SPLIT_TOL_PCT %). None: neither."""
        move = math.log(cp / base) if base > 0 else 0.0
        ratios = Bookkeeping._splits_today(self, symbol, now)
        if any(move * math.log(r) > math.log(r) ** 2 / 2 for r in ratios if r > 0):  # the unadjusted one is at base * r
            return "booked"
        near = math.log(1 + MD_SPLIT_TOL_PCT / 100)
        return "like" if any(abs(abs(move) - math.log(r)) <= near for r in SPLIT_RATIOS) else None

    def _splits_today(self, symbol: str, now: datetime) -> list[float]:
        """The ratios of the symbol's splits booked today: in this process, or in the ledger (after a restart)."""
        today = str(now.astimezone(_et()).date())
        ledger, booked = getattr(self, "ledger", None), getattr(self, "_splits_booked", ("", ()))
        b = ledger.book(self._rid()) if ledger is not None else None
        rows = b.splits.get(symbol, ()) if b is not None else ()
        here = booked[0] == today and symbol in booked[1]
        rows = [x for x in rows if str(x["on"]) == today] or (list(rows[-1:]) if here else [])
        return [float(x["ratio"]) for x in rows]

    def _split_unbooked(self, symbol: str, base: float, now: datetime) -> bool:
        """R1-ENGINE-2: does a split that is not booked yet explain today's price of this holding? Its last minute bar
        is a split's factor away from `base`; or there is no such bar, the broker's price is, and the broker's shares
        differ from the ledger's by that same split (the price alone is taken for a loss there, as before). Never
        once a split of it is booked today: the bars and the mark are in the same shares then, and any fall counts."""
        market = getattr(self, "market", None)
        if market is None or base <= 0 or Bookkeeping._splits_today(self, symbol, now):
            return False
        bar = _price(market.last_close(symbol))
        if bar is not None:
            return Bookkeeping._split_doubt(self, symbol, base, bar, now) == "like"
        at = self._bpos.get(symbol) or {}
        cp, have = _price(at.get("current_price")), _price(at.get("qty"))
        ledger = getattr(self, "ledger", None)
        b = ledger.book(self._rid()) if ledger is not None else None
        if cp is None or have is None or b is None:
            return False
        ratio = split_like(have, float(b.qty_by_symbol().get(symbol, 0.0)))
        return ratio is not None and abs(math.log(cp / base * ratio)) <= math.log(1 + MD_SPLIT_TOL_PCT / 100)

    def _md_blind_check(self, eq: float, now: datetime | None = None) -> None:
        """Engine audit A3, D2: when holdings worth MD_BLIND_HOLD_PCT % of equity or more have no fresh price (no bar
        that counts, no broker price of this tick), the daily loss stop cannot see their loss: new buys are held
        (`_md_blind`, the `positions` hold of `entry_reason`) until the next risk step that can price them. Sales
        and stops go on. One `multi_day_book_unchecked` event per run, day and kind. An equity that is no number holds
        too. Read at every risk step (`_risk_halts`).

        R1-ENGINE-2: a holding whose price a split that is not booked explains (`_split_unbooked`) holds buys whatever
        it is worth: its loss is not counted, so nothing else would."""
        now = now or self.now()
        blind: dict[str, float] = {}
        split: set[str] = set()
        for (_, sym), sl in self._md_sleeves().items():
            base = Bookkeeping._close_base(self, sl)
            px, _, _, fresh = self._md_live(sym, base, now)
            if not fresh:
                blind[sym] = blind.get(sym, 0.0) + px * sl.qty
                if Bookkeeping._split_unbooked(self, sym, float(base), now):
                    split.add(sym)
        worth = sum(blind.values())
        if not blind or (not split and math.isfinite(eq) and eq > 0 and worth < eq * MD_BLIND_HOLD_PCT / 100):
            if self._md_blind is not None:
                log.warning("daily stop: the holdings have a fresh price again: buys allowed")
            self._md_blind = None
            return
        names = sorted(blind)
        shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
        self._md_blind = f"no fresh price for {shown}: the daily loss stop cannot see them, no new buys"
        if split:
            self._md_blind = (f"the price of {', '.join(sorted(split)[:5])} moved by a split's factor and no split is "
                              f"booked: the daily loss stop does not count it, no new buys")
        rid = self._rid()
        key = (rid, str(now.astimezone(_et()).date()), bool(split))
        if self._md_blind_said == key:
            return
        self._md_blind_said = key
        log.error("daily stop: %s (sales go on)", self._md_blind)
        if split and set(names) <= self._said_by_book_end(rid):
            return  # the book's run end says the same holdings are in doubt, in this same step: one alarm, not two
        self.store.event("multi_day_book_unchecked", {
            "run_id": rid, "why": self._md_blind, "symbols": names, "ts": now.isoformat(),
            "value": round(worth, 2), "equity": round(eq, 2) if math.isfinite(eq) else None,
            "action": "until the split is booked, or the price is no longer a split's factor away, these holdings "
                      "count at their last close and new buys wait; sales go on" if split else
                      f"no minute bar of the last {MD_BAR_DEAD_MIN:g} minutes and no price from the broker: these "
                      "holdings count at the lowest price known. New buys wait until a fresh price is read; sales "
                      "go on"}, rid)

    def _said_by_book_end(self, rid) -> set[str]:
        """The holdings the book's run-end check sets aside now and says so (`_book_doubt`); empty when not known."""
        doubt, ledger = getattr(self, "_book_doubt", None), getattr(self, "ledger", None)
        b = ledger.book(rid) if doubt is not None and ledger is not None else None
        return set(doubt(b)[1]) if b is not None else set()

    def _md_day(self, b) -> tuple[list[str], float, float]:
        """Audit 6, E46-1: the multi-day rules with a realised result since the last close in the ledger (`Book.day_by`:
        every sale and corporate-action result booked since, whenever it was booked: before the close, after it, at
        start-up or before a restart), that result against cost (what the close reports) and what every entry since
        changed at the last close marks (`Book.day_mark_by`: what the session's equity gained since its start equity,
        besides the open sleeves' move). The session's Day no longer carries it: a
        fill booked with no day, into a finalised day or before a restart was lost there."""
        if b is None:
            return [], 0.0, 0.0
        names = sorted(s for s in b.day_by if not flatten_at_close(_holding(s)))
        return (names, sum(float(b.day_by[s]) for s in names),
                sum(float(v) for s, v in sorted(b.day_mark_by.items()) if not flatten_at_close(_holding(s))))

    def _attach_ledger(self) -> None:
        """A run the ledger has not seen (it began before the ledger, or the journal is new) is imported from the
        store: its pot, its reported daily results so far (the old start equity, to the last bit), the cash its
        closed trades left and its open positions at their fills."""
        if not self.run or self.ledger.book(self.run["id"]) is not None:
            return
        if self._import_book(self.run["id"]):  # E26-2: a takeover with a fresh journal imports the multi-day book
            return
        rid, amount = self.run["id"], float(self.run["amount_usd"])
        days = self.store.select("daily_result", {"run_id": f"eq.{rid}"})
        last = max((str(r["session"]) for r in days), default="")
        late = [t for t in self.store.select("trade", {"run_id": f"eq.{rid}"})
                if t.get("exit_ts") and t.get("pnl_usd") is not None and str(_et_date(t["exit_ts"])) > last]
        cash = amount + sum(float(r["pnl_venue"]) for r in days) + sum(
            float((t.get("features") or {}).get("pnl_venue", t["pnl_usd"])) for t in late)
        self._book("run", {"run_id": rid, "amount": amount, "imported": True, "prior_cash": cash,
                           "prior_days": [min(float(r["pnl_venue"]), float(r["pnl_shadow"])) for r in days]})
        for p in self.pos.values():
            if p.status == "open" and p.fill is not None:
                self._book("position", {"run_id": rid, "strategy": p.strategy, "symbol": p.symbol, "qty": p.qty,
                                        "px": p.fill, "session": str(_et_date(p.entry_ts)) if p.entry_ts else None})

    def _import_book(self, rid) -> bool:
        """E26-2 (audit 6, #1534): a run whose closes Supabase holds (`ledger_day`) and this journal does not (a
        takeover with a fresh journal, docs/ops/ledger.md) is imported as of its last closed session: the closes,
        the cash, the sleeves at their marks (`ledger_position`), the book's peak and its end (engine/takeover.py).
        The imported shares are compared with the broker's; the start-up reconciliation then blocks buys until they
        match or the owner accepts the difference. Exits, the book's stop and "Flatten and stop" act on the sleeves
        at once. The cash baseline is the broker's now only when every share matches (nothing traded since the
        close); else the cash check waits for a new run. Returns False when Supabase has no close of the run."""
        from kaibot.engine import takeover

        q = {"run_id": f"eq.{rid}"}
        imp = takeover.plan(self.run, self.store.select("ledger_day", dict(q)),
                            self.store.select("ledger_position", dict(q)), self.store.select("halt", dict(q)),
                            self._takeover_book_line(), skip=set(self.pos),
                            events=self.store.select("event", {**q, "type": takeover.EVENTS}))
        if imp is None:
            return False
        try:
            bpos, cash = self.broker.positions(), self.broker.account().get("cash")
            intraday: dict[str, float] = {}
            for p in self.pos.values():
                intraday[p.symbol] = intraday.get(p.symbol, 0.0) + p.qty
            diff = takeover.differences(imp, bpos, intraday)
        except Exception as e:  # the start-up reconciliation reads again and blocks buys on a failed read
            cash, diff = None, {"broker": {"error": f"{type(e).__name__}: {e}"[:160]}}
        body = dict(imp.run)
        if not diff and cash is not None:
            body["broker_cash0"] = float(cash) - (body["prior_cash"] - sum(p["qty"] * p["px"] for p in imp.positions)
                                                  - body["amount"])
        self._book("run", body)
        for p in imp.positions:
            self._book("position", p)
        for e in imp.peaks:
            self.journal.append("md_book_peak", e)
        if imp.end is not None:
            self.journal.append("md_book_end", imp.end)
        rec = {**imp.summary(), "matches_broker": not diff, "differences": diff,
               "action": "buys resume once the start-up check finds the book equal to the broker" if not diff else
               "buys stay blocked until the book matches the broker or the owner accepts the difference; exits, "
               "the book's stop and Flatten and stop act on the imported sleeves (docs/ops/ledger.md 'Taking over')"}
        self.journal.append("takeover_import", rec)
        (log.info if not diff else log.error)("takeover: run %s imported as of %s (%d sleeves); broker %s", rid,
                                              imp.session, len(imp.positions), diff or "matches")
        for line in imp.notes():
            log.warning("takeover: %s", line)
        return True

    def _takeover_book_line(self) -> dict | None:
        """The old engine's last `book_line` (its journalled peak): as the bootstrap recorded it, else the heartbeat
        in the store when it is not this journal's own."""
        from kaibot.engine import takeover

        for *_, b in self.journal.entries(kinds=("bootstrap",)):
            if isinstance(b.get("book_line"), dict):
                return dict(b["book_line"])
        try:
            rows = self.store.select("heartbeat", {"process": f"eq.{getattr(self, 'process', 'engine')}"})
        except Exception:
            log.exception("takeover: the last heartbeat could not be read (the peak comes from the closes)")
            return None
        return takeover.book_line_of(rows, getattr(self.journal, "journal_id", None))

    def _order(self, action: str, call, **body):
        """Every order the engine sends, changes or cancels: an `intent` in the journal BEFORE the broker call
        (audit D5), its `ack` after. A crash in between leaves an intent without an answer, which says exactly
        which client order id to look up."""
        seq = self.journal.append("intent", canon({"action": action, "run_id": self._rid(), **body}))
        try:
            out = call()
        except Exception as e:
            self.journal.append("ack", {"intent": seq, "ok": False, "error": f"{type(e).__name__}: {e}"[:200]})
            raise
        self.journal.append("ack", {"intent": seq, "ok": True,
                                    "order_id": out.get("id") if isinstance(out, dict) else None})
        return out

    def _basis(self, p: Pos) -> float:
        """The price today's unrealised P&L counts from: the last close mark for a position held over it (its
        gain up to that close is already in start_equity, audit B1 item 4), else the fill."""
        b = self.ledger.book(self._rid()) if self.run else self.ledger.book(self.day.run_id if self.day else None)
        s = b.sleeves.get(p.key) if b is not None else None
        return s.mark if s is not None and s.mark is not None else p.fill

    def _broker_cash(self) -> float | None:
        try:
            c = self.broker.account().get("cash")
            return float(c) if c is not None else None
        except Exception:
            log.exception("account read failed (cash baseline)")
            return None

    def _venue_fees(self, order_id: str | None, ts, since=None) -> float:
        """#238: the fees the venue charged on this order's fills: the `fees` of its FILL activities from a minute
        before the order was sent (`since`, its `submitted_at`) or else a minute before the fill (`ts`) on, each
        activity once. `SimBroker` reports them there; Alpaca's FILL activities carry none (its regulatory fees are
        separate FEE activities at the end of the day), so nothing is booked on the fill. Never an estimate: an
        estimate the venue does not charge piles up in the ledger's cash with every sale until the reconciliation
        blocks entries. A failed read books 0 and says so (the reconciliation then shows any difference).
        QA-Ops (#241): from the order's sending, not from its last fill, so the parts of a partly filled order that
        traded more than a minute before the last part are counted; and by activity id, so an activity the venue
        reports twice (a repeated page) is counted once."""
        if order_id is None:
            return 0.0
        after = None
        for t in (ts, since):
            if t:
                t = t if isinstance(t, datetime) else datetime.fromisoformat(str(t))
                t = t - timedelta(minutes=1)
                after = t if after is None or t < after else after
        try:
            rows = self.broker.activities(after, types=("FILL",))
        except Exception as e:  # a fee unread must not stop booking the fill
            log.warning("venue fee of order %s unread: %s", order_id, e)
            self.store.event("venue_fee_unread", {"order_id": order_id, "error": f"{type(e).__name__}: {e}"[:160]},
                             (self.run or {}).get("id"))
            return 0.0
        seen: set = set()
        total = 0.0
        for a in rows:
            if str(a.get("order_id")) != str(order_id):
                continue
            try:  # QA-Ops on #545: a refused activity's fee is not one (the order manager keeps the fill out too)
                if a.get(payloads.INVALID):
                    raise PayloadError(str(a[payloads.INVALID]))
                fee = 0.0 if a.get("fees") in (None, "") else payloads.number(a.get("fees"), "fees", nonneg=True)
            except PayloadError as e:
                self._payload_refused(str(a.get("id")), f"fee of order {order_id}: {e}")
                continue
            aid = a.get("id")
            if aid is not None:
                if aid in seen:
                    continue
                seen.add(aid)
            total += fee
        return total

    # ================= bookkeeping =================
    def _ledger(self, eq: float, now: datetime | None = None) -> None:
        d = self.day
        if self.run is None:
            return
        pos: dict = {}
        for s, p in self.pos.items():
            pos[s if s not in pos else f"{s}|{p.strategy}"] = {
                "qty": p.qty,
                "fill": p.fill,
                "stop": round(p.stop, 2),
                "target": round(p.target, 2),
                "status": p.status,
                "last": self.market.last_close(s),
                "trade_id": p.trade_id,
            }
        try:
            md = self._md_minute(now)
        except Exception:  # QA-Ops on #384: the block is a report; it must never fail the minute (and its retry)
            log.exception("minute row: multi_day block unreadable, row written without it")
            md = None
        # #384: `cash` is the row's equity less everything the row lists (day positions at `last`, multi-day sleeves
        # at their marks), in whole cents, so cash + multi_day.invested + sum(qty x last) is the equity exactly
        listed = sum(round(100 * (v["last"] or 0) * v["qty"]) for v in pos.values())
        listed += sum(round(100 * x["value"]) for x in (md or {}).get("positions", ()))
        row = {
            "run_id": d.run_id,
            "ts": self.now().replace(microsecond=0),
            "cash": (round(100 * round(eq, 2)) - listed) / 100,
            "positions": pos,  # day positions only: a multi-day sleeve never goes here (#384 contract)
            "equity_venue": round(eq + (d.realized_venue - d.realized_reported), 2),
            "equity_shadow": round(eq + (d.realized_shadow - d.realized_reported), 2),
        }
        if md is not None:
            row["multi_day"] = md
        self.store.insert("ledger", row, returning=False)
        if self.run and self.peak and self.peak > float(self.run.get("peak_equity") or 0):
            self.store.update("run", {"id": self.run["id"]}, {"peak_equity": round(self.peak, 2)})
            self.run["peak_equity"] = round(self.peak, 2)

    def _md_mark(self, symbol: str, sl, b, now: datetime | None = None) -> tuple[float, str | None, str]:
        """#384: the price a multi-day sleeve is counted at in this minute's equity (`equity_now`: the same order),
        when that price is from, and where it comes from."""
        px, src, t, _ = self._md_live(symbol, self._close_base(sl), now)
        if src != "base":
            return px, _iso(t), src
        if sl.mark is not None:
            last = b.closes[-1].session if b.closes else None
            return px, _close_ts(last), "last_close"
        return px, None, "cost"

    def _md_minute(self, now: datetime | None = None) -> dict | None:
        """#384: the minute row's `multi_day` block: the ledger's cash and every multi-day sleeve with its shares and
        the mark this row's equity counts it at. None (no key in the row) for an engine without the daily path that
        holds no multi-day sleeve: its rows stay exactly what they were. Contract: issue #384, docs/ops/ledger.md."""
        sleeves = self._md_sleeves()
        if self.daily is None and not sleeves:
            return None
        rid = self._rid() or (self.day.run_id if self.day else None)
        b = self.ledger.book(rid) if rid is not None else None
        if b is None:
            return None
        out = []
        for (rule, sym), sl in sorted(sleeves.items()):
            mark, ts, src = self._md_mark(sym, sl, b, now)
            out.append({"rule": rule, "symbol": sym, "qty": sl.qty, "avg_cost": round(sl.avg_cost, 4),
                        "mark": round(mark, 4), "mark_ts": ts, "mark_from": src, "value": round(sl.qty * mark, 2)})
        settling = {k[1] for x in self._md_exits.values() for k, _ in x["keys"]}
        if self.daily is not None:
            try:
                settling |= set(self.daily.working_symbols())
            except Exception:  # the row is a report: an unreadable order book must not stop the minute
                log.exception("multi-day working orders unreadable (minute row)")
        return {"v": 1, "cash_ledger": round(b.cash, 2), "invested": sum(round(100 * x["value"]) for x in out) / 100,
                "settling": sorted(settling), "positions": out}

    def _finalize_day(self) -> None:
        d = self.day
        if self.intraday:  # M10 1.19: the agent room's counterfactuals
            self._day_end_room()
        left = [p for p in self.pos.values() if flatten_at_close(_holding(p.strategy))]
        if left:  # S80: intraday sleeves only; a multi-day sleeve is meant to be held over the close
            log.warning("session ended with open intraday positions %s; they will be closed at the next open",
                        [p.symbol for p in left])
            for p in left:
                p.carried = True
        rid = d.run_id
        md_pnl = self._md_day(self.ledger.book(rid) if rid else None)[1]  # audit 6, E46-1: from the ledger
        if rid:
            self.store.upsert(
                "daily_result",
                {
                    "run_id": rid,
                    "session": str(d.day),
                    "pnl_venue": round(d.realized_venue + md_pnl, 2),
                    "pnl_shadow": round(d.realized_shadow + md_pnl, 2),
                    "spy_ret": self.market.spy_return(),
                    "trades": d.trades_closed,
                    "config_version": d.rules.version if d.rules else 0,
                },
                "run_id,session",
            )
            try:
                self._close_ledger(d)
            except Exception:  # the day's trading result is written; the close is recomputable from the journal
                log.exception("ledger close failed")
            self._book_line_marked()  # Product, 19 Nov 2026: the book line at the close's marks
        multi_day = 0
        if self.daily is not None:  # #1140: the daily path's orders filled this session count as trades too
            try:
                multi_day = self.daily.filled_orders(d.day)
            except Exception:  # the summary is a report: an unreadable order book must not stop the close
                log.exception("multi-day fills of the session unreadable (session_end)")
        self.store.event(
            "session_end",
            {
                "day": str(d.day),
                "pnl_reported": round(d.realized_reported + md_pnl, 2),
                # #1140: intraday round trips closed + multi-day orders filled; `daily_result.trades` (the
                # intraday gate's count) stays the intraday round trips alone
                "trades": d.trades_closed + multi_day,
                "intraday_trades": d.trades_closed,
                "multi_day_filled": multi_day,
                "halted": d.halted,
            },
            rid,
        )
        if self.intraday:  # M10 1.19: the shadow rules' counterfactual P&L
            self._day_end_shadow()
        gate_report.on_day_end(self, ROOT)  # S38: random baseline + append-only gate report (exceptions contained)
        d.finalized = True

    # ================= the official close (third audit, W-1 and W-5) =================
    def _official_all(self, rid) -> list[dict]:
        """The run's `official_close` journal entries, in journal order."""
        return [e for _, _, _, e in self.journal.entries(kinds=("official_close",)) if e.get("run_id") == rid]

    def _official_entries(self, rid) -> dict[str, dict]:
        """The run's `official_close` journal entries by session: the latest of each (a session read a second time
        has two)."""
        return {str(e.get("session")): e for e in self._official_all(rid)}

    def closes_provisional(self, rid=None) -> list[str]:
        """The run's sessions whose booked close is still provisional: a `daily_result` row or a ledger close without
        an `official_close` entry. Their SPY return and marks come from the last minute bar the engine held at the
        close (or the broker's price), not from the session's daily bar. Empty without the official-close source
        (a replay, a test): nothing there is waiting for one."""
        rid = rid if rid is not None else (self._rid() or (self.day.run_id if self.day else None))
        if rid is None or self.official_closes is None:
            return []
        b = self.ledger.book(rid)
        return official_close.provisional(
            (r["session"] for r in self.store.select("daily_result", {"run_id": f"eq.{rid}"})),
            (c.session for c in b.closes) if b is not None else (), self._official_entries(rid))

    def _close_due(self, session: date, now: datetime) -> bool:
        """May `session`'s daily bar be read as final now (official_close.DELAY after its close)? A session of an
        earlier New York day closed long ago; today's close comes from the session the engine ran, else from the
        calendar (the broker's; the local NYSE calendar when that read fails)."""
        if session < now.astimezone(_et()).date():
            return True
        d = self.day
        if d is not None and d.day == session:
            open_utc, n_min = d.open_utc, d.n_min
        else:
            open_utc, n_min = self._session_hours(session, "official_close")
        return official_close.due(open_utc + timedelta(minutes=n_min), now)

    def _official_closes(self, now: datetime, rid=None) -> None:
        """Third audit, W-1 and W-5. Every tick with the market closed: the sessions of the run whose close is still
        provisional and whose daily bars can be read are marked again at their official closes, oldest first, one
        `official_close` journal entry each (`_official_book`); then the rows follow the journal (`_official_rows`).
        A read that fails, or that does not have the bar yet, is tried again after official_close.RETRY; nothing is
        booked from anything but a daily bar. Not while the host's clock and the broker's disagree (M9 1.10: "the
        session closed half an hour ago" is read off that clock). Without the source (None: replays, tests, SimBroker
        research) nothing runs and nothing changes. `rid`: a run that ended (`_official_ended`); None: the run of the
        moment. Never raises: a failure is logged, one `engine_error` event per
        distinct failure (step `official_close`), and the closes stay provisional."""
        if self.official_closes is None:
            return
        rid = rid or self._rid() or (self.day.run_id if self.day else None)
        if rid is None:
            return
        try:
            self._official_step(rid, now)
        except Exception as e:
            self._journal_intact(cause=e)  # #551: a damaged journal stops the tick here, at once
            why = f"{type(e).__name__}: {e}"[:200]
            self._official_next = now + official_close.RETRY
            if getattr(self, "_official_error", None) == why:
                log.warning("official closes: still not booked: %s", why)
                return
            self._official_error = why
            log.exception("official closes: not booked (the closes stay provisional and are asked for again)")
            try:
                self.store.event("engine_error", {"step": "official_close", "error": why}, rid)
            except Exception:  # the event must never be what stops the tick
                log.exception("official closes: the engine_error event was not written")

    def _official_step(self, rid, now: datetime) -> None:
        if getattr(self, "_official_synced", None) != rid:
            # once per process and run: a kill between an entry and its rows or its event left them behind
            self._official_rows(rid, events=True)
            # #879: and the entries measured from a session the run did not book (an engine down all day); they are
            # read once more, from the previous booked close. Only entries booked before this fix can be such.
            self._official_rebase = self._official_off_base(rid)
            self._official_synced = rid
        if self.clock_skew is not None:
            return
        nxt = getattr(self, "_official_next", None)
        if nxt is not None and now < nxt:
            return
        entries = self._official_entries(rid)
        due = []
        for s in self.closes_provisional(rid):  # oldest first: once one is not due, no later one is
            if not self._close_due(date.fromisoformat(s), now):
                break
            due.append(s)
        # booked from a bar read on the session's own evening: read once more when the bar is complete
        again = [s for s, e in sorted(entries.items())
                 if not e.get("final") and official_close.final(date.fromisoformat(s), now)]
        rebase = [s for s in getattr(self, "_official_rebase", None) or () if s in entries]
        asked = sorted({*again, *due, *rebase})
        if not asked:
            return
        self._official_next = now + official_close.RETRY  # whatever happens below: not asked again before then
        b = self.ledger.book(rid)
        spy = self.market.spy
        closes = {c.session: c for c in b.closes} if b is not None else {}
        held = {s: closes[s].positions for s in asked if s in closes}  # the positions at that session's close
        symbols = sorted({spy} | {p["symbol"] for ps in held.values() for p in ps})
        days = {str(r["session"]): r for r in self.store.select("daily_result", {"run_id": f"eq.{rid}"})}
        # #879: each session's SPY return is measured from the run's previous BOOKED close, so a session the run
        # did not book (the engine down all day) is inside the next one's return, as it is inside the pot's
        since = official_close.booked_before({*days, *closes})
        bases = [since[s] for s in asked if since.get(s) is not None]
        first = date.fromisoformat(min([asked[0], *bases]))  # the read reaches back to every base
        last = date.fromisoformat(asked[-1])
        got = self.official_closes(symbols, first, last, now)
        dividends = getattr(self.official_closes, "dividends", None)  # the fund's, by ex-date (none in a simulation)
        paid = dividends(spy, first, last) if dividends is not None else {}
        self._official_error = None  # the read works again: its next failure is an event again
        booked, missed, missed_sessions = [], False, []
        for s in asked:
            day = date.fromisoformat(s)
            base = date.fromisoformat(since[s]) if since.get(s) is not None else None
            fund = got.get(spy) or {}
            at = official_close.base_of(fund, day, base)
            div = official_close.dividends_between(paid, at, day) if at is not None else 0.0
            part = official_close.spy_part(spy, fund, day, div, base)
            if part is None:  # the daily bars of this session are not in: asked again later
                log.info("official closes: no daily bar of %s for %s yet (asked again in %s)", spy, s,
                         official_close.RETRY)
                missed = True
                missed_sessions.append(s)
            elif self._official_book(rid, s, part, held.get(s, []), got, days.get(s), now, entries.get(s)):
                booked.append(s)
        if getattr(self, "_official_rebase", None):
            self._official_rebase = [s for s in self._official_rebase if s not in booked and s in missed_sessions]
        if booked:
            self._official_rows(rid)
            if b is not None and b.closes and b.closes[-1].session in booked:
                self._book_line_marked()  # the book's line (and a higher peak) at the official marks
        if not missed:
            self._official_next = None

    def _official_off_base(self, rid) -> list[str]:
        """#879: the sessions whose latest `official_close` entry measured SPY from a close other than the run's
        previous booked one (entries booked before the fix, across a session the engine was down for), oldest first.
        The run's first session has no booked session before it and is never one."""
        entries = self._official_entries(rid)
        if not entries:
            return []
        b = self.ledger.book(rid)
        sessions = {str(r["session"]) for r in self.store.select("daily_result", {"run_id": f"eq.{rid}"})}
        sessions |= {c.session for c in b.closes} if b is not None else set()
        since = official_close.booked_before(sessions)
        out = []
        for s, e in sorted(entries.items()):
            want, had = since.get(s), (e.get("spy") or {}).get("prev_session")
            if want is not None and had is not None and str(had) != want:
                out.append(s)
        return out

    def _official_book(self, rid, session: str, spy: dict, positions: list, got, row: dict | None,
                       now: datetime, before: dict | None = None) -> bool:
        """One session's official close (official_close.entry): the journal entry (journal first, then the fold),
        then its event. A second read that confirms every figure is journalled and is no event. Returns whether a
        figure changed."""
        body, changed = official_close.entry(rid, session, spy, positions, got,
                                             row.get("spy_ret") if row is not None else None, now, before)
        self._book("official_close", body)
        if changed:
            self._official_event(rid, canon(body))
        return changed

    def _official_event(self, rid, e: dict) -> None:
        """The `official_close` event of a journal entry: the same figures, for the replica's event log."""
        self.store.event("official_close", {
            "session": e.get("session"), "spy": e.get("spy"), "moved": e.get("moved"),
            "marks": {k: {"was": (e.get("was") or {}).get(k), "now": v}  # by "rule|symbol", as the entry names them
                      for k, v in sorted((e.get("prices") or {}).items())},
            **({"unpriced": e["unpriced"]} if e.get("unpriced") else {}),
            "source": e.get("source"), "read_at": _iso(e.get("ts")) if e.get("ts") else None}, rid)

    def _official_rows(self, rid, events: bool = False) -> int:
        """The rows of `daily_result`, `ledger_day` and `ledger_position` follow the `official_close` entries: the
        session's SPY return, the close's marks, its invested value and equity figures, and the start equity of the
        session after it. Idempotent: only a figure that differs is written, as an update of that figure alone
        (shares, stops and every other column of the row stay as they are); so it also repairs what a kill between
        an entry and its rows left behind. `events`: and the `official_close` event of an entry that has none (the
        same kill). Returns the number of updates written."""
        done = self._official_entries(rid)
        if not done:
            return 0
        n = 0
        days = {str(r["session"]): r for r in self.store.select("daily_result", {"run_id": f"eq.{rid}"})}
        for s, e in sorted(done.items()):
            ret, row = (e.get("spy") or {}).get("ret"), days.get(s)
            if row is not None and ret is not None and not _same_number(row.get("spy_ret"), ret, 1e-12):
                self.store.update("daily_result", {"run_id": rid, "session": s}, {"spy_ret": float(ret)})
                n += 1
        b = self.ledger.book(rid)
        ld = {str(r["session"]): r for r in self.store.select("ledger_day", {"run_id": f"eq.{rid}"})} \
            if b is not None else {}
        for i, c in enumerate(b.closes if b is not None else ()):
            row = ld.get(c.session)
            if row is not None and (c.session in done or (i and b.closes[i - 1].session in done)):
                gross = c.invested / c.close_equity_venue if c.close_equity_venue > 0 else 0.0
                want = {"start_equity": round(c.start_equity, 2), "close_equity": round(c.close_equity, 2),
                        "close_equity_venue": round(c.close_equity_venue, 2), "invested": round(c.invested, 2),
                        "gross": round(gross, 6), "overnight": round(gross, 6)}
                diff = {k: v for k, v in want.items() if not _same_number(row.get(k), v, 1e-9)}
                if diff:
                    self.store.update("ledger_day", {"run_id": rid, "session": c.session}, diff)
                    n += 1
            if c.session not in done:
                continue
            rows = {(r["strategy"], r["symbol"]): r for r in self.store.select(
                "ledger_position", {"run_id": f"eq.{rid}", "session": f"eq.{c.session}"})}
            for p in c.positions:
                r = rows.get((p["strategy"], p["symbol"]))
                if r is None:
                    continue
                want = {"mark": round(float(p["mark"]), 4), "priced": bool(p["priced"])}
                diff = {k: v for k, v in want.items()
                        if (bool(r.get(k)) != v if k == "priced" else not _same_number(r.get(k), v, 1e-9))}
                if diff:
                    self.store.update("ledger_position", {"run_id": rid, "session": c.session,
                                                          "strategy": p["strategy"], "symbol": p["symbol"]}, diff)
                    n += 1
        if events:
            have = {(str((r.get("payload") or {}).get("session")), (r.get("payload") or {}).get("read_at"))
                    for r in self.store.select("event", {"type": "eq.official_close", "run_id": f"eq.{rid}"})}
            for e in self._official_all(rid):
                at = _iso(e.get("ts")) if e.get("ts") else None
                if not e.get("confirmed") and (str(e.get("session")), at) not in have:
                    self._official_event(rid, e)
                    n += 1
        return n

    def _close_price(self, p: Pos) -> float:
        px = self.market.last_close(p.symbol)
        if px:
            return float(px)
        try:
            q = self.broker.positions().get(p.symbol) or {}
            if q.get("current_price"):
                return float(q["current_price"])
        except Exception:
            log.exception("positions read failed (close mark)")
        return float(self._basis(p))

    def _close_ledger(self, d: Day) -> None:
        """S77: mark every open position at the close, close the day in the ledger, compare cash and positions
        with the broker, and write the day's mark-to-market rows (ledger_day, ledger_position)."""
        prices = {price_key(p.strategy, p.symbol): self._close_price(p) for p in self.pos.values()
                  if p.status == "open" and p.fill is not None}
        self._md_plan = (None, {})  # QA-Ops on #342: the day's rows below replace the planned buys
        md = self._md_sleeves()
        at = min(self.now(), d.open_utc + timedelta(minutes=d.n_min))  # a bar's age is judged at the close
        for (strategy, sym), sl in md.items():  # S80: multi-day sleeves are marked at the close too (unpriced: last
            # mark), at the price the last minutes counted (R1-ENGINE-3: not a bar that stopped long before the close
            # while the broker's price went on); without a fresh one at the last price known, as before
            live, _, _, fresh = self._md_live(sym, self._close_base(sl), at)
            px = live if fresh else self._md_price(sym)
            if px:
                prices[price_key(strategy, sym)] = px
        b = self.ledger.book(d.run_id)
        if b is None:
            return
        # audit 6, E46-1: `md` names the multi-day rules whose result since the last close the ledger adds itself
        self._book("mark", {"run_id": d.run_id, "session": str(d.day), "prices": prices, "ts": self.now(),
                            "pnl_venue": round(d.realized_venue, 2), "pnl_shadow": round(d.realized_shadow, 2),
                            "md": self._md_day(b)[0]})
        # #1590 E16-5: the open-orders read for the rows' stops comes after the `mark` is journalled (a kill there
        # no longer loses the close); an unreadable answer leaves the rows without their resting stop
        try:
            md_stops = self._md_stops() if md else {}
        except Exception:
            log.exception("open orders unreadable at the ledger close: rows written without their stops")
            md_stops = {}
        self._close_rows(b, b.closes[-1], self._reconcile(b), md_stops)

    def _close_rows(self, b, c, rec: dict, md_stops: Mapping, late: bool = False) -> None:
        """The rows of close `c` of book `b`: the record of what a takeover needs with it, the positions, the day. The
        day's row comes last: with it, all rows are there (R10-ENGINE-2: `_missing_close_rows` writes them `late`
        when it is not)."""
        rid, session = b.run_id, c.session
        gross = c.invested / c.close_equity_venue if c.close_equity_venue > 0 else 0.0
        from kaibot.engine import takeover

        # R2-ENGINE-2: before the day's row, so Supabase never has the close without what a takeover needs with it.
        # A book that never held a multi-day stock has nothing to say
        state = takeover.close_state(b, session)
        said = late and any((e.get("payload") or {}).get("session") == session for e in self.store.select(
            "event", {"run_id": f"eq.{rid}", "type": f"eq.{takeover.STATE_EVENT}"}))
        if (state["holdings"] or state["sales"]) and not said:
            self.store.event("multi_day_close_state", state, rid)
        held = {p.key: p for p in self.pos.values()}
        for r in c.positions:
            p = held.get((r["strategy"], r["symbol"]))
            from kaibot.engine.failsafe import clean

            ms = md_stops.get((clean(r["strategy"]), clean(r["symbol"])))
            self._position_row({
                "run_id": rid, "session": session, "strategy": r["strategy"], "symbol": r["symbol"],
                "qty": r["qty"], "avg_cost": round(r["avg_cost"], 4), "mark": round(r["mark"], 4),
                "priced": r["priced"], "opened_session": r["opened"], "dividends": round(r["dividends"], 2),
                "stop_px": round(p.stop, 2) if p is not None else (round(ms, 2) if ms is not None else None),
                "stop_state": self._stop_state(r["strategy"], (p is not None and bool(p.stop_order_id))
                                               or ms is not None)})
        # #266: a row written at this session's open (`_write_positions`) for a sleeve sold since is zeroed
        held_now = {(r["strategy"], r["symbol"]) for r in c.positions}
        if self.daily is not None:
            for r in self.store.select("ledger_position", {"run_id": f"eq.{rid}", "session": f"eq.{session}"}):
                if (r["strategy"], r["symbol"]) not in held_now and float(r.get("qty") or 0) != 0:
                    self._position_row({**r, "qty": 0.0, "priced": False})
        self.store.upsert("ledger_day", {
            "run_id": rid, "session": session, "start_equity": round(c.start_equity, 2),
            "close_equity": round(c.close_equity, 2), "close_equity_venue": round(c.close_equity_venue, 2),
            "cash": round(c.cash, 2), "invested": round(c.invested, 2), "realized_venue": round(c.realized_venue, 2),
            "pnl_venue": c.pnl_venue, "pnl_shadow": c.pnl_shadow, "dividends": round(c.dividends, 2),
            "gross": round(gross, 6), "overnight": round(gross, 6), "positions": len(c.positions),
            "reconciled": rec, "ts": self.now()}, "run_id,session")

    def _missing_close_rows(self) -> None:
        """R10-ENGINE-2: a close is journalled first and its rows are written after three reads of the broker. An
        engine that was gone in between, or a write that failed once, left that session out of the results for good.
        Its rows are written here, at the next session start or closed tick, from the journal as it stood at that
        close (so sales, dividends and splits booked since change nothing in them). A session that has its row is not
        touched. A run that ended: `_close_ended_run`. Never raises: said once per failure, tried again."""
        try:
            rid = self._rid() or (self.day.run_id if self.day else None)
            b = self.ledger.book(rid)
            done = self.__dict__.setdefault("_rows_seen", {})  # run -> its last close whose rows are all there
            if b is None or not b.closes or done.get(rid) == b.closes[-1].session:
                return
            for c in self._closes_without_rows(rid, b):
                then = self._book_at_close(rid, c.session)
                same = then.cash == b.cash and then.qty_by_symbol() == b.qty_by_symbol()  # nothing booked since
                rec = self._reconcile(b) if same else {
                    "ok": None, "note": "not compared: the day's rows were written later", "ts": self.now().isoformat()}
                try:
                    stops = self._md_stops() if self._md_sleeves(rid) else {}
                except Exception:
                    log.exception("open orders unreadable: the late rows of %s say no stop", c.session)
                    stops = {}
                self._close_rows(then, c, rec, stops, late=True)
                self.store.event("session_finalized_late", {
                    "day": c.session, "positions": sorted({p["symbol"] for p in c.positions}), "only": "rows"}, rid)
                log.warning("the close of %s had no rows (the engine stopped, or the write failed): written now",
                            c.session)
            done[rid] = b.closes[-1].session
        except Exception as e:
            self._journal_intact(cause=e)
            why = f"{type(e).__name__}: {e}"[:200]
            if getattr(self, "_rows_error", None) == why:
                log.warning("a close's rows are still not written: %s", why)
                return
            self._rows_error = why
            log.exception("a close's rows are not written (tried again)")
            with contextlib.suppress(Exception):
                self.store.event("engine_error", {"step": "close_rows", "error": why}, self._rid())

    def _closes_without_rows(self, rid: int, b) -> list:
        have = {str(r["session"])[:10] for r in self.store.select("ledger_day", {"run_id": f"eq.{rid}"})}
        missing = [c for c in b.closes if c.session not in have]
        if not missing:
            return []
        mine = {str(e["session"]) for *_, e in self.journal.entries(kinds=("mark",)) if e.get("run_id") == rid}
        return [c for c in missing if c.session in mine]  # not a takeover's: its closes came from their rows

    def _book_at_close(self, rid: int, session: str):
        """Run `rid`'s book as it stood when `session` was closed: the journal's entries up to that `mark`."""
        lg = Ledger()  # one that is asked for has it (`_closes_without_rows`)
        for _, _, kind, e in self.journal.entries(kinds=LEDGER_KINDS):
            if int(e["run_id"]) == rid:
                lg.apply(kind, e)
                if kind == "mark" and str(e["session"]) == session:
                    return lg.book(rid)
        return None

    def _stop_state(self, strategy: str, resting: bool) -> str:
        """`ledger_position.stop_state` (Product, 19 Nov 2026): "resting" with a stop at the broker; without one,
        "none_by_design" for a sleeve of a rule that exits by its target list (live_daily.exit_kind: no stop in its
        pre-registration), else "missing" (a stop that should be there: the dashboard's alarm)."""
        if resting:
            return "resting"
        if self.daily is not None:
            from kaibot.engine.live_daily import exit_kind

            if exit_kind(strategy) == "target_list":
                return "none_by_design"
        return "missing"

    def _position_row(self, row: dict) -> None:
        """Upsert one `ledger_position` row. Until migration 0028 is applied the database refuses "none_by_design"
        (its check constraint): the row is then written as "missing", as before, and never lost (the fail-safes read
        these rows); one `stop_state_fallback` event says so, and this process keeps writing "missing". In production
        `ledger_position` is a local table of the JournalStore: the refusal reaches the replicator, which sends the
        row as "missing" and reports it the same way (QA-Ops on #339, `journal.Replicator`)."""
        key = "run_id,session,strategy,symbol"
        if abs(float(row.get("qty") or 0)) <= 1e-9:
            # #1117: a sleeve with no shares has no stop (its fail-safe stop filled, or it was sold); a zeroed row
            # copied from the open's row kept stop_state "resting" and its stop_px (TSLA, 7 Dec 2026)
            row = {**row, "stop_px": None, "stop_state": self._stop_state(row["strategy"], False)}
        if row.get("stop_state") == "none_by_design":
            if not getattr(self, "_nbd_refused", False):
                try:
                    self.store.upsert("ledger_position", row, key)
                    return
                except Exception as e:
                    if "stop_state_check" not in str(e) and "23514" not in str(e):
                        raise
                    self._nbd_refused = True
                    self.store.event("stop_state_fallback", {
                        "error": str(e)[:200], "action": "apply migrations/0028_stop_none_by_design.sql, then restart "
                                                         "the engine; until then rows say 'missing'"}, self._rid())
            row = {**row, "stop_state": "missing"}
        self.store.upsert("ledger_position", row, key)

    def _reconcile(self, b) -> dict:
        """Cash and positions against the broker. Positions: the ledger's shares per symbol (all rules) against
        the broker's. Cash: the change since the run began (the paper account holds more than the run's pot)."""
        try:
            bpos, acct = self.broker.positions(), self.broker.account()
        except Exception as e:
            return {"ok": None, "error": f"{type(e).__name__}: {e}"[:160], "ts": self.now().isoformat()}
        mine = {s: q for s, q in b.qty_by_symbol().items() if q}
        theirs = {s: float(p["qty"]) for s, p in bpos.items()}
        pos = {s: {"ledger": mine.get(s, 0), "broker": theirs.get(s, 0)} for s in sorted(set(mine) | set(theirs))
               if abs(mine.get(s, 0) - theirs.get(s, 0)) > 1e-9}
        cash_diff = None
        # S78: accrued, not yet paid; #1593 (E46-7): an overdue one is not, but at a venue that never pays
        # (R8-ENGINE-1); E46-2 (#1546): this run's, less other
        # runs' paid since this run began
        due = receivable(self.journal.entries(kinds=("run", "div_accrual", "div_paid")),
                         as_of=receivable_date(self.broker, self.now().astimezone(_et()).date()), run_id=b.run_id)
        if b.broker_cash0 is not None and acct.get("cash") is not None:
            cash_diff = round((float(acct["cash"]) - float(b.broker_cash0)) - (b.cash - due - b.amount), 2)
        tol = max(CASH_TOLERANCE_USD, CASH_TOLERANCE_PCT / 100 * b.amount)
        ok = not pos and (cash_diff is None or abs(cash_diff) <= tol)
        out = {"ok": ok, "positions": pos, "cash_diff": cash_diff, "tolerance": tol, "ts": self.now().isoformat()}
        if not ok:
            log.warning("ledger and broker differ: %s", out)
            self.store.event("ledger_mismatch", out, b.run_id)
        return out

    def _finalize_missed(self, now: datetime) -> None:
        """S77 (audit D8): after a restart with the market closed, the last session this run traded is finalised
        if nobody did: today's result, the ledger's close and the day-end jobs, as if the engine had been up."""
        run = self.run
        if run is None or run.get("status") not in ("running", "paused") or not run.get("started_on"):
            return
        day = self._last_closed_session(now)
        if day is None or day == self._finalize_checked or str(day) < str(run["started_on"]):
            return
        results = self.store.select("daily_result", {"run_id": f"eq.{run['id']}"})
        result = any(str(r.get("session")) == str(day) for r in results)
        b = self.ledger.book(run["id"])
        if b is not None and b.closes and b.closes[-1].session >= str(day):
            self._finalize_checked = day
            return
        if result:
            # #1590 E16-5: the day's result is written but the ledger has no close for it (a kill or an exception
            # between the two, in the close's broker reads): the close alone is written now, else the hole stayed
            # for good. Not for a run whose earlier sessions have results and the ledger no close at all (rows from
            # before the ledger: nothing to repair there)
            if b is None or (not b.closes and any(str(r.get("session")) < str(day) for r in results)):
                self._finalize_checked = day
                return
            self._late_ledger_close(run, day)
            return
        open_utc, n_min = self._session_hours(day, "finalize")
        d = Day(run["id"], day, open_utc, n_min, self._start_equity())
        self._finalize_checked = day  # R6-ENGINE-1: not before the reads above: a failed one is tried again
        d.last_m = d.done_m = n_min - 1
        d.flattened = True
        self.day = d
        self._restore_session(d)
        self.store.event("session_finalized_late", {"day": str(day), "positions": list(self.pos)}, self._rid())
        self._sync_orders()
        self._finalize_day()

    def _late_ledger_close(self, run: dict, day: date) -> None:
        """#1590 E16-5: the ledger's close of a finalised session whose close was lost (`_finalize_missed`)."""
        open_utc, n_min = self._session_hours(day, "finalize")
        d = Day(run["id"], day, open_utc, n_min, self._start_equity())
        self._finalize_checked = day  # R6-ENGINE-1: not before the reads above: a failed one is tried again
        d.last_m = d.done_m = n_min - 1
        d.flattened = True
        self.day = d
        self._restore_session(d)
        self.store.event("session_finalized_late", {"day": str(day), "positions": list(self.pos),
                                                    "only": "ledger_close"}, self._rid())
        self._sync_orders()
        self._close_ledger(d)
        self._book_line_marked()
        d.finalized = True

    # ================= an ended run's last session (R3-ENGINE-1) =================
    def _close_ended_runs(self, now: datetime) -> None:
        """R3-ENGINE-1: a run that was replaced during a session, or stopped with a restart or a new run before that
        day's close, has no Day any more, so nobody closed its last session. Its close is written here, after the
        bell, from its own book. Which run and which session comes from the journal (`_unclosed_session`), so a
        restart loses nothing and runs that ended this way before the fix are closed too. The running run, its Day and
        its book are not touched. Then the official close of the runs that ended (`_official_ended`). Never raises:
        said once per failure, tried again at the next closed tick."""
        try:
            current = self._rid() or (self.day.run_id if self.day else None)
            for rid, b in sorted(self.ledger.books.items()):
                if rid != current:
                    self._close_ended_run(rid, b, now)
            self._official_ended(current, now)
        except Exception as e:
            self._journal_intact(cause=e)
            why = f"{type(e).__name__}: {e}"[:200]
            if getattr(self, "_ended_error", None) == why:
                log.warning("the last session of an ended run is still not closed: %s", why)
                return
            self._ended_error = why
            log.exception("the last session of an ended run is not closed (tried again)")
            try:
                self.store.event("engine_error", {"step": "ended_run_close", "error": why}, self._rid())
            except Exception:  # the event must never be what stops the tick
                log.exception("ended run's close: the engine_error event was not written")

    def _unclosed_session(self, rid: int, b) -> str | None:
        """The last session run `rid` traded in after its last ledger close (its fills' trade day), or None. A late
        fill of a session that is already closed opens none."""
        last = ""
        for _, _, kind, e in self.journal.entries(kinds=("fill", "mark")):
            if e.get("run_id") == rid:
                last = "" if kind == "mark" else max(last, fill_trade_day(e))
        return last if last and (not b.closes or last > b.closes[-1].session) else None

    def _close_ended_run(self, rid: int, b, now: datetime) -> None:
        seen = self.__dict__.setdefault("_ended_seen", {})  # run -> its cash when nothing was left to close
        if seen.get(rid) == b.cash or self._run_over(rid) is not True:
            return
        session = self._unclosed_session(rid, b)
        if session is None:
            for c in self._closes_without_rows(rid, b):
                self._ended_rows(rid, c)  # a kill between the close's journal entry and its rows
            seen[rid] = b.cash
            return
        day, closed = date.fromisoformat(session), self._last_closed_session(now)
        if closed is None or day > closed:
            return  # before the bell
        results = [str(r.get("session")) for r in self.store.select("daily_result", {"run_id": f"eq.{rid}"})]
        if not b.closes and any(s < session for s in results):
            seen[rid] = b.cash  # a run from before the ledger, as `_finalize_missed`
            return
        open_utc, n_min = self._session_hours(day, "ended_run_close")
        d = Day(rid, day, open_utc, n_min, float(self.ledger.start_equity(rid)))
        self._restore_session(d)
        rules, md_pnl, _ = self._md_day(b)
        if session not in results:
            self.store.upsert("daily_result", {
                "run_id": rid, "session": session, "pnl_venue": round(d.realized_venue + md_pnl, 2),
                "pnl_shadow": round(d.realized_shadow + md_pnl, 2),
                "spy_ret": self.market.spy_return() if self.market.day == day else None,
                "trades": d.trades_closed, "config_version": 0}, "run_id,session")
        # what the run still holds (it ended on an alarm: `run_ended_unchecked`): at today's price for today's close
        prices = {price_key(*k): px for k in b.sleeves if day == closed and (px := self._md_price(k[1]))}
        self._book("mark", {"run_id": rid, "session": session, "prices": prices, "ts": now,
                            "pnl_venue": round(d.realized_venue, 2), "pnl_shadow": round(d.realized_shadow, 2),
                            "md": rules})
        self._ended_rows(rid, b.closes[-1])
        self.store.event("session_finalized_late", {"day": session, "positions": sorted({k[1] for k in b.sleeves}),
                                                    "only": "ended_run"}, rid)
        seen[rid] = b.cash
        log.warning("run %s ended before the close of %s: that session is closed now", rid, session)

    def _ended_rows(self, rid: int, c) -> None:
        """The rows of an ended run's last close `c`. Its shares and cash are not compared with the broker: the
        account may hold another run's stocks by now. The day's row comes last: with it, all rows are there."""
        held = {(p["strategy"], p["symbol"]): p for p in c.positions}
        for r in self.store.select("ledger_position", {"run_id": f"eq.{rid}", "session": f"eq.{c.session}"}):
            if (r["strategy"], r["symbol"]) not in held and float(r.get("qty") or 0) != 0:
                self._position_row({**r, "qty": 0.0, "priced": False})  # written at the open, sold since
        for (strategy, sym), p in held.items():
            self._position_row({
                "run_id": rid, "session": c.session, "strategy": strategy, "symbol": sym, "qty": p["qty"],
                "avg_cost": round(p["avg_cost"], 4), "mark": round(p["mark"], 4), "priced": p["priced"],
                "opened_session": p["opened"], "dividends": round(p["dividends"], 2), "stop_px": None,
                "stop_state": self._stop_state(strategy, False)})
        gross = c.invested / c.close_equity_venue if c.close_equity_venue > 0 else 0.0
        self.store.upsert("ledger_day", {
            "run_id": rid, "session": c.session, "start_equity": round(c.start_equity, 2),
            "close_equity": round(c.close_equity, 2), "close_equity_venue": round(c.close_equity_venue, 2),
            "cash": round(c.cash, 2), "invested": round(c.invested, 2), "realized_venue": round(c.realized_venue, 2),
            "pnl_venue": c.pnl_venue, "pnl_shadow": c.pnl_shadow, "dividends": round(c.dividends, 2),
            "gross": round(gross, 6), "overnight": round(gross, 6), "positions": len(c.positions),
            "reconciled": {"ok": None, "note": "not compared: the run had ended", "ts": self.now().isoformat()},
            "ts": self.now()}, "run_id,session")

    def _official_ended(self, current, now: datetime) -> None:
        """The official close of a run that ended within the last ENDED_OFFICIAL_DAYS days and whose last close is
        still provisional: `_official_closes` follows only the run of the moment. Each run has its own state."""
        if self.official_closes is None:
            return
        first = str((now - timedelta(days=ENDED_OFFICIAL_DAYS)).astimezone(_et()).date())
        states = self.__dict__.setdefault("_official_of", {})
        for rid, b in sorted(self.ledger.books.items()):
            if rid == current or not b.closes or b.closes[-1].official or b.closes[-1].session < first \
                    or self._run_over(rid) is not True:
                continue
            mine = {k: self.__dict__.pop(k, None) for k in OFFICIAL_STATE}
            self.__dict__.update(states.get(rid, {}))
            try:
                self._official_closes(now, rid)
            finally:
                states[rid] = {k: self.__dict__.get(k) for k in OFFICIAL_STATE}
                self.__dict__.update(mine)

    def _last_closed_session(self, now: datetime) -> date | None:
        today = now.astimezone(_et()).date()
        for k in range(8):
            day = today - timedelta(days=k)
            cal = self.broker.calendar(str(day))
            if not cal:
                continue
            open_utc, n_min = session_minutes(cal, day)
            if now >= open_utc + timedelta(minutes=n_min):
                return day
        return None


def _same_number(a, b, tol: float) -> bool:
    """Two stored figures that are the same number (None is no number, and equal only to None)."""
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol
