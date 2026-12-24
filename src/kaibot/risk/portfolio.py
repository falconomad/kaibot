"""The portfolio builder (issue #119, M7·S79; decision 15 sections 3 and 6; audit C1). Pure: no clock, no broker,
no database, no logging side effects (what was skipped is returned in the plan).

Target lists of multi-day strategies + the current book + limits -> whole-share target positions per
(strategy, symbol). In this order, each step can only make a position smaller:

1. volatility size: shares = equity x k x weight / ATR(20); weight clamped to 0..1, k = min(k, the level's
   `atr_risk_pct`), so no rule sizes above the level's ceiling;
2. index trend filter (only for a list with `index_filter`): while SPY is not above its 200-day average (False or
   unknown) no position may grow; sells go through;
3. maximum names (held names first, then the higher weight, then the symbol), per-name cap (one symbol across all
   sleeves), budget per strategy, sector cap (an unknown sector is one bucket), gross exposure with the cash
   buffer (intraday exposure counts), overnight exposure, gap-scenario loss (`gate.gap_loss_ps`): each scales the
   positions it covers down pro rata to the room left;
4. whole shares (rounded down); a name whose single share costs more than its room is skipped and logged;
5. no trade within 10% of the target (a kept position is re-checked against every cap; if it breaks one the
   position goes to its target instead).

Positions of strategies that sent no list this time are left alone and count against the caps. A listed name
that is not held and has no usable price or ATR is skipped and logged; a held name with a price but no usable ATR
keeps its current position and is logged. A held name with no usable price is an error for the whole build
(`ValueError`, fail closed): the book's exposure cannot be measured without it. The intraday path does not
use the builder (it keeps the gate's per-trade sizing until #118); the same builder serves the ten-year test and
live paper trading, because it only sees numbers.

`fill="ranked"` (issue #168): the pre-registered sizing of the momentum rules (docs/prereg/trend_momentum.md and
mom_12_1_band.md, choices 8-11 and Amendment 3), so that what trades live is what was tested. Instead of steps 3-5:

- a held name missing from its list is sold; the room is counted at the held prices as if every order fills, and
  sales make room for purchases at the same print;
- a list with `resize=False` keeps its held names as they are; with `resize=True` a held name whose volatility
  size differs from its current size by MORE than `band` x the size is traded to it, reductions first, an increase
  cut to the room left;
- new names in the list's order (best first): stop at `max_names`; a size below one share is skipped; a name that
  does not fit in full is cut to the room left and buying stops there;
- the room is the gross / overnight cap and, with `cash_reserve`, the cash (`build(cash=...)`) plus the plan's
  sales less `cash_reserve` x equity. The per-name cap is part of the size, as the pre-registrations write it.
- the sector cap is part of the pass (Amendment 4 of both pre-registrations): a buy or a resize increase is cut
  to its sector's room, best-ranked first, and buying goes on with the next name; a stock without a sector is
  its own sector (the pro-rata fill keeps one "unknown" bucket).
- The other book caps (gross with the cash floor, overnight, gap scenario, per-name across sleeves, budgets) are
  OUTER GUARDS: checked on the finished plan, they only cut what the plan buys, worst-ranked first, and every cut
  is in `Plan.guarded`. A run that claims the pre-registered sizing asserts `guarded` stays empty.
- `Instrument.can_open=False`: the research harness refuses an entry without the previous close or a 14-session
  ATR at the fill, after the room was counted; such a name is sized and counted, and gets no order.

Index mode (#458, M11 2.7; docs/prereg/index_core.md, design.md 2.9), ranked fill only, off unless the builder
names `index_symbol` (no live builder does): the index fund is not sized by the steps above. The list's weight for
it, w in 0..1, asks for w x `BookLimits.max_index_pct` of equity; the ranked fill first sizes every other name as
before (with the index holding counted as cash it could sell, and as one name), under `sleeve_budget_pct` when
given; the index then takes the rest, cut (each cut only smaller) to the exposure cap less everything else, the
cash plus the index held less the cash reserve, and the gap-scenario room. Whole shares. The held index is kept
when it is within `band` of that target and fits every cut. It is exempt from the per-name cap, the sector cap
and volatility sizing; the outer guards check it against `max_index_pct` instead of the per-name cap. A reduction
of the index is sent right after the sales and before every purchase, so the sleeve's buy at the same print is
funded by it (the swap); an increase is sent last.

`size_by` (addenda/position_sizes.md), ranked fill only; "swings", the default, is the volatility size above.
"same": a full place (weight 1) is an equal part of what may be invested, i.e. the smallest of the gross and overnight
caps, 100 less the cash floor and 100 less the cash reserve, divided by `max_names`. "score": a full place is
SCORE_TOP times that part, and the list's weights bring each name to between SCORE_LOW and SCORE_TOP parts
(`score_weights`). Only the size asked for changes: every cap, the cash and the guards then cut it as before, and a
name without a usable ATR(20) is still not sized (the gap scenario needs it).

Research ceiling for the index cap (#458 / #459, Amendment 4 of docs/prereg/index_core.md, Product 25 Nov 2026):
the live hard ceiling `BOOK_HARD_CEILINGS.max_index_pct` is 27% and stays so. A builder in index mode may name
`index_ceiling_pct` (27 < x <= RESEARCH_INDEX_CEILING_PCT, 97%: the 100% exposure ceiling less the 3% reserve) to
be validated against the hard ceilings with ONLY `max_index_pct` raised to x. Every other ceiling is unchanged.
Only `risk/index_core.py` (research only, imported by no live module) sets it; the live builders never do.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from kaibot.risk.gate import (
    BOOK_HARD_CEILINGS,
    CUSTOM_PAPER_CEILINGS,
    BookLimits,
    book_gap_loss_ps,
    gap_loss_ps,
    validate_book,
)
from kaibot.strategies.base import TargetList

Key = tuple[str, str]  # (strategy, symbol)
UNKNOWN_SECTOR = "unknown"
SIZES = ("same", "swings", "score")
SCORE_TOP, SCORE_LOW = 1.5, 0.5  # "score": the best name's part and the last one's, in equal parts
RESEARCH_INDEX_CEILING_PCT = 97.0  # the most a research index cap may be (module docstring); never a live value


@dataclass(frozen=True)
class Instrument:
    """Point-in-time numbers for one symbol at the decision: last price, ATR(20) in $, sector (None = unknown)."""

    px: float
    atr20: float
    sector: str | None = None
    can_open: bool = True  # False: no new position this time (see the module docstring)
    # Read only by the controls that are OFF unless a builder names them (audit 4, #1208 and #1265):
    beta: float | None = None  # beta to the index, for `book_gap_pct` (None: the floor, 1)
    adv20: float | None = None  # 20-session average dollar volume, for `max_adv_pct` (None: no purchase)


@dataclass(frozen=True)
class Skip:
    strategy: str
    symbol: str
    reason: str  # no_data | unaffordable | max_names | trend | name_cap | budget | sector | gross | overnight | gap
    #              ranked fill also: cash | refused
    detail: str = ""


@dataclass
class Exposure:
    gross: float  # $ of everything held, intraday included
    overnight: float  # $ of the multi-day book
    sectors: dict[str, float]  # $ of the multi-day book per sector
    gap_loss: float  # $ the multi-day book loses in the gap scenario

    def snapshot_fields(self, symbol: str, market: Mapping[str, Instrument]) -> dict:
        """The book fields of `gate.Snapshot` for an order in `symbol` of a multi-day sleeve."""
        return {"gross_exposure": self.gross, "overnight_exposure": self.overnight,
                "sector_exposure": self.sectors.get(_sector(market[symbol]), 0.0), "gap_loss": self.gap_loss,
                "overnight": True}


@dataclass
class Plan:
    targets: dict[Key, int]  # every (strategy, symbol) of the strategies that sent a list; 0 = sell
    orders: dict[Key, int]  # target - current, only where they differ (+ buy, - sell)
    binding: dict[Key, str]  # what decided each listed or held position's size
    skipped: list[Skip] = field(default_factory=list)
    exposure: Exposure | None = None  # of the whole book after the plan
    sequence: list[Key] = field(default_factory=list)  # the orders in the order to send them (sells first)
    guarded: dict[Key, str] = field(default_factory=dict)  # ranked fill: purchases an outer guard cut, and which


def score_weights(names: Sequence[str]) -> dict[str, float]:
    """`size_by="score"`: the names of the book, best first, to the weight of each: SCORE_TOP equal parts for the first
    down to SCORE_LOW for the last in even steps (one name alone: one part), as a share of SCORE_TOP. They average one
    part, so the whole asks for no more than `names` equal parts."""
    m = len(names)
    step = (SCORE_TOP - SCORE_LOW) / (m - 1) if m > 1 else 0.0
    return {s: (SCORE_TOP - i * step if m > 1 else 1.0) / SCORE_TOP for i, s in enumerate(names)}


def _sector(inst: Instrument) -> str:
    return inst.sector or UNKNOWN_SECTOR


def _own_sector(market: Mapping[str, Instrument], sym: str) -> str:
    """The ranked fill's sector bucket: a stock without a sector is its own sector (momentum Amendment 4)."""
    inst = market.get(sym)
    return (inst.sector if inst is not None else None) or f"own:{sym}"


