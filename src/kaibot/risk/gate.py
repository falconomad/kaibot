"""Deterministic risk gate. Pure functions: numbers in, verdict or room out.

No LLM output can bypass or alter a verdict, and no agent sizes anything.
Policy numbers come from the aggressiveness profile (config/profiles.yaml).

Who guards what (engine audit A3, D6). `evaluate` judges one per-trade proposal: the retired intraday path, its shadow
rules and the replays call it; the LIVE multi-day book does not. That book is held by the portfolio builder
(risk/portfolio.py: sizes and caps at the previous close), the carried buys' check (engine/daily.carry_room), the
send step (engine/live_daily `_gate_check`: the pre-send gate, the cash budget and `book_room` below at the run's own
caps, `send_limits`) and the engine's holds (`Engine.entry_reason`, engine/order_path.py). From this module the live
book uses the ceilings and their validation, `send_limits`, `book_room`, `held_value` and the run-end arithmetic.

Book-level checks (issue #119, decision 15 sections 3 and 6): a `Snapshot` may carry the book's gross, overnight and
sector exposure and its gap-scenario loss, checked against `BookLimits` (their own hard ceilings,
`BOOK_HARD_CEILINGS`). A snapshot without them (every intraday snapshot today) gets exactly the verdict it got
before; a proposal for a multi-day sleeve (`overnight=True`) without them is refused (`book_known`).
A multi-day buy whose ATR(20) (`Proposal.atr`) is missing, non-finite or not positive is refused (`atr_known`):
the gap scenario is max(10%, 3 x ATR20), so the flat 10% alone would under-count it. The 10%-only value of
`gap_loss_ps(px, None)` is never used to approve a multi-day buy. Sells and the intraday path are not affected.
`BookLimits` is a separate policy so that `RiskPolicy`, its hash and every trial digest built from it stay
byte-identical for the intraday path.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from enum import StrEnum


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class State(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class RiskPolicy:
    risk_per_trade_pct: float  # e.g. 0.5 => 0.5% of equity at risk between entry and stop
    max_position_pct: float  # max single-name exposure as % of equity
    max_open_risk_pct: float  # sum of open (entry-stop) risk
    max_daily_loss_pct: float  # halts NEW entries for the day when breached
    max_positions: int
    max_entries_per_day: int = 20
    run_drawdown_end_pct: float = 8.0  # run ends when drawdown from the run's peak reaches this
    max_quote_age_s: float = 5.0
    warn_fraction: float = 0.8  # warn when post-trade value >= 80% of a limit
    allow_short: bool = False


# Hard ceilings: no profile may loosen these (PRD v2). Profiles are validated against them at load time.
HARD_CEILINGS = RiskPolicy(risk_per_trade_pct=1.0, max_position_pct=20, max_open_risk_pct=3.0,
                           max_daily_loss_pct=3.0, max_positions=8, max_entries_per_day=30,
                           run_drawdown_end_pct=12.0, max_quote_age_s=5.0)


@dataclass(frozen=True)
class BookLimits:
    """Book-level limits for multi-day sleeves (all % of equity unless noted). The level values in
    config/profiles.yaml were confirmed by the stakeholder on 13 Nov 2026 (decision 15 section 11, "option A, as
    tested": the pre-registered limits of trend_momentum)."""

    atr_risk_pct: float = 0.1  # k: a 1-ATR(20) move costs this % of equity per position (shares = E x k / ATR)
    max_name_pct: float = 10.0  # one symbol, all sleeves together
    max_gross_pct: float = 100.0  # everything held (intraday included)
    max_overnight_pct: float = 100.0  # multi-day sleeves held over the close
    max_sector_pct: float = 30.0
    max_names: int = 20  # distinct symbols in the multi-day book
    min_cash_pct: float = 2.0  # a FLOOR: cash kept aside (gross may not exceed 100 - this)
    max_gap_loss_pct: float = 12.0  # per-name gap scenario (gap_loss_ps); cannot bind for the momentum rule (S-4)
    # #206: the multi-day book's own run end, % below the book's peak equity (the run's pot plus the book's P&L).
    # Separate from RiskPolicy.run_drawdown_end_pct (the intraday run end, unchanged); see `book_run_ended`.
    # The line at which the book is SOLD, not the most it can lose: a fall between two checks, or a gap, passes it.
    run_drawdown_end_pct: float = 13.0
    # #458 (M11 2.7; design.md 2.9; stakeholder, 21 Nov 2026: index funds get their own cap): the share of equity
    # the index fund (the universe's market symbol, SPY) may take in a book built with an index core
    # (`PortfolioBuilder(index_symbol=...)`). It replaces the per-name cap for that one holding only. 0 = no index
    # fund, which is every live profile: config/profiles.yaml sets no value, and no live builder names an index.
    max_index_pct: float = 0.0


# Ceilings for book limits; no profile or owner setting may loosen them (min_cash_pct is a floor).
BOOK_HARD_CEILINGS = BookLimits(atr_risk_pct=0.25, max_name_pct=HARD_CEILINGS.max_position_pct, max_gross_pct=100.0,
                                max_overnight_pct=100.0, max_sector_pct=40.0, max_names=30, min_cash_pct=1.0,
                                max_gap_loss_pct=15.0,
                                # stakeholder, 13 Nov 2026: 1.5 x the ten-year test's max drawdown at the 100% cap.
                                # A TRIGGER, not a bound on the loss (audit 4 S-3, #1207): reaching it starts the
                                # book's sale at market (confirmed a minute apart); a gap opens past it (a 1987-style
                                # day: about -24% in a day, 33% from the peak, in the audit's probe)
                                run_drawdown_end_pct=27.0,
                                # #458, #600 (stakeholder, 23 Nov 2026): the index fund's cap is 27% at every
                                # level, and the ceiling is 27 too, so no config edit can raise it (was 97)
                                max_index_pct=27.0)
BOOK_FLOORS = ("min_cash_pct",)

# M38 B3 (#1907; decision 31 section 4, the owner's ruling of 21 Dec 2026, "truly everything", paper only): the
# ceilings of a Custom profile's run on PAPER. A separate set: HARD_CEILINGS and BOOK_HARD_CEILINGS above are not
# changed and still bind every other run (profiles 1-3, and Custom on anything that is not provably paper). Still
# long only with no leverage (gross and overnight at most 100%, an always-on integrity rule, not a net). "Off" for a
# cap is its ceiling here (100%), for the cash floor 0, for the run end 100% (a fall of everything).
CUSTOM_PAPER_CEILINGS = BookLimits(atr_risk_pct=1.0, max_name_pct=100.0, max_gross_pct=100.0, max_overnight_pct=100.0,
                                   max_sector_pct=100.0, max_names=50, min_cash_pct=0.0, max_gap_loss_pct=100.0,
                                   run_drawdown_end_pct=100.0, max_index_pct=BOOK_HARD_CEILINGS.max_index_pct)
# a Custom profile's setting key (migration 0103's registry) -> the BookLimits fields it sets
# (`atr_risk_pct`, the size per stock, is the rule's k: #1909 sets it with the rule's settings, not here)
CUSTOM_BOOK_KEYS = {"max_name_pct": ("max_name_pct",),
                    "max_exposure_pct": ("max_gross_pct", "max_overnight_pct"), "max_sector_pct": ("max_sector_pct",),
                    "max_names": ("max_names",), "min_cash_pct": ("min_cash_pct",),
                    "max_gap_loss_pct": ("max_gap_loss_pct",), "run_end_pct": ("run_drawdown_end_pct",)}
CUSTOM_OFF_OK = ("max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct", "run_end_pct")


def book_ceilings(kind: object, paper: object) -> BookLimits:
    """The ceiling set a run's book is validated against: CUSTOM_PAPER_CEILINGS only for a Custom profile (kind
    exactly "custom") on a broker proven paper (`paper` exactly True); BOOK_HARD_CEILINGS for everything else."""
    return CUSTOM_PAPER_CEILINGS if kind == "custom" and paper is True else BOOK_HARD_CEILINGS


def custom_book_limits(base: BookLimits, settings: Mapping, ceil: BookLimits) -> BookLimits:
    """A Custom profile's numbers on top of `base` (the level's live book). A key absent keeps base's value; null
    ("off", only where CUSTOM_OFF_OK) is CUSTOM_PAPER_CEILINGS' value, so "off" against any other ceiling is
    refused. Unknown keys, wrong types and values past `ceil` are refused (ValueError), never clamped: the same
    relaxed settings checked against BOOK_HARD_CEILINGS are refused."""
    changes: dict[str, float | int] = {}
    for k, v in (settings or {}).items():
        if k not in CUSTOM_BOOK_KEYS:
            raise ValueError(f"unknown custom book setting {k!r}")
        targets = CUSTOM_BOOK_KEYS[k]
        if v is None:
            if k not in CUSTOM_OFF_OK:
                raise ValueError(f"custom book setting {k} cannot be switched off")
            for t in targets:
                changes[t] = getattr(CUSTOM_PAPER_CEILINGS, t)
            continue
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or v < 0:
            raise ValueError(f"custom book setting {k}={v!r} must be a number >= 0")
        if k == "max_names" and v != int(v):
            raise ValueError(f"custom book setting {k}={v!r} must be a whole number")
        if v > 100:
            raise ValueError(f"custom book setting {k}={v!r} is above 100")
        for t in targets:
            changes[t] = int(v) if t == "max_names" else float(v)
    out = replace(base, **changes)
    validate_book(out, ceil)
    return out


def relaxed_fields(lim: BookLimits) -> list[str]:
    """The fields of `lim` past BOOK_HARD_CEILINGS (a floor: below it), in field order: what a Custom run on paper
    has relaxed (session_start lists them; an empty list is a book every profile could run)."""
    out = []
    for f in fields(BookLimits):
        v, c = getattr(lim, f.name), getattr(BOOK_HARD_CEILINGS, f.name)
        if (v < c) if f.name in BOOK_FLOORS else (v > c):
            out.append(f.name)
    return out

# The gap scenario: every overnight position opens this far below its last price; a resting stop does not help
# (a stop gapped through fills at the open, decision 15 section 5).
# What it is NOT (audit 4 S-4, #1208): a bound on a one-day loss. It takes each name's gap alone; for the
# pre-registered rule (k = 0.1%, at most 30 names, 97% invested) it is at most ~9.7% of equity, so the 15% cap
# never cuts anything, while a 1987-style day costs the same book ~24% (every name falls together). The book
# scenario below (`book_gap_loss`) is the one that can bind; it is a guard only where a builder names
# `book_gap_pct` (none does until the pre-registration's amendment is accepted).
GAP_SCENARIO_PCT = 10.0
GAP_SCENARIO_ATR = 3.0
# The BOOK gap scenario (#1208): the index opens this much lower (the S&P 500 on 19 Oct 1987) and every overnight
# name falls its beta times that, the beta floored here (a name is never assumed to fall less than the index).
BOOK_GAP_INDEX_PCT = 20.5
BOOK_GAP_BETA_FLOOR = 1.0


def index_cap_dollars(equity: float, lim: BookLimits) -> float:
    """#458: the most the index fund may hold, in dollars (`max_index_pct` of equity; 0 without an index core)."""
    return max(float(equity), 0.0) * lim.max_index_pct / 100


def drawdown_pct(peak: float, equity: float) -> float:
    """% below the peak (0 at or above it, and 0 without a positive peak)."""
    if not peak > 0 or equity >= peak:
        return 0.0
    return min((peak - equity) / peak * 100, 100.0)


def run_drawdown_reached(peak: float, equity: float, end_pct: float) -> bool:
    """A run end: equity at or below `end_pct` % under the peak. The same expression engine/core used before #206
    for the run's end (RiskPolicy.run_drawdown_end_pct); now also the multi-day book's (`book_run_ended`)."""
    return equity <= peak * (1 - end_pct / 100)


def book_run_ended(peak: float, equity: float, lim: BookLimits) -> bool:
    """#206: the multi-day book has reached its own run end (`BookLimits.run_drawdown_end_pct`). `peak`, `equity`:
    the book's equity, the run's pot plus the book's P&L since the run began (realised, dividends, marks). What the
    engine does then: engine/core.Engine._book_end."""
    return run_drawdown_reached(peak, equity, lim.run_drawdown_end_pct)


def intraday_equity(run_equity: float, book_pnl: float) -> float:
    """#206: the run's equity without the multi-day book's P&L, which the intraday run end is measured on once a
    multi-day book trades (the book has its own end). With no multi-day P&L it is the run's equity: unchanged."""
    return run_equity - book_pnl


def gap_loss_ps(px: float, atr: float | None) -> float:
    """$ lost per share in the gap scenario: the larger of a 10% gap and a 3-ATR(20) gap.

    `atr=None` gives the 10% floor only; `evaluate` refuses a multi-day buy without a usable ATR (`atr_known`), so
    that value is used only to measure positions already held, never to approve a new one."""
    return max(px * GAP_SCENARIO_PCT / 100, GAP_SCENARIO_ATR * (atr or 0.0))


def book_gap_beta(beta: float | None) -> float:
    """The beta the book scenario uses: the name's own when it is a finite number above the floor, else the floor
    (missing, NaN, infinite, negative or low betas all count as 1: never "this name falls less")."""
    if isinstance(beta, int | float) and not isinstance(beta, bool) and math.isfinite(beta):
        return max(float(beta), BOOK_GAP_BETA_FLOOR)
    return BOOK_GAP_BETA_FLOOR


def book_gap_loss_ps(px: float, beta: float | None, index_gap_pct: float = BOOK_GAP_INDEX_PCT) -> float:
    """$ lost per share in the book scenario: beta x the index gap, never more than the share's price."""
    return px * min(book_gap_beta(beta) * index_gap_pct / 100, 1.0)


def book_gap_loss(positions: Mapping[str, float], betas: Mapping[str, float | None],
                  index_gap_pct: float = BOOK_GAP_INDEX_PCT) -> float:
    """#1208 (audit 4 S-4): $ the overnight book loses when the index gaps `index_gap_pct` lower and every name
    falls together, by its beta (`book_gap_beta`) times that, at most its whole value. `positions`: $ held per
    symbol (a value <= 0 holds nothing). Pure; a non-finite value or gap is refused (ValueError), never skipped."""
    if isinstance(index_gap_pct, bool) or not isinstance(index_gap_pct, int | float) \
            or not math.isfinite(index_gap_pct) or index_gap_pct < 0:
        raise ValueError(f"index_gap_pct={index_gap_pct!r} must be a finite number >= 0")
    loss = 0.0
    for sym, v in sorted(positions.items()):
        if not isinstance(v, int | float) or isinstance(v, bool) or not math.isfinite(v):
            raise ValueError(f"position {sym}={v!r} must be a finite number")
        if v > 0:
            loss += book_gap_loss_ps(float(v), betas.get(sym), index_gap_pct)
    return loss


def validate_book(lim: BookLimits, ceil: BookLimits = BOOK_HARD_CEILINGS) -> None:
    for f in fields(BookLimits):
        v, c = getattr(lim, f.name), getattr(ceil, f.name)
        if not isinstance(v, int | float) or isinstance(v, bool) or not math.isfinite(v) or v < 0:
            raise ValueError(f"book limit {f.name}={v!r} must be a number >= 0")
        if f.name in BOOK_FLOORS:
            if v < c or v > 100:
                raise ValueError(f"book limit loosens hard floor: {f.name}={v} < {c}")
        elif v > c:
            raise ValueError(f"book limit loosens hard ceiling: {f.name}={v} > {c}")


def tighten_book(level: BookLimits, owner: dict | None) -> BookLimits:
    """The owner's book settings on top of the level's: each may only tighten (lower a cap, raise the cash
    buffer). Anything looser, unknown or of the wrong type is refused (ValueError), never clamped."""
    if not owner:
        return level
    names = {f.name: f for f in fields(BookLimits)}
    changes = {}
    for k, v in owner.items():
        if k not in names:
            raise ValueError(f"unknown book setting {k!r}")
        if isinstance(v, bool) or not isinstance(v, int | float) or (k == "max_names" and v != int(v)):
            raise ValueError(f"book setting {k}={v!r} has the wrong type")
        changes[k] = int(v) if k == "max_names" else float(v)
    out = replace(level, **changes)
    validate_book(out, level)
    validate_book(out)
    return out


POLICY_CAPS = ("risk_per_trade_pct", "max_position_pct", "max_open_risk_pct", "max_daily_loss_pct",
               "max_positions", "max_entries_per_day", "run_drawdown_end_pct", "max_quote_age_s")


def _limit_number(v: object) -> bool:
    """A usable limit: a real number (not a bool), finite and >= 0 (audit 3 E-11, #857)."""
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def validate_policy(pol: RiskPolicy, ceil: RiskPolicy = HARD_CEILINGS) -> None:
    """Refuses a policy that loosens `ceil` or carries a limit that is not a usable number.

    Audit 3 E-11 (#857): every numeric field must be finite and >= 0 (as `validate_book` requires), so a NaN, an
    infinity or a negative limit is refused at load time instead of switching a check off (`x > nan` is False).
    `warn_fraction` must also be at most 1, `allow_short` a bool. A ceiling that is itself not a usable number
    refuses every policy measured against it (fail closed)."""
    for f in POLICY_CAPS:
        v, c = getattr(pol, f), getattr(ceil, f)
        if not _limit_number(v):
            raise ValueError(f"profile limit {f}={v!r} must be a finite number >= 0")
        if not _limit_number(c) or not v <= c:
            raise ValueError(f"profile loosens hard ceiling: {f}={v} > {c}")
    if not _limit_number(pol.warn_fraction) or pol.warn_fraction > 1:
        raise ValueError(f"profile warn_fraction={pol.warn_fraction!r} must be a finite number in 0..1")
    if not isinstance(pol.allow_short, bool):
        raise ValueError(f"profile allow_short={pol.allow_short!r} must be true or false")
    if pol.allow_short and not ceil.allow_short:
        raise ValueError("shorts are disabled in v1")


@dataclass(frozen=True)
class Snapshot:
    equity: float
    day_start_equity: float
    open_positions: int
    symbol_exposure: float  # current $ exposure in this symbol
    open_risk: float  # current $ open risk across positions
    quote_age_s: float
    kill_switch: bool
    reconciled: bool
    market_open: bool
    data_ok: bool = True
    in_entry_window: bool = True  # 09:35-15:45 ET
    event_blackout: bool = False  # FOMC/CPI +-30 min
    pump_risk: bool = False  # alt-data long-block (the one alt signal used from day 1)
    symbol_halted: bool = False  # LULD / exchange halt
    has_open_position_in_symbol: bool = False
    entries_today: int = 0
    run_peak_equity: float | None = None
    buying_power: float | None = None  # ledger-capped; never exceeds the onboarding amount
    # Book-level fields (#119). None = not known; checked only when given, required when `overnight`.
    gross_exposure: float | None = None  # $ of everything held
    overnight_exposure: float | None = None  # $ of multi-day sleeves
    sector_exposure: float | None = None  # $ held in this symbol's sector
    gap_loss: float | None = None  # $ the overnight book loses in the gap scenario
    overnight: bool = False  # the proposal is for a multi-day sleeve (held over the close)


@dataclass(frozen=True)
class Proposal:
    symbol: str
    side: Side
    entry: float
    stop: float
    target: float | None = None
    atr: float | None = None  # ATR(20), for the gap scenario of a multi-day proposal


@dataclass
class Check:
    rule: str
    state: State
    actual: float | str
    limit: float | str


@dataclass
class Verdict:
    approved: bool
    qty: int
    binding: str
    max_loss: float
    checks: list[Check] = field(default_factory=list)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.state is State.FAIL]


