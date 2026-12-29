"""The live engine's side of the daily path: the rules at the run's level with their live book's limits (`Rule`,
`rules_for`), the account the path reads (`EngineAccount`: the run, its ledger, its reconciliation), the pre-send gate's
quote read (`presend_quotes`, `read_quotes`) and the store's corporate actions (`StoreActions`). `for_engine`, which
puts them together into a `LiveDaily`, stays in engine/live_daily.py: this module never imports it. Moved out of that
file unchanged, which imports and re-exports the names."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from kaibot.broker.protocol import BrokerError, is_ticker
from kaibot.engine.corp_guard import Link
from kaibot.engine.daily import CASH_RESERVE, momentum_limits, sized
from kaibot.engine.ledger import split_ex_date
from kaibot.engine.owner_limits import Past, past_of
from kaibot.engine.reconcile import NEVER_BLOCKED
from kaibot.risk.gate import BOOK_FLOORS, BOOK_HARD_CEILINGS, BookLimits, RiskPolicy, validate_book
from kaibot.risk.portfolio import PortfolioBuilder
from kaibot.strategies.momentum import RESIZE_BUFFER


def live_limits(strategy, pol: RiskPolicy, book: BookLimits) -> BookLimits:
    """The pre-registered limits of the rule (engine/daily.momentum_limits: k, per-name cap, max names, 40% sector)
    tightened field by field by the live book of #205 (`risk/profiles.rule_book_limits`: the level's multi-day book,
    the rule's exposure cap per level, and overnight 0 while allow_overnight is false). Never looser than either,
    never looser than BOOK_HARD_CEILINGS (the cash floor: the larger floor)."""
    pre = momentum_limits(strategy, pol, book.max_gross_pct)
    vals = {}
    for f in BookLimits.__dataclass_fields__:
        a, b = getattr(pre, f), getattr(book, f)
        vals[f] = max(a, b) if f in BOOK_FLOORS else min(a, b)
    out = BookLimits(**{**vals, "max_names": int(vals["max_names"])})
    validate_book(out)
    validate_book(out, BOOK_HARD_CEILINGS)
    return out


def live_builder(strategy, limits: BookLimits, ceilings: BookLimits | None = None) -> PortfolioBuilder:
    """`engine/daily.momentum_builder`'s construction (ranked fill, the rule's k, the 10% resize buffer, the 3% cash
    reserve) at `limits`. The rule's k is never clamped: a book whose k is below the rule's refuses to build."""
    b = PortfolioBuilder(limits, k=float(strategy.atr_risk), band=RESIZE_BUFFER, fill="ranked",
                         cash_reserve=CASH_RESERVE, ceilings=ceilings)
    if b.k > b.limits.atr_risk_pct / 100 + 1e-12:
        raise ValueError(f"{strategy.name}: the book's atr_risk_pct {limits.atr_risk_pct} is below the rule's k")
    return sized(b, strategy)


@dataclass
class Rule:
    strategy: object
    builder: PortfolioBuilder
    nets_off: frozenset = frozenset()  # M38 B4 (#1908): the run's net switches off (a Custom profile; paper only)

    @property
    def name(self) -> str:
        return self.strategy.name


class EngineAccount:
    """`Account` over the live engine (engine/core.Engine): its run, its ledger (folded from the same journal the
    order manager writes), its reconciliation and its entry block. Duck-typed: this module never imports core."""

    def __init__(self, engine) -> None:
        self.e = engine

    def _book(self):
        rid = self.run_id()
        return self.e.ledger.book(rid) if rid is not None else None

    def run_id(self) -> int | None:
        return self.e._rid()

    def trading_state(self):
        """#446 step 3: the engine's one trading state, for the order manager's gate at the order seam."""
        return self.e.trading_state()

    def equity(self) -> float:
        b = self._book()
        if b is None:
            return 0.0
        return float(b.closes[-1].close_equity_venue) if b.closes else float(b.amount)

    def cash(self) -> float:
        b = self._book()
        return float(b.cash) if b is not None else 0.0

    def close_figures(self, session: str) -> tuple[float, float] | None:
        """The venue equity and cash of `session`'s ledger close (what `ledger_day` holds for it), or None when the
        run has no close for it or that close still waits for its official closes."""
        b = self._book()
        c = next((x for x in (b.closes if b is not None else ()) if x.session == session), None)
        if c is None or session in self.e.closes_provisional(b.run_id):
            return None
        return float(c.close_equity_venue), float(c.cash)

    def close_provisional(self) -> bool:
        """Third audit, W-5: does the last close (what `equity` and the sleeves' marks stand on) still wait for its
        official closes? Never on an engine without the official-close source."""
        b = self._book()
        return bool(b is not None and b.closes and b.closes[-1].session in self.e.closes_provisional(b.run_id))

    def held(self, strategy: str) -> dict[str, tuple[float, float | None]]:
        b = self._book()
        if b is None:
            return {}
        return {sym: (float(s.qty), s.mark) for (st, sym), s in b.sleeves.items() if st == strategy and s.qty > 1e-9}

    def lots(self, strategy: str) -> dict[str, tuple[float, object]]:
        """symbol -> (the average cost of the rule's open sleeve, the session of its first buy, the parts sold): the
        owner's own exits and shortest holding time (`daily.price_exits`)."""
        b = self._book()
        return {} if b is None else b.lots(strategy)

    def past(self, strategy: str) -> Past:
        """The run so far for the owner's own limits: its closes and the rule's finished sales."""
        b = self._book()
        return past_of(b, strategy) if b is not None else Past(0.0)

    def costs(self, strategy: str) -> dict[str, float]:
        """#1782: symbol -> the average cost of the rule's open sleeve (the send-time book check's bound for a
        holding without a price; optional on `Account`)."""
        b = self._book()
        if b is None:
            return {}
        return {sym: float(s.avg_cost) for (st, sym), s in b.sleeves.items() if st == strategy and s.qty > 1e-9}

    def ledger_qty(self, symbol: str) -> float | None:
        """M9 1.11 (#436): the ledger's shares in the symbol, all sleeves together, for the order manager's check
        before an order is called lost. None (no check on the position) without a run, and while an intraday entry
        or exit in the symbol is under way (the ledger books it when it settles, as `_recon_inputs` leaves it out)."""
        b = self._book()
        if b is None or any(p.symbol == symbol and (p.status != "open" or p.exit_order_id)
                            for p in self.e.pos.values()):
            return None
        return float(b.qty_by_symbol().get(symbol, 0.0))

    def holders(self, symbol: str) -> list[tuple[str, float]]:
        """Audit 2, 5.13 (#693): the run's sleeves in the stock, [(strategy, shares)], for a watchdog sale's booking."""
        b = self._book()
        if b is None:
            return []
        return [(st, float(s.qty)) for (st, sym), s in b.sleeves.items() if sym == symbol and s.qty > 1e-9]

    def adopt_sold_spin_off(self, symbol: str, qty: float, px: float | None, session: str) -> bool:
        """Soak of 5 Dec 2026 (seed 797469145): see `CorporateActions._adopt_sold_spin_off`."""
        f = getattr(self.e, "_adopt_sold_spin_off", None)
        return bool(f(symbol, qty, px, session)) if f is not None else False

    def book_fill(self, body: dict) -> None:
        self.e.ledger.apply("fill", body)
        self.e._md_filled = True  # #333 (QA-Ops): today's ledger_position rows are written for the fail-safes

    def before_send(self, strategy: str, session: date, planned: Mapping[str, int]) -> None:
        self.e._md_positions_planned(session, strategy, planned)  # follow-up of #333: rows before the venue call

    def entry_block(self) -> str | None:
        return self.e.entry_block()

    def allows(self, symbol: str, side: str, purpose: str = "target", qty: float | None = None) -> str | None:
        if side == "buy" and purpose not in NEVER_BLOCKED:
            # M12 3.11 (#473): a buy of a stock whose minute bars fail a blocking data check (a bad print, a move the
            # index does not share, no or stale bars) waits; None unless KAIBOT_DATA_CHECKS_BLOCK is on. Only the
            # stock's own findings: the index feed's health is the intraday path's business (sales never ask)
            why = self.e.data_block(symbol, index=False)
            if why:
                return f"entries blocked: {why}"
            # seeds 2797239635 / 2797244405: an add to a held stock waits while the session's corporate actions are
            # unread (the paper venue keeps the pre-split count, so the share check cannot see a missed split)
            block = getattr(self.e, "ca_buy_block", None)
            if block is not None and self.ledger_qty(symbol):
                why = block(symbol)
                if why:
                    return why
        return self.e.recon.allows(symbol, side, purpose, qty)

    def accepted_shares(self) -> dict[str, tuple[float, float]]:
        """E9-1: the stocks whose share difference to the venue stands as accepted by the owner now, each with the
        ledger's and the venue's shares the check compared (E10-1)."""
        return {str(d.symbol): (float(d.detail["ledger"]), float(d.detail["broker"]))
                for d in self.e.recon.last.accepted if d.symbol and d.kind == "quantity"}

    def accepted_symbols(self) -> set[str]:
        """E10-1: the stocks of which the owner's acceptance of a share difference stands, by the journal: unlike
        `accepted_shares` it needs no check that worked."""
        return {str(s) for kind, s in self.e.recon.accepted if s and kind == "quantity"}

    def fresh_reconcile(self, symbols: Sequence[str]) -> dict[str, str]:
        """Audit 8, T8-2: the ledger against the venue now; symbol -> why its buy waits (empty: none does)."""
        return self.e.fresh_reconcile(symbols)

    def book_ended(self) -> bool:
        rid = self.run_id()
        return rid is not None and any(b.get("run_id") == rid for _, _, _, b in
                                       self.e.journal.entries(kinds=("md_book_end",)))

    def adopted(self, strategy: str) -> dict[str, str]:
        b = self._book()
        if b is None:
            return {}
        out = {sym: "spin_off_adopted" for (st, sym), s in b.sleeves.items()
               if st == strategy and s.qty > 1e-9 and str(s.origin or "").startswith("spin_off:")}
        # #1181: the new shares support's split correction credited after the stock was sold
        out.update({sym: "split_credit_adopted" for (st, sym), s in b.sleeves.items()
                    if st == strategy and s.qty > 1e-9 and str(s.origin or "").startswith("split_credit:")})
        return out

    def ca_unapplied(self) -> dict[str, str]:
        """#1204: the held stocks whose corporate action the venue has not applied (`CorporateActions`)."""
        return dict(getattr(self.e, "_ca_unapplied", None) or {})

    def splits(self, day: date) -> dict[str, float]:
        out: dict[str, float] = {}
        for _, _, _, b in self.e.journal.entries(kinds=("split",)):
            if split_ex_date(b) == str(day) and b.get("run_id") == self.run_id() and b.get("ratio"):
                out[str(b["symbol"])] = float(b["ratio"])
        return out