def _ok(x) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x) and x > 0


# Engine audit A3, D6: an ATR(20) below this % of the price (1 basis point) is no volatility but a fault in the bars
# (frozen or denormal numbers): shares = equity x k / ATR then has no meaning, and at 5e-324 it stopped the whole
# build, sales included. No listed stock trades that quietly for 20 sessions. It drops that one name only.
MIN_ATR_PCT = 0.01


def _sizable(inst: Instrument | None) -> bool:
    """A price and an ATR(20) the sizing can use."""
    return inst is not None and _ok(inst.px) and _ok(inst.atr20) and inst.atr20 >= inst.px * MIN_ATR_PCT / 100


def _qty(q) -> int:
    q = getattr(q, "qty", q)  # a number, or a ledger Sleeve
    return max(int(math.floor(float(q) + 1e-9)), 0)


def _px(market: Mapping[str, Instrument], sym: str) -> float:
    inst = market.get(sym)
    if inst is None or not _ok(inst.px):
        raise ValueError(f"no price for held symbol {sym}")
    return float(inst.px)


def exposures(book: Mapping[Key, float], market: Mapping[str, Instrument], other_exposure: float = 0.0) -> Exposure:
    """Exposure of a multi-day book (shares per (strategy, symbol)) at the market's prices; `other_exposure` is the
    $ held outside it (intraday sleeves), counted in gross only."""
    over, gap, sectors = 0.0, 0.0, {}
    for (_, sym), q in sorted(book.items()):
        q = _qty(q)
        if q <= 0:
            continue
        px = _px(market, sym)
        inst = market[sym]
        over += q * px
        gap += q * gap_loss_ps(px, inst.atr20 if _ok(inst.atr20) else None)
        sectors[_sector(inst)] = sectors.get(_sector(inst), 0.0) + q * px
    return Exposure(gross=over + max(other_exposure, 0.0), overnight=over, sectors=sectors, gap_loss=gap)