def open_risk_budget(s: Snapshot, pol: RiskPolicy) -> float:
    """$ open risk allowed: min(policy cap, room left before the daily stop)."""
    day_loss = max(0.0, s.day_start_equity - s.equity)
    room_to_stop = max(0.0, s.day_start_equity * pol.max_daily_loss_pct / 100 - day_loss)
    return min(s.equity * pol.max_open_risk_pct / 100, room_to_stop)


def _book_caps(p: Proposal, s: Snapshot, book: BookLimits | None) -> list[tuple[str, str, float, float, float]]:
    """(rule, candidate, current $, per-share $, limit %) for every book check that applies to this buy."""
    if book is None or p.side is not Side.BUY:
        return []
    out = []
    if s.gross_exposure is not None:
        out.append(("gross_pct", "gross_headroom", s.gross_exposure, p.entry,
                    min(book.max_gross_pct, 100 - book.min_cash_pct)))
    if s.sector_exposure is not None:
        out.append(("sector_pct", "sector_headroom", s.sector_exposure, p.entry, book.max_sector_pct))
    if s.overnight:
        if s.overnight_exposure is not None:
            out.append(("overnight_pct", "overnight_headroom", s.overnight_exposure, p.entry,
                        book.max_overnight_pct))
        if s.gap_loss is not None:
            out.append(("gap_loss_pct", "gap_headroom", s.gap_loss, gap_loss_ps(p.entry, p.atr),
                        book.max_gap_loss_pct))
    return out