PRESEND_QUOTE_DEADLINE_S = 8.0  # the gate's one quote read per tick ends by then (the send window is seven ticks)
# Audit 3, E-1: when the venue refuses the one request, the stocks are read one by one for at most this long in all
# (a single read still ends by its own deadline); a stock not reached by then has no quote (its buy is held)
PRESEND_QUOTES_EACH_S = 15.0
# the answers that mean "this request is wrong" (Alpaca: 400 "invalid symbol" for the whole request when it does not
# know one name; 404, 422 likewise). Not 401/403 (the keys), 429 (the budget) or no answer: reading again one by one
# would fail the same way and only cost time
REQUEST_REFUSED = (400, 404, 422)


def read_quotes(read: Callable[[Sequence[str]], Mapping[str, dict]], symbols: Sequence[str], *,
                each_s: float = PRESEND_QUOTES_EACH_S,
                clock: Callable[[], float] | None = None) -> tuple[dict[str, dict], dict[str, str], str | None]:
    """Audit 3, E-1: the pre-send gate's quote read. Returns (quotes by symbol, {symbol: why it could not be
    read}, the first error or None). One bad or unknown name must not switch the live-quote check off for the
    other names:

    - a name that is not a ticker (`protocol.is_ticker`: a daily-store key) is never asked for;
    - the tickers are asked for in one request, as before. When it fails without an answer (time-out, network, a
      5xx, the budget), none of them has a quote, as before;
    - when the venue REFUSES the request (`REQUEST_REFUSED`), each ticker is asked for on its own, for at most
      `each_s` seconds in all: the ones the venue answers for keep their check, the others are named.

    A stock the venue simply has no quote for (a good answer without a row) is not an error and is not named."""
    import time as _time

    clock = clock or _time.monotonic
    unread = {x: "not a ticker: not asked for" for x in symbols if not is_ticker(x)}
    names = [x for x in symbols if is_ticker(x)]
    if not names:
        return {}, unread, ("no ticker among the plan's symbols" if unread else None)
    try:
        return dict(read(names) or {}), unread, ("not a ticker: " + ", ".join(sorted(unread))[:160] if unread
                                                 else None)
    except Exception as e:
        first = f"{type(e).__name__}: {e}"[:200]
        if not (isinstance(e, BrokerError) and e.status in REQUEST_REFUSED) or len(names) == 1:
            return {}, {**unread, **dict.fromkeys(names, first)}, first
    out: dict[str, dict] = {}
    stop = clock() + each_s
    for x in names:
        if clock() > stop:
            unread[x] = f"not read: the one-by-one read took longer than {each_s:g} s"
            continue
        try:
            out.update({k: v for k, v in dict(read([x]) or {}).items() if k == x})
        except Exception as e:
            unread[x] = f"{type(e).__name__}: {e}"[:200]
    return out, unread, first


