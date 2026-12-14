"""Audit 4, T-7 (#1215): cash dividends at the simulated venue.

Until now the simulated venue never paid a dividend and never had an ex-date, so a dropped or doubled dividend in the
engine could only be caught by one unit file (T-6's plant 5). `Dividends` is a mix-in over `FaultyBroker` (the DST
world's venue) that adds a fifth corporate action, `ca_dividend`, as Alpaca delivers it:

- **the ex-date.** A cash dividend of a held symbol is declared for a session (`ca_dividend`, per (symbol, session):
  a forced one, or the dice at `dividend_p`). The engine learns of it as `engine/dividends.ExDateDividends` tells it
  (`ex_dividends(today, held)`, the same shape), and accrues it at that session's open on the shares held over the
  last close (S78, #118). The venue entitles the shares it holds then.
- **the payment.** One to three sessions later (`ca_dividend_pay`), before that session's first bar, the venue credits
  its cash and posts a `DIV` activity (Alpaca's shape: `activity_type`, `id`, `date`, `symbol`, `qty`,
  `per_share_amount`, `net_amount`).
- **a different net amount.** Sometimes (`ca_dividend_net`) the net paid is not the declared amount (a withholding, a
  correction): 90% or 101% of it. The engine journals the difference (`dividend_difference`).
- **delivered twice.** Sometimes (`ca_dividend_twice`) every read of the account activities lists the `DIV` row twice
  (the same id): the engine must book it once.

The DST world (world.py) wires it: its venue is a `Dividends` (`KeptBroker`), its engine gets `ex_dividends` as
__main__ wires `ExDateDividends`, its cash checks count the dividends booked and the venue's receivable on the
engine's accruals (`Checker.venue_cash_moved`), and a share of its seeds draw dividends (`world.dividend_draw`),
held back by the switches of the open engine defects the venue found (#1395, #1307, #1394).
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd

from kaibot.engine.dividends import ExDividend

DIVIDEND = "ca_dividend"
PER_SHARE = (0.12, 0.25, 0.37, 0.5)  # dollars per share (whole cents: the paid amount is exact)
PAY_SESSIONS = (1, 2, 3)  # sessions from the ex-date to the payment
NET_FACTORS = (1.0, 1.0, 1.0, 0.9, 1.01)  # the net paid over the declared amount (mostly the same)
TWICE = (False, False, False, True)  # the DIV row listed twice in every read


class Dividends:
    """Mix-in over `FaultyBroker` (first in the bases). `dividend_p`: the chance of a dividend per (held symbol,
    session) when no scenario forces one (0: only forced ones). `sessions`: the venue's trading days ("YYYY-MM-DD"),
    to name the payment date at the ex-date as Alpaca's record does (None: weekdays)."""

    dividend_p: float = 0.0
    sessions: list[str] | None = None
    net_factors: tuple = NET_FACTORS  # the net paid over the declared amount, drawn per dividend (a forced one wins)
    twice_options: tuple = TWICE  # whether the DIV row is listed twice, drawn per dividend (a forced one wins)

    def _div_state(self) -> dict:
        st = self.__dict__.get("_div")
        if st is None:
            # day: the last session paid for; due: [(pay day, row)]; paid: the rows posted; listed twice: their ids
            st = self.__dict__["_div"] = {"day": None, "due": [], "twice": set(), "declared": {}}
        return st

    # ------------------------------------------------------------ the record
    def declared(self, symbol: str, day: str) -> ExDividend | None:
        """The dividend of `symbol` going ex on `day`, or None. The same answer whenever it is asked (the engine may
        ask before the venue's first bar of the session, or after)."""
        st = self._div_state()
        key = (symbol, day)
        if key in st["declared"]:
            return st["declared"][key]
        x = None
        if self.armed and (self._forced(DIVIDEND, symbol, day) is not None
                           or self.dice.hit(self.dividend_p, DIVIDEND, symbol, day)):
            per_share = float(self._param(DIVIDEND, PER_SHARE, symbol, day))
            k = int(self._param("ca_dividend_pay", PAY_SESSIONS, symbol, day))
            x = ExDividend(symbol, day, per_share, pay_date=self._session_after(day, k))
        st["declared"][key] = x
        return x

    def ex_dividends(self, today: date, held) -> list[ExDividend]:
        """engine/dividends.ExDateDividends' answer: the cash dividends of `held` going ex `today`."""
        day = str(today)
        return [x for s in sorted({str(h).upper() for h in held}) if (x := self.declared(s, day)) is not None]

    def _session_after(self, day: str, k: int) -> str:
        if self.sessions:
            later = [d for d in sorted(self.sessions) if d > day]
            if len(later) >= k:
                return later[k - 1]
        return str((pd.Timestamp(day) + pd.offsets.BDay(k)).date())

    # ------------------------------------------------------------ the venue
    def advance(self, t) -> None:
        bar = t if isinstance(t, datetime) else t.to_pydatetime()
        bar = bar.astimezone(UTC) if bar.tzinfo else bar.replace(tzinfo=UTC)
        day = str(pd.Timestamp(bar).tz_convert("America/New_York").date())
        st = self._div_state()
        if day != st["day"]:
            st["day"] = day
            self._pay_dividends(day)
            self._entitle(day)
        super().advance(t)

    def _entitle(self, day: str) -> None:
        """Before the session's first bar (and before its other corporate actions): the shares held over the last
        close earn the dividends going ex today."""
        st = self._div_state()
        for s in sorted(self.sim.pos):
            q = float(self.sim.pos[s].get("qty") or 0)
            if q <= 0 or s in self.merged:
                continue
            x = self.declared(s, day)
            if x is None:
                continue
            gross = round(q * x.per_share, 2)
            net = round(gross * float(self._param("ca_dividend_net", self.net_factors, s, day)), 2)
            twice = bool(self._param("ca_dividend_twice", self.twice_options, s, day))
            st["due"].append((x.pay_date, {"symbol": s, "qty": q, "per_share": x.per_share, "gross": gross,
                                           "net": net, "twice": twice, "ex_date": day}))
            self._note(DIVIDEND, f"{s} {x.per_share:g}/share on {q:g} ex {day}, paid {x.pay_date}"
                                 + (f", net {net:.2f} of {gross:.2f}" if net != gross else "")
                                 + (", listed twice" if twice else ""))

    def _pay_dividends(self, day: str) -> None:
        st = self._div_state()
        keep = []
        for pay, d in st["due"]:
            if pay > day:
                keep.append((pay, d))
                continue
            aid = f"{day}::div{len(self.sim.non_trade) + 1}"
            if self.sim.cash is not None:
                self.sim.cash += d["net"]
            self.sim.non_trade.append({"activity_type": "DIV", "id": aid, "date": day, "symbol": d["symbol"],
                                       "qty": str(d["qty"]), "per_share_amount": str(d["per_share"]),
                                       "net_amount": str(d["net"])})
            if d["twice"]:
                st["twice"].add(aid)
        st["due"] = keep

    def activities(self, after: datetime | None = None, types: tuple[str, ...] = ("FILL",)) -> list[dict]:
        rows = super().activities(after, types=types)
        twice = self._div_state()["twice"]
        if not twice:
            return rows
        out = []
        for a in rows:
            out.append(a)
            if a.get("activity_type") == "DIV" and str(a.get("id")) in twice:
                out.append(dict(a))
        return out

    def receivable(self, accrued=None) -> float:
        """The dividends entitled and not yet paid (what the engine's books carry as accrued and the venue's cash
        does not have yet), at the declared amount. `accrued`: only those of these (symbol, ex-date) pairs (the ones
        the engine journalled an accrual for; None: all)."""
        return round(sum(d["gross"] for _, d in self._div_state()["due"]
                         if accrued is None or (d["symbol"], d["ex_date"]) in accrued), 2)