def _book_known(s: Snapshot, book: BookLimits | None) -> bool:
    return book is not None and None not in (s.gross_exposure, s.overnight_exposure, s.sector_exposure, s.gap_loss)


def _atr_known(atr: float | None) -> bool:
    return isinstance(atr, int | float) and not isinstance(atr, bool) and math.isfinite(atr) and atr > 0


def _whole(x: float) -> int:
    """Whole shares; a count too large to be a number (a price or a stop distance near zero) is none (A3, D6)."""
    return math.floor(x) if math.isfinite(x) else 0


def size_position(p: Proposal, s: Snapshot, pol: RiskPolicy,
                  book: BookLimits | None = None) -> tuple[int, str, dict[str, int]]:
    """Return (qty, binding_constraint, candidates). Long-only unless policy allows shorts."""
    per_share_risk = abs(p.entry - p.stop)
    if per_share_risk <= 0 or p.entry <= 0:
        return 0, "invalid_stop", {}
    cands = {
        "risk_per_trade": _whole(s.equity * pol.risk_per_trade_pct / 100 / per_share_risk),
        "position_cap": _whole(max(s.equity * pol.max_position_pct / 100 - s.symbol_exposure, 0) / p.entry),
        "open_risk_headroom": _whole(max(open_risk_budget(s, pol) - s.open_risk, 0) / per_share_risk),
    }
    if s.buying_power is not None:
        cands["buying_power"] = _whole(max(s.buying_power, 0) / p.entry)
    if p.side is Side.SELL and not pol.allow_short:  # #1595 R6-8: a long-only sale sells at most what is held
        cands["shares_held"] = _whole(max(s.symbol_exposure, 0) / p.entry + 1e-9)
    for _, cand, cur, per_share, lim in _book_caps(p, s, book):
        cands[cand] = _whole(max(s.equity * lim / 100 - cur, 0) / per_share) if per_share > 0 else 0
    binding = min(cands, key=cands.get)
    return max(cands[binding], 0), binding, cands