def presend_quotes(engine) -> Callable[[Sequence[str]], Mapping[str, dict]] | None:
    """M9 1.16 (#441): the pre-send gate's quote source for the live engine: the market-data client's latest IEX
    quotes with a deadline (`AlpacaData.quotes_within`). None for any other data client (a replay's stored bars, a
    test fake): no gate there, so research and replay results cannot change."""
    fn = getattr(getattr(getattr(engine, "market", None), "data", None), "quotes_within", None)
    return (lambda symbols: fn(list(symbols), PRESEND_QUOTE_DEADLINE_S)) if callable(fn) else None


def rules_for(names: Sequence[str], pol: RiskPolicy, level: str, *, custom: Mapping | None = None,
              paper: bool = False, market_filter: bool | None = None,
              nets_off: frozenset = frozenset()) -> list[Rule]:
    """The enabled multi-day rules at the run's level, each with its live builder (#205's book: risk/profiles).
    M38 B3 (#1907): `custom` (a Custom profile's settings, migration 0103's keys) sets the book's numbers on top of
    the level's live book, checked against `gate.book_ceilings("custom", paper)`: relaxed values only when `paper`
    is True, refused (ValueError) otherwise. Without `custom` the book is exactly today's.
    M38 B2 (#1906): `market_filter=False` (a Flexible or Custom profile with the filter off) runs each rule that has
    the SPY 200-day filter without it: its pre-registered `nofilter` neighbour (docs/prereg/addenda/
    trend_momentum_nofilter_profile.md), under the rule's own name, so the run's sleeves and orders stay the rule's.
    None (the default) keeps each rule exactly as registered.
    M38 B4 (#1908): `nets_off` (a Custom run's net switches off) is carried on each Rule (the send pass reads
    `pass_cap`); empty (the default) is today's."""
    from kaibot.risk.gate import CUSTOM_BOOK_KEYS, book_ceilings, custom_book_limits
    from kaibot.risk.profiles import rule_book_limits
    from kaibot.strategies import registry

    out = []
    for n in registry.multi_day_names(names):
        s = registry.get(n)
        if market_filter is False and getattr(s, "market_filter", False) is True \
                and "market_filter" in {f.name for f in dataclasses.fields(s)}:
            s = replace(s, market_filter=False)
        lim, ceil = live_limits(s, pol, rule_book_limits(n, level)), None
        if custom is not None:
            ceil = book_ceilings("custom", paper)
            lim = custom_book_limits(lim, {k: v for k, v in custom.items() if k in CUSTOM_BOOK_KEYS}, ceil)
        out.append(Rule(s, live_builder(s, lim, ceil), frozenset(nets_off)))
    return out


