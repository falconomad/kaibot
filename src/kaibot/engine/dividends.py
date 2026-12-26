"""Dividends accrued at the ex-date on the live path (S78, issue #118; replaces the `MultiDayDividendsError` guard of
#117 / PR #160).

A share held over the close before the ex-date earns the dividend; Alpaca pays it later (a DIV activity on the pay
date). The ledger books it at the ex-date, to the sleeves holding the stock at that open (`ExDateDividends`, read
from Alpaca's corporate-actions endpoint, the same one the daily store uses), and writes a `div_accrual` entry:
a receivable. When the payment arrives, `match_payment` ties it to its accrual (`div_paid`) so it is not booked a
second time; cash reconciliation counts the unpaid accruals (`receivable`). A payment with no accrual (the ex-date
data missed it) is booked when it is paid, as before, so nothing is lost.

Not imported by research: the daily path books ex-dates from the daily store (engine/daily.py).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from kaibot.common.refused_actions import without_second_records

CA_PATH = "/v1/corporate-actions"
# #1538 (audit 6, E36-1): Alpaca filters `start` / `end` of GET /v1/corporate-actions on `process_date`, which for a
# cash dividend is its pay date, weeks after the ex-date (docs.alpaca.markets/reference/corporateactions-1, checked
# 17 Dec 2026). The ex-date read therefore asks from the ex-date to this many days after it and keeps the rows whose
# ex-date is the day (as official_close.DIVIDEND_AHEAD_DAYS and ingest/daily_bars.CA_FUTURE_DAYS).
PROCESS_AHEAD_DAYS = 120
MAX_PAGES = 10
# #1593 (audit 6, E46-7): an accrual still unpaid this many days after its pay date (or OVERDUE_NO_PAY_DAYS after
# its ex-date when Alpaca gave no pay date) is overdue: it leaves the receivable, so the reconciliation shows it
OVERDUE_PAY_DAYS = 10
OVERDUE_NO_PAY_DAYS = 45


@dataclass(frozen=True)
class ExDividend:
    symbol: str
    ex_date: str
    per_share: float
    pay_date: str | None = None
    special: bool = False

    @property
    def ref(self) -> str:
        return f"exdiv:{self.symbol}:{self.ex_date}:{self.per_share:g}:{int(self.special)}"


def parse_cash_dividends(payload: dict) -> list[ExDividend]:
    """Alpaca's GET /v1/corporate-actions answer -> its cash dividends (unusable rows skipped). The fields are
    read as the daily store's fetch reads them (rate per share, ex_date, payable_date, special).
    R18-ENGINE-3: without the reviewed second records of one dividend (`without_second_records`)."""
    out = []
    for r in without_second_records(((payload or {}).get("corporate_actions") or {}).get("cash_dividends") or []):
        if not isinstance(r, dict) or not r.get("symbol"):
            continue
        try:
            rate = float(r.get("rate"))
        except (TypeError, ValueError):
            continue
        ex = str(r.get("ex_date") or "")[:10]
        if not (math.isfinite(rate) and rate > 0 and len(ex) == 10):
            continue
        special = r.get("special") is True or str(r.get("special")).lower() == "true"
        out.append(ExDividend(str(r["symbol"]).upper(), ex, rate, (str(r.get("payable_date") or "")[:10] or None),
                              special))
    return list(dict.fromkeys(out))  # a payment listed under two CUSIPs counts once


class ExDateDividends:
    """`(day, symbols) -> [ExDividend]` with that ex-date, from Alpaca's market-data API (`data.get(path, params)`
    or an `AlpacaData`, whose `_d` is used). One request per call, only for the symbols held over the close."""

    def __init__(self, data) -> None:
        self.get = getattr(data, "get", None) or data._d

    def __call__(self, day: date, symbols: Sequence[str]) -> list[ExDividend]:
        syms = sorted(set(symbols))
        if not syms:
            return []
        d = str(day)
        end = str(date.fromisoformat(d) + timedelta(days=PROCESS_AHEAD_DAYS))
        rows: list[dict] = []
        token = None
        for _ in range(MAX_PAGES):
            p = {"symbols": ",".join(syms), "types": "cash_dividend", "start": d, "end": end, "limit": 1000}
            if token:
                p["page_token"] = token
            payload = self.get(CA_PATH, p) or {}
            rows += ((payload.get("corporate_actions") or {}).get("cash_dividends") or [])
            token = payload.get("next_page_token")
            if not token:
                break
        else:  # never "nothing": the caller's read fails (an event) and the next session start reads again
            raise ValueError(f"the corporate actions did not end after {MAX_PAGES} pages")
        divs = parse_cash_dividends({"corporate_actions": {"cash_dividends": rows}})
        return [x for x in divs if x.ex_date == d and x.symbol in syms]


def open_accruals(entries: Iterable) -> dict[str, dict]:
    """Accruals not yet paid, by ref, from the journal's `div_accrual` and `div_paid` entries."""
    acc: dict[str, dict] = {}
    for e in entries:
        kind, body = (e[2], e[3]) if len(e) == 4 else (e[0], e[1])
        if kind == "div_accrual":
            acc[body["ref"]] = body
        elif kind == "div_paid":
            acc.pop(body.get("ref"), None)
    return acc