# Engine audit A3, D1: how far prices may carry a planned buy past the run's own cap at the send, in points of equity.
# A plan is sized at the previous close to the cap itself, so an ordinary day would trim it by a hair. The live caller
# measures the book and the equity at the same prices (`LiveDaily._book_room`): a 60% book is then 60.7% of the equity
# on a +3% day, and one point covers a day of about +4.3%. Not tuned on results; never past the hard ceiling.
SEND_DRIFT_PCT = 1.0
SEND_CAPS = ("max_name_pct", "max_gross_pct", "max_overnight_pct", "max_sector_pct")


def send_limits(level: BookLimits, ceil: BookLimits = BOOK_HARD_CEILINGS) -> BookLimits:
    """Engine audit A3, D1: the limits `book_room` holds a buy to at the send: the run's own (`level`: the level's or
    the Custom profile's, what the builder sized with) plus SEND_DRIFT_PCT points for the price move since the sizing
    close, and never looser than `ceil`. The cash floor gives way by the same points (it lowers the gross cap), never
    below the ceiling set's floor. A cap of 0 stays 0 (nothing may be held). Every other field: the tighter one.
    Before, only `ceil` was asked at the send, so while the plan's sales did not fill, its buys went out on top of the
    old names, past the level's exposure cap. Pure; a field that is no usable number is refused (ValueError)."""
    vals: dict[str, float | int] = {}
    for f in fields(BookLimits):
        a, c = getattr(level, f.name), getattr(ceil, f.name)
        if not _finite(a, 0.0) or not _finite(c, 0.0):
            raise ValueError(f"book limit {f.name}={a!r} (ceiling {c!r}) must be a number >= 0")
        if f.name in BOOK_FLOORS:
            vals[f.name] = max(a - SEND_DRIFT_PCT, c)
        elif f.name in SEND_CAPS and a > 0:
            vals[f.name] = min(a + SEND_DRIFT_PCT, c)
        else:
            vals[f.name] = min(a, c)
    return BookLimits(**vals)