# #1204 (audit 4, E-12): the daily store's action types -> the kinds of corp_guard.Link
STORE_KINDS = {"name_change": "symbol_change", "spin_off": "spin_off", "cash_merger": "cash_merger",
               "redemption": "cash_merger", "stock_merger": "stock_merger",
               "stock_and_cash_merger": "stock_and_cash_merger", "worthless_removal": "worthless_removal"}


class StoreActions:
    """#1204 (audit 4, E-12), here and not in corp_guard.py because only this module may read the daily store (#124,
    test_the_live_engine_never_imports_the_daily_store): the second source of the corporate actions of held stocks:
    the daily store's action table (`<store>/corporate_actions.parquet`, written by scripts/fetch_daily.py from the
    same Alpaca endpoint, with the merger and removal types of #1240 and the verified fixes). `(today, symbols) ->
    [Link]` of symbol changes, spin-offs, mergers, redemptions and worthless removals of these symbols that went ex
    (or, R18-ENGINE-1, whose shares arrive: `paid`, the process date when later) from LOOKBACK_DAYS before today up to
    today (point-in-time: nothing that goes ex after today). A missing file is no action; an unreadable
    one raises (the caller says it once)."""

    LOOKBACK_DAYS = 60

    def __init__(self, root) -> None:
        from pathlib import Path

        self.root = Path(root)

    def __call__(self, today: date, symbols: Sequence[str]) -> list[Link]:
        import json

        from kaibot.ingest.daily_bars import actions_path  # research store: this module is its one live reader

        syms = {str(s).upper() for s in symbols if s}
        p = actions_path(self.root)
        if not syms or not p.is_file():
            return []
        import pyarrow.parquet as pq

        start = today - timedelta(days=self.LOOKBACK_DAYS)
        out: list[Link] = []
        for r in pq.read_table(p).to_pylist():
            kind = STORE_KINDS.get(str(r.get("type") or ""))
            sym = str(r.get("symbol") or "").upper()
            on, paid = r.get("ex_date"), r.get("process_date")
            if kind is None or sym not in syms or r.get("dup") or on is None or not on <= today:
                continue
            paid = paid if paid is not None and paid > on else None
            if (paid or on) < start:
                continue
            try:
                raw = json.loads(r.get("raw") or "{}")
            except ValueError:
                raw = {}
            new = ""
            if kind == "symbol_change":
                if str(raw.get("old_symbol") or "").upper() != sym:
                    continue  # the row of the new symbol
                new = str(raw.get("new_symbol") or "").upper()
            elif kind == "spin_off":
                new = str(raw.get("new_symbol") or "").upper()
            elif kind in ("stock_merger", "stock_and_cash_merger"):
                new = str(raw.get("acquirer_symbol") or "").upper()
            ratio = r.get("cash") if kind == "cash_merger" else r.get("ratio")
            ratio = float(ratio) if ratio is not None and ratio == ratio and ratio > 0 else None
            ref = "store-ca:" + (str(r.get("id") or "") or f"{sym}:{r.get('type')}:{on}")
            out.append(Link(kind, sym, new, str(on), ratio, ref, str(paid or "")))
        return out