@dataclass(frozen=True)
class PortfolioBuilder:
    limits: BookLimits
    k: float = 0.001  # decision 15: a 1-ATR move costs 0.1% of equity per position
    band: float = 0.10  # no trade within this fraction of the target
    fill: str = "pro_rata"  # pro_rata | ranked (the pre-registered sizing, see the module docstring)
    cash_reserve: float | None = None  # ranked: purchases fit in cash + sales - this x equity (None: no cash limit)
    index_symbol: str | None = None  # #458: the index fund of an index core (None: no index mode, as before)
    sleeve_budget_pct: float | None = None  # #458/#459: everything but the index at most this % of equity
    index_ceiling_pct: float | None = None  # research only (module docstring): the index cap's ceiling, else 27
    # Audit 4 area S (lane engine2b). Each is OFF (None) unless a builder names it; none of the live or research
    # builders does until the trend_momentum amendment draft (docs/prereg/drafts/) is accepted. Ranked fill only.
    # book_gap_pct (#1208, S-4): an outer guard on the BOOK gap scenario (gate.book_gap_loss: the index gaps
    #   BOOK_GAP_INDEX_PCT and every name falls by its beta, floored at 1), % of equity; cuts purchases worst first.
    # max_adv_pct (#1265, S-8): one purchase order at most this % of the name's `adv20` (a name without one buys
    #   nothing while it is on); sales are never cut.
    # atr_floor_pct (#1265, S-9): an ATR(20) below this % of the price is sized as this % of the price.
    book_gap_pct: float | None = None
    max_adv_pct: float | None = None
    atr_floor_pct: float | None = None
    # M38 B3 (#1907, decision 31): the ceiling set `limits` is validated against. None: BOOK_HARD_CEILINGS (every
    # builder before M38). Only gate.CUSTOM_PAPER_CEILINGS itself is accepted besides: the engine passes it only for
    # a Custom profile's run on a broker proven paper (engine/profile_limits.py).
    ceilings: BookLimits | None = None
    size_by: str = "swings"  # one of SIZES (the module docstring)

    def __post_init__(self) -> None:
        if self.ceilings is not None and self.ceilings is not BOOK_HARD_CEILINGS \
                and self.ceilings is not CUSTOM_PAPER_CEILINGS:
            raise ValueError("ceilings must be BOOK_HARD_CEILINGS or CUSTOM_PAPER_CEILINGS")
        ceil = BOOK_HARD_CEILINGS if self.ceilings is None else self.ceilings
        if self.index_ceiling_pct is not None:
            x = self.index_ceiling_pct
            if self.index_symbol is None:
                raise ValueError("index_ceiling_pct is for the index mode (a research index core) only")
            if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x) \
                    or not BOOK_HARD_CEILINGS.max_index_pct < x <= RESEARCH_INDEX_CEILING_PCT:
                raise ValueError(f"index_ceiling_pct={x!r} must be above {BOOK_HARD_CEILINGS.max_index_pct:g} and "
                                 f"at most {RESEARCH_INDEX_CEILING_PCT:g}")
            ceil = replace(BOOK_HARD_CEILINGS, max_index_pct=float(x))
        validate_book(self.limits, ceil)
        if not (self.k > 0 and math.isfinite(self.k)) or not (0 <= self.band < 1):
            raise ValueError("k must be > 0 and band in [0, 1)")
        if self.fill not in ("pro_rata", "ranked"):
            raise ValueError("fill is pro_rata or ranked")
        if self.size_by not in SIZES or (self.size_by != "swings" and self.fill != "ranked"):
            raise ValueError(f"size_by is one of {', '.join(SIZES)}, for the ranked fill")
        if self.cash_reserve is not None and (self.fill != "ranked" or not 0 <= self.cash_reserve < 1):
            raise ValueError("cash_reserve is for the ranked fill, in [0, 1)")
        if self.index_symbol is not None and self.fill != "ranked":
            raise ValueError("the index mode is for the ranked fill")
        if self.sleeve_budget_pct is not None and (self.index_symbol is None or not 0 <= self.sleeve_budget_pct
                                                   <= 100):
            raise ValueError("sleeve_budget_pct is for the index mode, in [0, 100]")
        for name, top in (("book_gap_pct", 100.0), ("max_adv_pct", 100.0), ("atr_floor_pct", 10.0)):
            v = getattr(self, name)
            if v is None:
                continue
            if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or not 0 < v <= top:
                raise ValueError(f"{name}={v!r} must be a number in (0, {top:g}]")
            if self.fill != "ranked":
                raise ValueError(f"{name} is for the ranked fill")

    def place_share(self) -> float:
        """The share of equity a name of weight 1 asks for with `size_by` "same" or "score" (module docstring)."""
        lim = self.limits
        invest = max(min(lim.max_gross_pct, lim.max_overnight_pct, 100 - lim.min_cash_pct,
                         100 - 100 * (self.cash_reserve or 0.0)), 0.0) / 100
        return invest / max(lim.max_names, 1) * (SCORE_TOP if self.size_by == "score" else 1.0)

    def build(self, targets: Iterable[TargetList], current: Mapping[Key, float], market: Mapping[str, Instrument],
              *, equity: float, budgets: Mapping[str, float] | None = None, index_up: bool | None = None,
              other_exposure: float = 0.0, cash: float | None = None) -> Plan:
        """`current`: shares per (strategy, symbol), every multi-day sleeve (numbers or ledger sleeves).
        `budgets`: % of equity per strategy (absent = no budget beyond the book caps). `index_up`: SPY above its
        200-day average (None = unknown, treated as below). `other_exposure`: $ held by intraday sleeves.
        `cash`: the account's cash before the plan's fills (ranked fill with a `cash_reserve`: required)."""
        if not _ok(equity):
            raise ValueError(f"equity must be > 0, got {equity!r}")
        if self.fill == "ranked":
            return self._ranked(targets, current, market, float(equity), budgets, index_up, other_exposure, cash)
        lim, eq = self.limits, float(equity)
        lists = sorted(targets, key=lambda t: t.strategy)
        if len({t.strategy for t in lists}) != len(lists):
            raise ValueError("a strategy sent its target list twice")
        active = {t.strategy for t in lists}
        cur = {k: _qty(q) for k, q in current.items() if _qty(q) > 0}
        px = {sym: _px(market, sym) for (_, sym) in cur}

        fixed: dict[Key, int] = {k: q for k, q in cur.items() if k[0] not in active}
        want: dict[Key, float] = {}  # $ wanted per active key
        weight: dict[Key, float] = {}
        binding: dict[Key, str] = {}
        skipped: list[Skip] = []
        logged: set[Key] = set()

        def skip(key: Key, reason: str, detail: str = "") -> None:
            if key not in logged:
                logged.add(key)
                skipped.append(Skip(key[0], key[1], reason, detail))

        k_eff = min(self.k, lim.atr_risk_pct / 100)
        filtered = {t.strategy for t in lists if t.index_filter and index_up is not True}
        for t in lists:
            for sym in sorted(t.weights):
                key = (t.strategy, sym)
                w = t.weights[sym]
                w = min(max(float(w), 0.0), 1.0) if isinstance(w, int | float) and math.isfinite(w) else 0.0
                inst = market.get(sym)
                if w > 0 and not _sizable(inst):
                    skip(key, "no_data", "price or ATR(20) missing")
                    if cur.get(key, 0) > 0:
                        fixed[key] = cur[key]  # keep it, and count it against the caps
                    continue
                if w > 0 and cur.get(key, 0) > 0 and not t.resize:
                    fixed[key], binding[key] = cur[key], "hold"  # the list keeps its held names as they are
                    continue
                if w > 0 and cur.get(key, 0) == 0 and not inst.can_open:
                    skip(key, "refused", "no new position in this name now")
                    continue
                weight[key] = w
                if w > 0:
                    want[key] = eq * k_eff * w / float(inst.atr20) * float(inst.px)
                    binding[key] = "vol"
                    px[sym] = float(inst.px)
        for key in cur:  # held by a strategy that sent a list, and not (usably) in it: sell
            if key[0] in active and key not in want and key not in fixed:
                want[key], binding[key] = 0.0, "exit"
                weight.setdefault(key, 0.0)

        def cut(keys: Iterable[Key], room: float, reason: str, per_dollar=lambda key: 1.0) -> None:
            keys = sorted(k for k in keys if want.get(k, 0) > 0)
            total = sum(want[k] * per_dollar(k) for k in keys)
            room = max(room, 0.0)
            if total <= room + 1e-12:
                return
            f = room / total if total > 0 else 0.0
            for k in keys:
                want[k] *= f
                binding[k] = reason

        # 2. trend filter: no position of a filtered rule may grow
        for key in sorted(want):
            if key[0] in filtered and want[key] > cur.get(key, 0) * px[key[1]] + 1e-9:
                want[key] = cur.get(key, 0) * px[key[1]]
                binding[key] = "trend"

        # 3a. maximum names
        fixed_names = {s for (_, s), q in fixed.items() if q > 0}
        cand = {s for (_, s), v in want.items() if v > 0} - fixed_names
        slots = max(lim.max_names - len(fixed_names), 0)

        def rank(sym: str):
            held = any(cur.get(k, 0) > 0 for k in want if k[1] == sym)
            return (0 if held else 1, -max(weight.get(k, 0) for k in want if k[1] == sym),
                    -sum(want[k] for k in want if k[1] == sym), sym)

        for sym in sorted(cand, key=rank)[slots:]:
            for key in sorted(k for k in want if k[1] == sym and want[k] > 0):
                want[key], binding[key] = 0.0, "max_names"

        def fixed_dollars(pred) -> float:
            return sum(q * px[s] for (n, s), q in sorted(fixed.items()) if pred(n, s))

        # 3b. per-name cap (one symbol across all sleeves)
        for sym in sorted({s for (_, s) in want}):
            room = eq * lim.max_name_pct / 100 - fixed_dollars(lambda n, s, sym=sym: s == sym)
            cut([k for k in want if k[1] == sym], room, "name_cap")
        # 3c. budget per strategy
        for strat, pct in sorted((budgets or {}).items()):
            if strat in active:
                room = eq * float(pct) / 100 - fixed_dollars(lambda n, s, strat=strat: n == strat)
                cut([k for k in want if k[0] == strat], room, "budget")
        # 3d. sector cap
        sec = {sym: _sector(market[sym]) for (_, sym) in {**fixed, **want}}
        for bucket in sorted(set(sec.values())):
            cut([k for k in want if sec[k[1]] == bucket],
                eq * lim.max_sector_pct / 100 - fixed_dollars(lambda n, s, b=bucket: sec[s] == b), "sector")
        # 3e. gross (with the cash buffer; intraday counts) and overnight
        fixed_all = fixed_dollars(lambda n, s: True)
        gross_room = eq * min(lim.max_gross_pct, 100 - lim.min_cash_pct) / 100 - max(other_exposure, 0.0) - fixed_all
        over_room = eq * lim.max_overnight_pct / 100 - fixed_all
        if over_room < gross_room:
            cut(want, over_room, "overnight")
        else:
            cut(want, gross_room, "gross")
        # 3f. gap-scenario loss
        def gap_ps(sym: str) -> float:
            inst = market[sym]
            return gap_loss_ps(px[sym], inst.atr20 if _ok(inst.atr20) else None)

        fixed_gap = sum(q * gap_ps(s) for (_, s), q in sorted(fixed.items()))
        cut(want, eq * lim.max_gap_loss_pct / 100 - fixed_gap, "gap", per_dollar=lambda k: gap_ps(k[1]) / px[k[1]])

        # 4. whole shares
        tgt: dict[Key, int] = {}
        for key in sorted(want):
            q = max(int(math.floor(want[key] / px[key[1]] + 1e-9)), 0)
            if want[key] > 0 and q == 0:
                binding[key] = "unaffordable"
                skip(key, "unaffordable", f"one share ${px[key[1]]:.2f} > room ${want[key]:.2f}")
            tgt[key] = q

        # 5. no-trade band, re-checked against every cap
        banded: dict[Key, int] = {}
        for key, q in tgt.items():
            c = cur.get(key, 0)
            if c > 0 and q > 0 and c != q and abs(q - c) < self.band * q:
                banded[key] = q
                tgt[key] = c
        if banded and not self._fits({**fixed, **tgt}, market, px, eq, budgets, active, other_exposure):
            for key, q in banded.items():
                if tgt[key] > q:  # kept above its target: back to the target (a kept smaller one only helps)
                    tgt[key] = q
        for key in banded:
            if tgt[key] == cur.get(key, 0):
                binding[key] = "band"

        # everything a rule wanted and does not get is logged with what stopped it
        for key, w in sorted(weight.items()):
            if w > 0 and tgt.get(key, 0) == 0 and cur.get(key, 0) == 0:
                skip(key, binding.get(key, "vol"))
        for key in fixed:
            if key[0] in active:
                tgt[key] = fixed[key]  # a listed name without data keeps its position
        orders = {k: q - cur.get(k, 0) for k, q in sorted(tgt.items()) if q != cur.get(k, 0)}
        book = {**fixed, **tgt}
        return Plan(targets=dict(sorted(tgt.items())), orders=orders, binding=dict(sorted(binding.items())),
                    skipped=skipped, exposure=exposures(book, market, other_exposure),
                    sequence=[k for k, q in orders.items() if q < 0] + [k for k, q in orders.items() if q > 0])

    # ---------------------------------------------------------------- the ranked fill (#168)

    def _ranked(self, targets: Iterable[TargetList], current: Mapping[Key, float], market: Mapping[str, Instrument],
                eq: float, budgets, index_up, other_exposure: float, cash: float | None) -> Plan:
        """The pre-registered sizing (module docstring). The arithmetic is the research harness's, operation for
        operation (the momentum core of the research harness, #127), so the same inputs give the same whole shares."""
        lim = self.limits
        lists = sorted(targets, key=lambda t: t.strategy)
        if len({t.strategy for t in lists}) != len(lists):
            raise ValueError("a strategy sent its target list twice")
        if self.cash_reserve is not None and (cash is None or not math.isfinite(cash)):
            raise ValueError("the ranked fill with a cash reserve needs the account's cash")
        active = {t.strategy for t in lists}
        cur = {k: _qty(q) for k, q in current.items() if _qty(q) > 0}  # the book's order is kept
        px: dict[str, float] = {}
        for (_, sym) in cur:
            px[sym] = _px(market, sym)
        ix = self.index_symbol
        ikey: Key | None = None
        iw, ihold = 0.0, 0
        if ix is not None:  # #458: the index is taken out of the ranked pass and sized after it
            owners = [t for t in lists if ix in t.weights]
            held_ix = [k for k in cur if k[1] == ix]
            if len(owners) > 1 or len(held_ix) > 1:
                raise ValueError(f"the index {ix} may be named by one list and held by one sleeve only")
            if owners:
                w0 = owners[0].weights[ix]
                iw = min(max(float(w0), 0.0), 1.0) if isinstance(w0, int | float) and math.isfinite(w0) else 0.0
                ikey = (owners[0].strategy, ix)
            elif held_ix and held_ix[0][0] in active:
                ikey = held_ix[0]  # held and no longer listed: sold
            if held_ix and ikey is not None and held_ix[0] != ikey:
                raise ValueError(f"the index {ix} is held by {held_ix[0][0]} and listed by {ikey[0]}")
            if ikey is not None:
                ihold = cur.pop(ikey, 0)
                lists = [replace(t, weights={s: w for s, w in t.weights.items() if s != ix}) for t in lists]
        fixed = {k: q for k, q in cur.items() if k[0] not in active}
        binding: dict[Key, str] = {}
        skipped: list[Skip] = []
        k_eff = min(self.k, lim.atr_risk_pct / 100)
        filtered = {t.strategy for t in lists if t.index_filter and index_up is not True}

        def weight(t: TargetList, sym: str) -> float:
            w = t.weights.get(sym, 0.0)
            return min(max(float(w), 0.0), 1.0) if isinstance(w, int | float) and math.isfinite(w) else 0.0

        listed = {(t.strategy, s): weight(t, s) for t in lists for s in t.weights if weight(t, s) > 0}
        resize_of = {t.strategy: bool(t.resize) for t in lists}
        sell = [k for k in cur if k[0] in active and k not in listed]  # in the book's order

        place = eq * self.place_share()
        capped: set[Key] = set()  # S-9: sizes the per-name cap decided, not the volatility formula

        def size(key: Key) -> float | None:
            """shares = equity x k x weight / ATR(20), whole, under the per-name cap; None without a price or ATR."""
            inst = market.get(key[1])
            if not _sizable(inst):
                return None
            room = eq * lim.max_name_pct / 100
            other = sum(q * px[k[1]] for k, q in cur.items() if k[1] == key[1] and k != key)  # other sleeves
            if other:
                room -= other
            atr = inst.atr20
            if self.atr_floor_pct is not None:
                atr = max(atr, inst.px * self.atr_floor_pct / 100)
            vol = math.floor(eq * k_eff * listed[key] / atr) if self.size_by == "swings" \
                else math.floor(place * listed[key] / inst.px)
            by_cap = math.floor(room / inst.px)
            if by_cap < vol:
                capped.add(key)
            else:
                capped.discard(key)
            return float(min(vol, by_cap))

        book_cap = min(lim.max_gross_pct, lim.max_overnight_pct) / 100 * eq
        cap = book_cap if self.sleeve_budget_pct is None else min(book_cap, self.sleeve_budget_pct / 100 * eq)
        exposure = sum(q * px[k[1]] for k, q in cur.items() if k not in sell)
        if other_exposure > 0:
            exposure += other_exposure
        names_held = {k[1] for k in cur if k not in sell}
        index_on = ikey is not None and iw > 0 and lim.max_index_pct > 0
        names = len(names_held) + (1 if index_on else 0)  # the index counts as one name
        money = None if self.cash_reserve is None else (
            cash + sum(q * px[k[1]] for k, q in cur.items() if k in sell) - self.cash_reserve * eq
            + (ihold * px[ix] if ikey is not None and ihold else 0.0))  # the index held could be sold for it

        def fits(p: float) -> float:  # whole shares that fit under the cap and in the cash
            n = math.floor(max(cap - exposure, 0.0) / p)
            return n if money is None else min(n, math.floor(max(money, 0.0) / p))

        def stop_reason(p: float) -> str:
            return "cash" if money is not None and math.floor(max(money, 0.0) / p) < math.floor(
                max(cap - exposure, 0.0) / p) else "gross"

        # the sector cap (Amendment 4 of the momentum pre-registrations): held names at their prices; a stock
        # without a sector is its own sector
        sec_cap = lim.max_sector_pct / 100 * eq
        used: dict[str, float] = {}
        for k, q in cur.items():
            if k not in sell:
                used[_own_sector(market, k[1])] = used.get(_own_sector(market, k[1]), 0.0) + q * px[k[1]]

        def sector_room(sym: str, p: float) -> float:
            return math.floor(max(sec_cap - used.get(_own_sector(market, sym), 0.0), 0.0) / p)

        tgt: dict[Key, int] = {k: 0 for k in sell}
        for k in sell:
            binding[k] = "exit"
        sequence: list[Key] = list(sell)
        # resizes of held names, reductions first (they make room); a filtered rule's names may not grow
        want = []
        for key, q in cur.items():
            if key not in listed:
                continue
            tgt[key], binding[key] = q, "hold"
            if not resize_of[key[0]]:
                continue
            t = size(key)
            if t is None:
                binding[key] = "no_data"
                skipped.append(Skip(key[0], key[1], "no_data", "price or ATR(20) missing"))
            elif t >= 1 and abs(q - t) > self.band * t:
                want.append((key, q, t))
            else:
                binding[key] = "band"
        resized = []
        for key, q, t in sorted(want, key=lambda w: w[2] - w[1]):
            if t > q:
                if key[0] in filtered:
                    binding[key] = "trend"
                    continue
                room = fits(px[key[1]])
                t = q + min(t - q, room, sector_room(key[1], px[key[1]]))
                if t <= q:
                    binding[key] = stop_reason(px[key[1]]) if room < 1 else "sector"
                    continue
            exposure += (t - q) * px[key[1]]
            if money is not None:
                money -= (t - q) * px[key[1]]
            b = _own_sector(market, key[1])
            used[b] = used.get(b, 0.0) + (t - q) * px[key[1]]
            tgt[key], binding[key] = int(t), "resize"
            resized.append(key)
        sequence += resized
        # new names, best first
        for t in lists:
            stopped: str | None = "trend" if t.strategy in filtered else None
            for sym in t.weights:
                key = (t.strategy, sym)
                if key not in listed or key in cur:
                    continue
                if stopped is None and names >= lim.max_names:
                    stopped = "max_names"
                if stopped is not None:
                    binding[key] = stopped
                    skipped.append(Skip(*key, stopped))
                    continue
                n = size(key)
                if n is None:
                    binding[key] = "no_data"
                    skipped.append(Skip(*key, "no_data", "price or ATR(20) missing"))
                    continue
                inst = market[sym]
                if n < 1:
                    binding[key] = "unaffordable"
                    skipped.append(Skip(*key, "unaffordable", "the size is below one share"))
                    continue
                p = float(inst.px)
                room = fits(p)
                if room < 1:
                    stopped = binding[key] = stop_reason(p)
                    skipped.append(Skip(*key, stopped))
                    continue
                q = min(n, room, sector_room(sym, p))
                if q < 1:  # its sector is full: the next name may fit
                    binding[key] = "sector"
                    skipped.append(Skip(*key, "sector"))
                    continue
                full = "name_cap" if key in capped else "vol" if self.size_by == "swings" else self.size_by
                why = full if q == n else stop_reason(p) if q == room else "sector"
                exposure += q * p
                if money is not None:
                    money -= q * p
                b = _own_sector(market, sym)
                used[b] = used.get(b, 0.0) + q * p
                if sym not in names_held:
                    names_held.add(sym)
                    names += 1
                px[sym] = p
                binding[key] = why
                if inst.can_open:
                    tgt[key] = int(q)
                    sequence.append(key)
                else:  # sized and counted as the harness does, then refused at the fill
                    binding[key] = "refused"
                    skipped.append(Skip(*key, "refused", "no new position in this name now"))
                if q == room and room < n:
                    stopped = why  # cut to the room left, and buying stops there
        if ikey is not None:
            sequence = self._index(ikey, iw, ihold, tgt, fixed, sequence, binding, skipped, market, px, eq,
                                   book_cap - exposure, money, len(sell))
            cur = {**cur, ikey: ihold} if ihold else cur
        guarded = self._guards(tgt, cur, fixed, sequence, market, px, eq, budgets, active, other_exposure)
        for key, why in self._order_guards(tgt, cur, sequence, market).items():
            guarded.setdefault(key, why)
        for key, why in guarded.items():
            binding[key] = f"guard:{why}"
        orders = {k: tgt[k] - cur.get(k, 0) for k in sequence if tgt[k] != cur.get(k, 0)}
        book = {**fixed, **tgt}
        return Plan(targets=dict(sorted(tgt.items())), orders=orders, binding=dict(sorted(binding.items())),
                    skipped=skipped, exposure=exposures(book, market, other_exposure),
                    sequence=[k for k in sequence if k in orders], guarded=guarded)

    def _index(self, ikey: Key, iw: float, ihold: int, tgt: dict[Key, int], fixed, sequence: list[Key], binding,
               skipped: list[Skip], market, px, eq: float, room_cap: float, money: float | None,
               n_sell: int) -> list[Key]:
        """#458: the index holding after the ranked pass (module docstring, "Index mode"). `room_cap`: the exposure
        cap less everything else after the plan; `money`: the cash plus the plan's sales plus the index held, less
        the reserve and the plan's purchases (None: no cash limit). Returns the plan's sequence with the index's
        order in it: a reduction right after the sales, an increase last."""
        lim, ix = self.limits, ikey[1]
        inst = market.get(ix)
        if inst is None or not _ok(inst.px):  # a held index without a price already failed in _px
            binding[ikey] = "no_data"
            skipped.append(Skip(*ikey, "no_data", "price missing"))
            tgt[ikey] = ihold
            return sequence
        p = float(inst.px)
        px[ix] = p
        rooms = {"index": iw * lim.max_index_pct / 100 * eq, "index_exposure": room_cap}
        if money is not None:
            rooms["index_cash"] = money
        gap_ps = gap_loss_ps(p, inst.atr20 if _ok(inst.atr20) else None)
        others = {**fixed, **tgt}
        gap_rest = sum(q * gap_loss_ps(px[k[1]], market[k[1]].atr20 if _ok(market[k[1]].atr20) else None)
                       for k, q in others.items() if q > 0 and k != ikey)
        rooms["index_gap"] = (lim.max_gap_loss_pct / 100 * eq - gap_rest) / gap_ps * p
        why = min(rooms, key=rooms.get)
        t = max(int(math.floor(max(rooms[why], 0.0) / p + 1e-9)), 0)
        if ihold == 0 and t > 0 and not inst.can_open:
            binding[ikey] = "refused"
            skipped.append(Skip(*ikey, "refused", "no new position in this name now"))
            tgt[ikey] = 0
            return sequence
        fits = min(v for k, v in rooms.items() if k != "index")
        keep = (ihold > 0 and t > 0 and abs(ihold - t) <= self.band * t and ihold * p <= fits + 1e-9 * eq
                and ihold * p <= lim.max_index_pct / 100 * eq + 1e-9 * eq)
        new = ihold if keep else t
        tgt[ikey] = new
        binding[ikey] = "index_band" if keep and new != t else why
        if new == 0 and ihold == 0 and rooms["index"] > 0:
            skipped.append(Skip(*ikey, why))
        if new < ihold:
            sequence.insert(n_sell, ikey)
        elif new > ihold:
            sequence.append(ikey)
        return sequence

    def _guards(self, tgt: dict[Key, int], cur, fixed, sequence, market, px, eq, budgets, active,
                other_exposure) -> dict[Key, str]:
        """Outer guards of the ranked fill: while the finished book breaks a book cap, the last-ranked purchase
        that adds to the breach is cut by the shares that clear it (never below the current position). A breach
        no purchase adds to (prices moved) is left to the sells; the caps never force a sale here."""
        guarded: dict[Key, str] = {}
        lim, tol = self.limits, 1e-9 * eq

        def gap_ps(sym: str) -> float:
            inst = market[sym]
            return gap_loss_ps(px[sym], inst.atr20 if _ok(inst.atr20) else None)

        caps = [("gross", lambda k: True, px.__getitem__,
                 eq * min(lim.max_gross_pct, 100 - lim.min_cash_pct) / 100 - max(other_exposure, 0.0)),
                ("overnight", lambda k: True, px.__getitem__, eq * lim.max_overnight_pct / 100),
                ("gap", lambda k: True, gap_ps, eq * lim.max_gap_loss_pct / 100)]
        if self.book_gap_pct is not None:  # #1208: the book scenario, every name falling with the index
            caps.append(("book_gap", lambda k: True, lambda sym: book_gap_loss_ps(px[sym], market[sym].beta),
                         eq * self.book_gap_pct / 100))
        ix = self.index_symbol
        caps += [("name_cap", lambda k, s=s: k[1] == s, px.__getitem__, eq * lim.max_name_pct / 100)
                 for s in sorted({s for (_, s) in {**fixed, **tgt}}) if s != ix]
        if ix is not None:  # #458: the index fund's own cap replaces the per-name cap for it
            caps.append(("index_cap", lambda k: k[1] == ix, px.__getitem__, eq * lim.max_index_pct / 100))
        caps += [("budget", lambda k, n=n: k[0] == n, px.__getitem__, eq * float(p) / 100)
                 for n, p in sorted((budgets or {}).items()) if n in active]
        for name, covers, per_share, room in caps:
            for key in reversed(sequence):
                excess = sum(q * per_share(k[1]) for k, q in {**fixed, **tgt}.items() if q > 0 and covers(k)) - room
                if excess <= tol:
                    break
                grow = tgt[key] - cur.get(key, 0)
                if grow <= 0 or not covers(key):
                    continue
                cut = min(grow, math.ceil(excess / per_share(key[1]) - 1e-9))
                tgt[key] -= cut
                guarded.setdefault(key, name)
        return guarded

    def _order_guards(self, tgt: dict[Key, int], cur, sequence, market) -> dict[Key, str]:
        """#1265 S-8: with `max_adv_pct`, a purchase (target above the current position) is cut to that share of the
        name's 20-session average dollar volume, in whole shares; without a usable `adv20` it buys nothing. A sale
        is never cut. Off (empty) without `max_adv_pct`."""
        out: dict[Key, str] = {}
        if self.max_adv_pct is None:
            return out
        for key in sequence:
            grow = tgt[key] - cur.get(key, 0)
            if grow <= 0:
                continue
            inst = market.get(key[1])
            adv = inst.adv20 if inst is not None else None
            p = inst.px if inst is not None else 0.0
            most = math.floor(adv * self.max_adv_pct / 100 / p + 1e-9) if _ok(adv) and _ok(p) else 0
            if grow > most:
                tgt[key] = cur.get(key, 0) + max(most, 0)
                out[key] = "adv"
        return out

    def _fits(self, book: dict[Key, int], market, px, eq, budgets, active, other_exposure) -> bool:
        lim, tol = self.limits, 1e-9 * eq
        ex = exposures(book, market, other_exposure)
        by_sym: dict[str, float] = {}
        by_strat: dict[str, float] = {}
        for (n, s), q in book.items():
            by_sym[s] = by_sym.get(s, 0.0) + q * px[s]
            by_strat[n] = by_strat.get(n, 0.0) + q * px[s]
        return (ex.gross <= eq * min(lim.max_gross_pct, 100 - lim.min_cash_pct) / 100 + tol
                and ex.overnight <= eq * lim.max_overnight_pct / 100 + tol
                and all(v <= eq * lim.max_sector_pct / 100 + tol for v in ex.sectors.values())
                and ex.gap_loss <= eq * lim.max_gap_loss_pct / 100 + tol
                and all(v <= eq * lim.max_name_pct / 100 + tol for v in by_sym.values())
                and all(by_strat.get(n, 0.0) <= eq * float(p) / 100 + tol
                        for n, p in (budgets or {}).items() if n in active))