def book_room(symbol: str, equity: float, book: Mapping[str, float], sectors: Mapping[str, str | None],
              lim: BookLimits = BOOK_HARD_CEILINGS) -> tuple[float, str]:
    """Audit 6, R6-1 (#1559): the $ a multi-day BUY of `symbol` may still add at send time without taking the
    finished book past the book caps of `lim` (the live caller passes `send_limits`: the run's own caps with a
    small allowance for the day's move, inside its ceilings): per name (`max_name_pct`), gross with the cash floor
    (min(`max_gross_pct`, 100 - `min_cash_pct`)), overnight (`max_overnight_pct`) and sector (`max_sector_pct`;
    a stock without a sector is its own sector, as the ranked fill counts it). Returns (room $ >= 0, the binding
    check). Pure; fail closed: a non-finite or negative holding, or an equity that is not a positive finite
    number, gives (0.0, "inputs_finite").

    `book`: $ per symbol held or working to buy, every rule together, at send-time prices (`held_value`: a stock
    without one at the higher of its last close and its cost). The multi-day book is
    the whole book (the intraday path is retired), so gross and overnight are the same sum today.

    Not re-checked here: the gap scenario (`max_gap_loss_pct`). Its only input besides prices is ATR(20) from the
    same daily view the builder sized with, so a send-time copy would repeat the builder's number; at the 10% floor
    alone it is at most 10% of a book capped at 99%, under every ceiling. An oversize from a wrong ATR is a value
    error, which the per-name and gross caps here, the value cap and the cash budget bound."""
    if not _finite(equity, 0.0, strict=True) or not all(_finite(v, 0.0) for v in book.values()):
        return 0.0, "inputs_finite"

    def sector(sym: str) -> str:
        return sectors.get(sym) or f"own:{sym}"

    total = sum(book.values())
    mine = sector(symbol)
    rooms = {
        "name_pct": equity * lim.max_name_pct / 100 - book.get(symbol, 0.0),
        "gross_pct": equity * min(lim.max_gross_pct, 100 - lim.min_cash_pct) / 100 - total,
        "overnight_pct": equity * lim.max_overnight_pct / 100 - total,
        "sector_pct": equity * lim.max_sector_pct / 100 - sum(v for s, v in book.items() if sector(s) == mine),
    }
    binding = min(rooms, key=rooms.get)
    return max(rooms[binding], 0.0), binding


