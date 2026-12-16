"""Paper fills against SimBroker's simulated fills (issue #1249, audit 4 R-10). Research only; nothing live reads it.

For each paper order of the rule (the journal's `om_intent` with its fills: client order id, session, symbol, side,
ordered and filled quantity, average fill price, the time it was sent) this compares:

- the filled share of the paper venue with SimBroker's: 1.0 without a fill model (SimBroker fills every print
  order in full), or the `FillModel`'s draw for the same order (`broker.sim.fill_key`), so a calibrated run can be
  checked order by order;
- the paper price in basis points against the order (positive: the paper fill cost more) against
  1. the open of the 15:50 ET minute, what the judged backtest fills at (the near-close 15:50 runs),
  2. the open of the minute the order was really sent in (the send-time drift R-10 measured: 24 buys of 4 Dec went
     out at 15:53:57 ET),
  3. the price SimBroker gives the same order with cost model v2 at the 15:50 open ("continuous" venue, as the
     near-close runs price it): `vs_sim_bp` is the paper's realised cost less the model's.

`session_table` sums a week's orders per session (value-weighted by the paper fill), `markdown` prints it, and
`observed_rates` gives the full / part / none shares a `FillModel` would be calibrated from. Changing the model's
parameters for a judged run is a parameter change: pre-registration amendment and a trial row first.

Data: the caller passes the orders and an `open_at(symbol, minute_utc) -> (open, volume) | None` lookup; this module
reads nothing else. Minute bars of sessions inside the hold-out are the caller's (Product's) call, as for the
tracking page. CLI: `python -m kaibot.replay.fill_compare orders.json bars.csv` (bars: symbol, ts, o, v).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from kaibot.broker.costs_v2 import CostV2, FillCtx
from kaibot.broker.sim import FillModel, _part_qty, fill_key

NY = ZoneInfo("America/New_York")
SEND_AT = time(15, 50)

OpenAt = Callable[[str, datetime], "tuple[float, float] | None"]


def _ts(x) -> datetime | None:
    if x is None or x == "":
        return None
    t = x if isinstance(x, datetime) else datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _bp(side: str, px: float | None, ref: float | None) -> float | None:
    """Basis points against the order: a buy above the reference, or a sale below it, is a cost (positive)."""
    if px is None or ref is None or not (ref > 0) or not math.isfinite(px):
        return None
    return (px / ref - 1) * 1e4 if side == "buy" else (1 - px / ref) * 1e4


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def order_rows(orders: Iterable[Mapping], open_at: OpenAt, *, fill_model: FillModel | None = None,
               cost: CostV2 | None = None, sigma: Callable[[str, str], float] | None = None,
               adv: Callable[[str, str], float] | None = None, max_ref_gap: float | None = None) -> list[dict]:
    """One row per paper order (see the module doc). `sigma(symbol, session)` and `adv(symbol, session)` feed cost
    model v2 as the runs do (point in time, the session before); without them v2 prices at its floor bucket.

    `max_ref_gap` (#1483, default None: off): a minute open further than this fraction from the order's fill price is
    not used (a split between the session and the minute file's download puts the open on another basis); each
    dropped reference is counted in the row's `ref_dropped`."""
    cost = cost or CostV2()
    out = []
    for o in orders:
        sym, side, session = str(o["symbol"]), str(o["side"]), str(o["session"])[:10]
        coid = str(o.get("coid") or o.get("client_order_id") or "")
        qty = abs(float(o.get("qty") or 0.0))
        got = abs(float(o.get("filled_qty") or 0.0))
        px = _f(o.get("avg_price")) if got > 0 else None
        sent = _ts(o.get("created"))
        at1550 = datetime.combine(datetime.fromisoformat(session).date(), SEND_AT, NY).astimezone(UTC)
        ref = open_at(sym, at1550)
        send_min = sent.replace(second=0, microsecond=0) if sent is not None else None
        sref = open_at(sym, send_min) if send_min is not None else None
        dropped = 0
        if max_ref_gap is not None and px is not None:
            if ref and ref[0] and abs(px / ref[0] - 1) > max_ref_gap:
                ref, dropped = None, dropped + 1
            if sref and sref[0] and abs(px / sref[0] - 1) > max_ref_gap:
                sref, dropped = None, dropped + 1
        o1550 = ref[0] if ref else None
        sim_price = model_bp = None
        if o1550 is not None:
            sig = sigma(sym, session) if sigma is not None else 0.0
            a = adv(sym, session) if adv is not None else math.nan
            vol = ref[1] if ref[1] and ref[1] > 0 else 1.0
            sim_price = cost.fill(side, FillCtx(o1550, qty or 1.0, sig if math.isfinite(sig) else 0.0, vol,
                                                a if math.isfinite(a) else math.nan, "continuous", raw_mid=o1550,
                                                symbol=sym)).price
            model_bp = _bp(side, sim_price, o1550)
        if fill_model is None or qty <= 0:
            sim_share = 1.0
        else:
            sim_share = _part_qty(qty, fill_model.share(fill_key(sym, session, coid, side))) / qty
        out.append({"coid": coid, "session": session, "symbol": sym, "side": side, "qty": qty, "filled_qty": got,
                    "paper_share": got / qty if qty else None, "sim_share": sim_share, "avg_price": px,
                    "send_minute": send_min.astimezone(NY).strftime("%H:%M") if send_min is not None else None,
                    "open_1550": o1550, "open_send": sref[0] if sref else None,
                    "slip_1550_bp": _bp(side, px, o1550), "slip_send_bp": _bp(side, px, sref[0] if sref else None),
                    "sim_price": sim_price, "model_bp": model_bp, "vs_sim_bp": _bp(side, px, sim_price),
                    "value": got * px if px is not None else 0.0, "ref_dropped": dropped})
    return out


def paper_orders(intents: Iterable[Mapping], fills: Iterable[Mapping]) -> list[dict]:
    """#1483: the `order_rows` input from the journal: each sent order of the rule (`om_intent`: coid, symbol, side,
    qty, session, created) with its filled quantity (capped at the order's) and the quantity-weighted price of its
    `fill` rows (coid, qty, px). An order without a positive quantity or a session is left out."""
    got: dict[str, list[float]] = {}
    for f in fills:
        c, q, p = str(f.get("coid") or ""), _f(f.get("qty")), _f(f.get("px"))
        if c and q and p is not None:
            e = got.setdefault(c, [0.0, 0.0])
            e[0] += abs(q)
            e[1] += abs(q) * p
    out = []
    for o in intents:
        q = abs(_f(o.get("qty")) or 0.0)
        c = str(o.get("coid") or "")
        if not c or q <= 0 or not o.get("session"):
            continue
        n, v = got.get(c, (0.0, 0.0))
        out.append({"coid": c, "session": str(o["session"])[:10], "symbol": str(o.get("symbol")),
                    "side": str(o.get("side")), "qty": q, "created": o.get("created"), "filled_qty": min(n, q),
                    "avg_price": v / n if n > 0 else None})
    return out


def coverage(rows: Sequence[Mapping]) -> dict:
    """#1483: how many orders a table priced: filled, with a 15:50 open, with a send-minute open, and the minute opens
    dropped as another basis (`order_rows(max_ref_gap=...)`)."""
    return {"orders": len(rows), "filled": sum(1 for r in rows if r.get("avg_price") is not None),
            "priced_1550": sum(1 for r in rows if r.get("slip_1550_bp") is not None),
            "priced_send": sum(1 for r in rows if r.get("slip_send_bp") is not None),
            "ref_dropped": sum(int(r.get("ref_dropped") or 0) for r in rows)}


def minute_opens(data_dir, wants: Iterable[tuple[str, str]], *, end) -> tuple[OpenAt, dict]:
    """#1483: an `open_at` lookup from the minute history under `data_dir`: `bars_1m/symbol=<S>/<YYYY-MM>.parquet`
    (the full history), else `bars_1550/...` (15:45-15:59 ET). `wants`: (symbol, session) pairs; only their months
    are opened, and never a month after `end`'s nor a session after `end` (the hold-out: the caller holds the read,
    for the weekly tracking page the `gate_c_tracking` opening). (lookup, {"symbols_without_minutes": [...]})."""
    import pandas as pd

    if end is None:
        raise ValueError("end is required: no minute after it is read")
    last = str(end)[:10]
    need: dict[str, set[str]] = {}
    for sym, session in wants:
        if str(session)[:10] <= last:
            need.setdefault(str(sym), set()).add(str(session)[:10])
    look: dict[tuple[str, datetime], tuple[float, float]] = {}
    missing = []
    for sym in sorted(need):
        days = need[sym]
        found = False
        for month in sorted({d[:7] for d in days}):
            f = next((Path(data_dir) / st / f"symbol={sym}" / f"{month}.parquet" for st in ("bars_1m", "bars_1550")
                      if (Path(data_dir) / st / f"symbol={sym}" / f"{month}.parquet").is_file()), None)
            if f is None:
                continue
            df = pd.read_parquet(f, columns=["ts", "o", "v"])
            ts = pd.to_datetime(df["ts"], utc=True)
            on = ts.dt.tz_convert(NY).dt.strftime("%Y-%m-%d").isin(days).to_numpy()
            for t, o, v in zip(ts[on], df["o"][on], df["v"][on], strict=True):
                if math.isfinite(float(o)) and float(o) > 0:
                    look[(sym, t.to_pydatetime())] = (float(o), float(v))
                    found = True
        if not found:
            missing.append(sym)
    return (lambda symbol, t: look.get((symbol, t.astimezone(UTC)))), {"symbols_without_minutes": missing}


def _wmean(rows: Sequence[Mapping], k: str) -> float | None:
    xs = [(r["value"], r[k]) for r in rows if r.get(k) is not None and r["value"] > 0]
    w = sum(v for v, _ in xs)
    return sum(v * x for v, x in xs) / w if w else None


def session_table(rows: Iterable[Mapping]) -> list[dict]:
    """Per session: orders, full / part / none on paper, filled share of quantity on paper and in SimBroker, and
    the value-weighted slippage (bp) against the 15:50 open, the send minute's open and SimBroker's v2 price, with
    the model's own cost, the scatter and the worst order against the 15:50 open."""
    by: dict[str, list[Mapping]] = {}
    for r in rows:
        by.setdefault(r["session"], []).append(r)
    out = []
    for s in sorted(by):
        rs = by[s]
        want = sum(r["qty"] for r in rs)
        shares = [r["paper_share"] or 0.0 for r in rs]
        priced = [r for r in rs if r["slip_1550_bp"] is not None and r["value"] > 0]
        m = _wmean(rs, "slip_1550_bp")
        scatter = None
        if priced and m is not None:
            w = sum(r["value"] for r in priced)
            scatter = math.sqrt(sum(r["value"] * (r["slip_1550_bp"] - m) ** 2 for r in priced) / w)
        out.append({"session": s, "orders": len(rs),
                    "paper_full": sum(x >= 1 - 1e-9 for x in shares),
                    "paper_part": sum(1e-9 < x < 1 - 1e-9 for x in shares),
                    "paper_none": sum(x <= 1e-9 for x in shares),
                    "paper_share": sum(r["filled_qty"] for r in rs) / want if want else None,
                    "sim_share": sum(r["sim_share"] * r["qty"] for r in rs) / want if want else None,
                    "priced": len(priced), "slip_1550_bp": m, "slip_send_bp": _wmean(rs, "slip_send_bp"),
                    "model_bp": _wmean(rs, "model_bp"), "vs_sim_bp": _wmean(rs, "vs_sim_bp"),
                    "scatter_1550_bp": scatter,
                    "worst_1550_bp": max((r["slip_1550_bp"] for r in priced), default=None)})
    return out


def observed_rates(rows: Sequence[Mapping]) -> dict:
    """The paper venue's full / part / none shares of orders: what a `FillModel`'s p_full and p_part are set from
    (after its pre-registration amendment; R-10 proposal: about 8 weeks of rows first)."""
    n = len(rows)
    if not n:
        return {"orders": 0, "p_full": None, "p_part": None, "p_none": None}
    sh = [r["paper_share"] or 0.0 for r in rows]
    full = sum(x >= 1 - 1e-9 for x in sh)
    none = sum(x <= 1e-9 for x in sh)
    return {"orders": n, "p_full": full / n, "p_part": (n - full - none) / n, "p_none": none / n}


def _x(v, fmt: str) -> str:
    return "-" if v is None else format(v, fmt)


def markdown(table: Sequence[Mapping]) -> str:
    out = ["## Paper fills against SimBroker (#1249, audit 4 R-10)", "",
           "Basis points against the order, value-weighted (positive: the paper fill cost more). The judged backtest "
           "fills at the 15:50 open plus cost model v2; the send minute is when the order really went out.", "",
           "| Session | Orders | Paper full / part / none | Filled share paper / SimBroker | bp vs 15:50 open | "
           "bp vs send-minute open | bp vs SimBroker (v2) | v2 modelled bp | Scatter / worst vs 15:50 |",
           "|---|---|---|---|---|---|---|---|---|"]
    if not table:
        return "\n".join(out + ["| - | 0 | - | - | - | - | - | - | - |"]) + "\n"
    for r in table:
        out.append(f"| {r['session']} | {r['orders']} | {r['paper_full']} / {r['paper_part']} / {r['paper_none']} | "
                   f"{_x(r['paper_share'], '.1%')} / {_x(r['sim_share'], '.1%')} | {_x(r['slip_1550_bp'], '+.1f')} | "
                   f"{_x(r['slip_send_bp'], '+.1f')} | {_x(r['vs_sim_bp'], '+.1f')} | {_x(r['model_bp'], '+.1f')} | "
                   f"{_x(r['scatter_1550_bp'], '.1f')} / {_x(r['worst_1550_bp'], '+.1f')} |")
    return "\n".join(out) + "\n"


MAX_BASIS_GAP = 0.05  # a minute open more than 5% from the session's close is on another split basis


def send_minute_prices(data, orders: Iterable[Mapping], open_at: OpenAt, *, max_gap: float = MAX_BASIS_GAP
                       ) -> tuple[np.ndarray, np.ndarray, dict]:
    """#1484 (from #1249 option A, audit 4 R-10): the price each session's near-close orders fill at in the tracking
    replay at the journalled send minute, as (sessions x symbols) arrays on `data`'s raw basis (`DailyData`), for
    `DailyData.with_1550` and the 15:50 execution of `run_daily` (scripts/tracking_report.py): the open of the
    minute the paper engine really sent them in (`om_intent.created`), and that minute's volume.

    A name the paper engine ordered that session takes its first order's send minute; every other name the session's
    median send minute (the replay may trade a name the live book did not). NaN, so the closing print, where a
    session has no paper order, a name has no minute bar there, or the open is more than `max_gap` from the session's
    raw close (another split basis, counted). Notes: {"sessions": session -> median minute "HH:MM", "orders",
    "orders_priced" (own minute priced), "basis_dropped"}."""
    orders = list(orders)
    p = np.full(data.raw_c.shape, np.nan)
    v = np.full(data.raw_c.shape, np.nan)
    by: dict[str, dict[str, datetime]] = {}
    every: dict[str, list[datetime]] = {}
    n = 0
    for o in orders:
        t, s = _ts(o.get("created")), str(o.get("session") or "")[:10]
        if t is None or not s:
            continue
        n += 1
        m = t.replace(second=0, microsecond=0)
        own = by.setdefault(s, {})
        every.setdefault(s, []).append(m)
        sym = str(o.get("symbol"))
        if sym not in own or m < own[sym]:
            own[sym] = m
    notes = {"sessions": {}, "orders": n, "orders_priced": 0, "basis_dropped": 0}
    cols = {s: j for j, s in enumerate(data.symbols)}
    for s in sorted(by):
        try:
            i = data.index_of(datetime.fromisoformat(s).date())
        except (KeyError, ValueError):
            continue
        mins = sorted(every[s])  # every order's minute, the session's median one
        med = mins[(len(mins) - 1) // 2]
        notes["sessions"][s] = med.astimezone(NY).strftime("%H:%M")
        for sym, j in cols.items():
            own = by[s].get(sym)
            got = open_at(sym, own if own is not None else med)
            if not got or not (got[0] > 0):
                continue
            c = float(data.raw_c[i, j])
            if not (math.isfinite(c) and c > 0) or abs(got[0] / c - 1) > max_gap:
                notes["basis_dropped"] += 1
                continue
            p[i, j], v[i, j] = got[0], got[1]
            if own is not None:
                notes["orders_priced"] += sum(1 for o in orders if str(o.get("session") or "")[:10] == s
                                              and str(o.get("symbol")) == sym)
    return p, v, notes


def opens_from_frame(df) -> OpenAt:
    """An `open_at` lookup from a frame of minute bars (symbol, ts, o, v)."""
    import pandas as pd

    ts = pd.to_datetime(df["ts"], utc=True)
    look = {(str(s), t.to_pydatetime()): (float(o), float(v))
            for s, t, o, v in zip(df["symbol"], ts, df["o"], df["v"], strict=True)}
    return lambda symbol, t: look.get((symbol, t.astimezone(UTC)))


def main(argv: Sequence[str] | None = None) -> int:
    import pandas as pd

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("orders", help="JSON list of paper orders (coid, session, symbol, side, qty, created, "
                                   "filled_qty, avg_price)")
    ap.add_argument("bars", help="CSV of minute bars: symbol, ts, o, v")
    a = ap.parse_args(argv)
    with open(a.orders) as f:
        orders = json.load(f)
    rows = order_rows(orders, opens_from_frame(pd.read_csv(a.bars)))
    sys.stdout.write(markdown(session_table(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