def _overdue(body: dict, as_of: date) -> bool:
    try:
        if body.get("pay_date"):
            return as_of > date.fromisoformat(str(body["pay_date"])[:10]) + timedelta(days=OVERDUE_PAY_DAYS)
        return as_of > date.fromisoformat(str(body["ex_date"])[:10]) + timedelta(days=OVERDUE_NO_PAY_DAYS)
    except (KeyError, ValueError):
        return False


def overdue_accruals(entries: Iterable, as_of: date) -> list[dict]:
    """#1593 (E46-7): the open accruals still unpaid OVERDUE_PAY_DAYS after their pay date (OVERDUE_NO_PAY_DAYS
    after the ex-date without one), oldest first. They stay open: a late payment still matches them."""
    return sorted((b for b in open_accruals(entries).values() if _overdue(b, as_of)), key=lambda b: b["ex_date"])


def venue_pays(broker) -> bool:
    """R8-ENGINE-1: whether this venue pays cash dividends at all: its own property `pays_dividends`. Alpaca's paper
    account pays none; a venue without the property pays (the rule of E46-7 as it was)."""
    return getattr(broker, "pays_dividends", True) is not False


def receivable_date(broker, today: date) -> date | None:
    """`receivable`'s `as_of` at this venue. Where dividends are never paid (R8-ENGINE-1): None, so an unpaid one stays
    in the expected cash for good. It is no difference anybody could explain or heal, and every unrelated one still
    shows in full."""
    return today if venue_pays(broker) else None


def receivable(entries: Iterable, as_of: date | None = None, *, run_id=None) -> float:
    """Dividends accrued and not yet paid. With `as_of` (#1593, E46-7), an overdue accrual is no longer counted: the
    cash it stands for never came, so the reconciliation shows the difference (the owner accepts it there, which is
    its write-off) instead of hiding it for ever.

    With `run_id` (audit 6, E46-2, #1546): the term of that run's cash check: its own unpaid accruals, less what the
    venue paid since the run began (its `run` entry, which the entries must include) for accruals of other runs. An
    older run's accrual was booked into that run's cash, not this one's: unpaid, it is no difference of this run;
    paid after this run's broker baseline, it raises the broker's cash with no change in this run's ledger. An
    accrual with no run is counted as this run's (as before)."""
    if run_id is None:
        return float(sum(float(b.get("amount") or 0.0) for b in open_accruals(entries).values()
                         if as_of is None or not _overdue(b, as_of)))
    acc: dict[str, dict] = {}
    started, other_paid = False, 0.0
    for e in entries:
        kind, body = (e[2], e[3]) if len(e) == 4 else (e[0], e[1])
        if kind == "run":
            started = started or body.get("run_id") == run_id
        elif kind == "div_accrual":
            acc[body["ref"]] = body
        elif kind == "div_paid":
            a = acc.pop(body.get("ref"), None)
            if started and a is not None and a.get("run_id") not in (None, run_id):
                paid = body.get("net_amount", body.get("accrued", a.get("amount")))
                other_paid += float(paid or 0.0)
    mine = sum(float(b.get("amount") or 0.0) for b in acc.values()
               if b.get("run_id") in (None, run_id) and (as_of is None or not _overdue(b, as_of)))
    return float(mine - other_paid)


def match_payment(row: dict, accruals: dict[str, dict]) -> str | None:
    """The ref of the accrual an Alpaca DIV activity pays: same symbol, the pay date if both have one, else the
    oldest unpaid accrual of the symbol not after the payment."""
    sym, day = row.get("symbol"), str(row.get("date") or "")[:10]
    cands = sorted((b for b in accruals.values() if b.get("symbol") == sym and (not day or b["ex_date"] <= day)),
                   key=lambda b: b["ex_date"])
    exact = [b for b in cands if b.get("pay_date") and b["pay_date"] == day]
    pick = exact or [b for b in cands if not b.get("pay_date") or not day] or cands
    return pick[0]["ref"] if pick else None