def held_value(shares: float, price: float | None, last_close: float | None = None,
               cost: float | None = None) -> float | None:
    """#1782 (seed 162): the $ a holding (or working buy) counts for in `book_room`. At its send-time `price` when
    that is a positive finite number; else conservatively at the higher of its `last_close` and its `cost` (each
    used only when positive and finite), so one stock without a quote does not stop the book's other buys. None
    when nothing bounds it (or `shares` is not a finite number >= 0): the caller then fails closed. Pure."""
    if not _finite(shares, 0.0):
        return None
    if _finite(price, 0.0, strict=True):
        return float(shares) * float(price)
    bounds = [float(x) for x in (last_close, cost) if _finite(x, 0.0, strict=True)]
    return float(shares) * max(bounds) if bounds else None


def _finite(x, low: float | None = None, strict: bool = False) -> bool:
    """A real number (not a bool), finite, and >= `low` (> `low` with `strict`) when `low` is given."""
    if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x):
        return False
    return low is None or (x > low if strict else x >= low)


SNAPSHOT_FLAGS = ("kill_switch", "reconciled", "market_open", "data_ok", "in_entry_window", "event_blackout",
                  "pump_risk", "symbol_halted", "has_open_position_in_symbol", "overnight")


def bad_inputs(p: Proposal, s: Snapshot) -> list[str]:
    """Audit 6, T6-9 (#1688): the names of the numbers of `p` and `s` that are not finite, or are negative (or zero)
    where they cannot be, and (engine audit A3, D6) of the flags of `s` that are not exactly True or False: a NaN or
    a "5" read as true (`reconciled`), a None as off (`kill_switch`). Empty: every input is usable. Pure.
    `Proposal.atr` is judged by its own check (`atr_known`, multi-day buys only; the intraday path does not read
    it)."""
    bad = [n for n, x in (("equity", s.equity), ("day_start_equity", s.day_start_equity),
                          ("entry", p.entry), ("stop", p.stop)) if not _finite(x, 0.0, strict=True)]
    bad += [n for n, x in (("open_positions", s.open_positions), ("entries_today", s.entries_today),
                           ("symbol_exposure", s.symbol_exposure), ("open_risk", s.open_risk),
                           ("quote_age_s", s.quote_age_s)) if not _finite(x, 0.0)]
    if s.run_peak_equity is not None and not _finite(s.run_peak_equity, 0.0, strict=True):
        bad.append("run_peak_equity")
    if s.buying_power is not None and not _finite(s.buying_power):
        bad.append("buying_power")
    for n in ("gross_exposure", "overnight_exposure", "sector_exposure", "gap_loss"):
        x = getattr(s, n)
        if x is not None and not _finite(x, 0.0):
            bad.append(n)
    if p.target is not None and not _finite(p.target, 0.0, strict=True):
        bad.append("target")
    return bad + [n for n in SNAPSHOT_FLAGS if not isinstance(getattr(s, n), bool)]


def evaluate(p: Proposal, s: Snapshot, pol: RiskPolicy, book: BookLimits | None = None) -> Verdict:
    """The verdict on one proposal. Audit 6, T6-9 (#1688): a number of the proposal or snapshot that is not finite,
    or is negative (or zero) where it cannot be (`bad_inputs`), is one FAIL check `inputs_finite` and nothing else
    is judged: never approved, never raises (a NaN peak used to read as "no drawdown")."""
    bad = bad_inputs(p, s)
    if bad:
        return Verdict(False, 0, "inputs_finite", 0.0,
                       [Check("inputs_finite", State.FAIL, ", ".join(bad), "finite and in range")])
    checks: list[Check] = []

    def hard(rule: str, ok: bool, actual, limit) -> None:
        checks.append(Check(rule, State.PASS if ok else State.FAIL, actual, limit))

    hard("kill_switch", not s.kill_switch, "on" if s.kill_switch else "off", "off")
    hard("reconciled", s.reconciled, s.reconciled, True)
    hard("market_open", s.market_open, s.market_open, True)
    hard("entry_window", s.in_entry_window, s.in_entry_window, "09:35-15:45 ET")
    hard("event_blackout", not s.event_blackout, s.event_blackout, False)
    hard("data_ok", s.data_ok, s.data_ok, True)
    hard("pump_risk", not (s.pump_risk and p.side is Side.BUY), s.pump_risk, False)
    hard("symbol_halted", not s.symbol_halted, s.symbol_halted, False)
    hard("duplicate_symbol", not s.has_open_position_in_symbol, s.has_open_position_in_symbol, False)
    hard("entries_today", s.entries_today < pol.max_entries_per_day, s.entries_today, pol.max_entries_per_day)
    peak = s.run_peak_equity or s.day_start_equity
    run_dd = max(0.0, (peak - s.equity) / peak * 100)
    hard("run_drawdown_pct", run_dd < pol.run_drawdown_end_pct, round(run_dd, 3), pol.run_drawdown_end_pct)
    hard("quote_age_s", s.quote_age_s <= pol.max_quote_age_s, s.quote_age_s, pol.max_quote_age_s)
    hard("no_short", pol.allow_short or p.side is Side.BUY or s.symbol_exposure > 0, p.side.value, "long-only")
    stop_ok = (p.stop < p.entry) if p.side is Side.BUY else (p.stop > p.entry)
    hard("stop_side", stop_ok, p.stop, f"{'<' if p.side is Side.BUY else '>'} entry")
    day_loss_pct = max(0.0, (s.day_start_equity - s.equity) / s.day_start_equity * 100)
    hard("daily_loss_pct", day_loss_pct < pol.max_daily_loss_pct, round(day_loss_pct, 3), pol.max_daily_loss_pct)
    hard("max_positions", s.open_positions < pol.max_positions, s.open_positions, pol.max_positions)
    if s.overnight:  # a multi-day sleeve is only sized against a known book (fail closed)
        hard("book_known", _book_known(s, book), _book_known(s, book), True)
        if p.side is Side.BUY:  # and a multi-day buy against a known ATR(20): no flat-10% gap fallback
            hard("atr_known", _atr_known(p.atr), p.atr, "> 0")

    qty, binding, _ = size_position(p, s, pol, book) if stop_ok else (0, "invalid_stop", {})
    hard("qty_positive", qty > 0, qty, "> 0")

    max_loss = qty * abs(p.entry - p.stop)
    pos_pct = (s.symbol_exposure + qty * p.entry) / s.equity * 100
    risk_pct = (s.open_risk + max_loss) / s.equity * 100
    budget_pct = open_risk_budget(s, pol) / s.equity * 100
    for rule, val, lim in (
        ("position_pct", pos_pct, pol.max_position_pct),
        ("open_risk_pct", risk_pct, round(budget_pct, 6)),
    ):
        state = State.FAIL if val > lim + 1e-9 else (State.WARN if val >= pol.warn_fraction * lim else State.PASS)
        checks.append(Check(rule, state, round(val, 3), lim))
    for rule, _, cur, per_share, lim in _book_caps(p, s, book):
        val = (cur + qty * per_share) / s.equity * 100
        state = State.FAIL if val > lim + 1e-9 else (State.WARN if val >= pol.warn_fraction * lim else State.PASS)
        checks.append(Check(rule, state, round(val, 3), round(lim, 6)))

    approved = not any(c.state is State.FAIL for c in checks)
    return Verdict(approved, qty if approved else 0, binding, round(max_loss, 2) if approved else 0.0, checks)
