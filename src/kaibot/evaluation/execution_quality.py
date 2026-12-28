"""How well the paper orders were executed (engine audit A2 E2, A6 section 5): one record per order from the engine's
journal, and the summary of a run. Pure: the caller passes the journal's bodies; nothing is read, sent or decided here.

What each number is, and which entry it comes from:

- decision time: `md_decision.decided_at` of the decision the order's session acted on; its duration: `took_s`. The
  sizing of the send: `md_send.planned_at`, `took_s`, and `px`, the price each name was sized at;
- send and answer time: `sent` and `answered` of the first `om_state` after the submit (an older journal has neither:
  the intent's `created` is then the send time and there is no latency);
- fills: the `fill` entries (the venue's own times and prices);
- expected price: for a buy the ask the pre-send check read (`om_intent.meta.presend`, `expected_from` "quote"). A
  sale never waits for a quote, so its bid is the one the same pass read for its buys, usually a few seconds AFTER
  the sale (`md_sale_quotes`, "quote_after"); one stamped more than `QUOTE_AFTER_MAX_S` after the send, or 300 s
  before it, is not used. With neither, the price it was sized at ("close"): that is a day's move, not execution,
  so it has no `shortfall_bps`, only `close_bps`.

Basis points are against the order: positive means the fill cost more than expected. `mid_bps` is the same against the
middle of that quote. An order filled for more than it asked (a split between the two) gets no basis points: its price
and its quote are not on the same shares. No account id, venue order id or key is in a record; `reject_reason` is the
venue's own text, so the summary and its line leave it out."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime

QUOTE_AFTER_MAX_S = 60.0  # a sold name's quote stamped later than this after the sale's send says nothing about it
QUOTE_BEFORE_MAX_S = 300.0  # nor one from longer before it
SLOWEST_UNDER = 20  # with fewer measured values than this the 95th percentile is only the largest, and is called that


def _f(x) -> float | None:
    try:
        v = float(x)
    except (OverflowError, TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _pos(x) -> float | None:
    v = _f(x)
    return v if v is not None and v > 0 else None


def _map(x) -> Mapping:
    """`x` when it is a mapping, else an empty one (a damaged entry)."""
    return x if isinstance(x, Mapping) else {}


def _t(x) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _secs(a, b) -> float | None:
    a, b = _t(a), _t(b)
    return None if a is None or b is None else round((b - a).total_seconds(), 3)


def _bps(side: str, px: float | None, ref: float | None) -> float | None:
    if px is None or ref is None:
        return None
    return ((px / ref - 1) if side == "buy" else (1 - px / ref)) * 1e4


def order_records(intents: Iterable[Mapping], states: Iterable[Mapping], fills: Iterable[Mapping],
                  sends: Iterable[Mapping] = (), decisions: Iterable[Mapping] = (),
                  sale_quotes: Iterable[Mapping] = ()) -> list[dict]:
    """One record per order (protective stops left out), in the order they were made (see the module's text). The
    arguments are one rule's bodies of `om_intent`, `om_state`, `fill`, `md_send`, `md_decision`, `md_sale_quotes`."""
    timed: dict[str, Mapping] = {}
    last: dict[str, Mapping] = {}
    for s in states:
        c = str(s.get("coid"))
        last[c] = s
        if s.get("sent") and c not in timed:
            timed[c] = s
    got: dict[str, list[tuple[float, float, str | None]]] = {}
    for f in fills:
        q, p = _pos(f.get("qty")), _pos(f.get("px"))
        if q is not None and p is not None:
            got.setdefault(str(f.get("coid")), []).append((q, p, f.get("ts")))
    send = {str(b.get("session")): b for b in sends}
    after: dict[tuple[str, str], Sequence] = {}  # (session, symbol) -> [bid, ask, its time]: the first one counts
    for b in sale_quotes:
        for s, q in _map(b.get("sale_quotes")).items():
            if isinstance(q, list | tuple) and len(q) == 3:
                after.setdefault((str(b.get("session")), str(s)), q)
    made = sorted((b for b in decisions if b.get("target") is not None), key=lambda b: str(b.get("fill_session")))
    out = []
    for o in intents:
        want = _pos(o.get("qty"))
        if not o.get("coid") or want is None or o.get("purpose") == "stop":
            continue
        coid, side, sym, session = str(o["coid"]), str(o.get("side")), str(o.get("symbol")), str(o.get("session"))
        parts = got.get(coid, [])
        have = sum(q for q, _, _ in parts)
        avg = sum(q * p for q, p, _ in parts) / have if have else None
        times = sorted(t for t in (_t(ts) for *_, ts in parts) if t is not None)
        tm, end = timed.get(coid, {}), last.get(coid, {})
        sent = tm.get("sent") or o.get("created")
        quote = _map(_map(_map(_map(o.get("meta")).get("presend")).get("checks")).get("quote"))
        bid, ask, basis = _pos(quote.get("bid")), _pos(quote.get("ask")), "quote"
        if side == "sell" and bid is None and ask is None and (q := after.get((session, sym))) \
                and (late := _secs(sent, q[2])) is not None and -QUOTE_BEFORE_MAX_S <= late <= QUOTE_AFTER_MAX_S:
            bid, ask, basis = _pos(q[0]), _pos(q[1]), "quote_after"
        close = _pos(_map(send.get(session, {}).get("px")).get(sym)) or _pos(quote.get("close"))
        touch = ask if side == "buy" else bid
        mid = (bid + ask) / 2 if bid is not None and ask is not None and bid <= ask else None
        priced = avg if have <= want + 1e-9 else None  # more than asked: a split between, another share basis
        dec = next((b for b in reversed(made) if str(b.get("fill_session")) <= session), {})
        out.append({
            "coid": coid, "session": session, "symbol": sym, "side": side, "purpose": o.get("purpose"),
            "decided_at": dec.get("decided_at"), "planned_at": send.get(session, {}).get("planned_at"),
            "sent": sent, "answered": tm.get("answered"), "submit_s": _secs(tm.get("sent"), tm.get("answered")),
            "first_fill": times[0].isoformat().replace("+00:00", "Z") if times else None,
            "last_fill": times[-1].isoformat().replace("+00:00", "Z") if times else None,
            "fill_s": _secs(sent, times[0].isoformat()) if times else None,
            "bid": bid, "ask": ask, "close": close, "expected_px": touch or close,
            "expected_from": basis if touch else "close" if close else None,
            "qty": want, "filled_qty": have, "avg_px": avg, "state": end.get("state"),
            "reject_reason": str(end.get("reason") or "")[:160] if end.get("state") == "rejected" else None,
            "shortfall_bps": _bps(side, priced, touch), "mid_bps": _bps(side, priced, mid),
            "close_bps": _bps(side, priced, close)})
    return out


def _spread(xs: Iterable[float | None]) -> dict:
    """{"n", "median", "p95"}; the 95th percentile is the nearest rank, a value that was measured (under 20 values that
    is the largest: `line` then says "slowest")."""
    v = sorted(x for x in xs if x is not None)
    if not v:
        return {"n": 0, "median": None, "p95": None}
    m = len(v) // 2
    return {"n": len(v), "median": v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2,
            "p95": v[math.ceil(0.95 * len(v)) - 1]}


def summarise(records: Sequence[Mapping], sends: Iterable[Mapping] = (), decisions: Iterable[Mapping] = ()) -> dict:
    """The run's execution: the shares of the orders filled in full, in part and refused, the filled share of the
    quantity, the latencies and durations (seconds), and by side the average basis points weighted by the filled
    value (None: nothing measured)."""
    n = len(records)

    def share(k: int) -> float | None:
        return k / n if n else None

    def mean(key: str, side: str) -> float | None:
        xs = [(r["filled_qty"] * r["avg_px"], r[key]) for r in records if r["side"] == side and r[key] is not None]
        w = sum(v for v, _ in xs)
        return sum(v * x for v, x in xs) / w if w else None

    want = sum(r["qty"] for r in records)
    sides = ("buy", "sell")
    return {
        "orders": n,
        "fill_rate": share(sum(r["filled_qty"] >= r["qty"] - 1e-9 for r in records)),
        "partial_rate": share(sum(0 < r["filled_qty"] < r["qty"] - 1e-9 for r in records)),
        "reject_rate": share(sum(r["state"] == "rejected" for r in records)),
        "filled_share": sum(min(r["filled_qty"], r["qty"]) for r in records) / want if want else None,
        "submit_s": _spread(r["submit_s"] for r in records), "fill_s": _spread(r["fill_s"] for r in records),
        "decision_s": _spread(_f(b.get("took_s")) for b in decisions), "plan_s": _spread(_f(b.get("took_s"))
                                                                                         for b in sends),
        "priced": {s: sum(r["side"] == s and r["shortfall_bps"] is not None for r in records) for s in sides},
        "shortfall_bps": {s: mean("shortfall_bps", s) for s in sides},
        "mid_bps": {s: mean("mid_bps", s) for s in sides}, "close_bps": {s: mean("close_bps", s) for s in sides}}


def line(s: Mapping) -> str:
    """The summary in one line (the weekly tracking page)."""
    if not s.get("orders"):
        return "Execution of the whole record: no order yet."

    def x(v, fmt: str) -> str:
        return "-" if v is None else format(v, fmt)

    def lat(d: Mapping) -> str:
        word = "slowest" if d["n"] < SLOWEST_UNDER else "95th percentile"
        return f"median {x(d['median'], '.2f')} s, {word} {x(d['p95'], '.2f')} s (n {d['n']})"

    sf, md, n = s["shortfall_bps"], s["mid_bps"], s["priced"]
    return (f"Execution of the whole record, {s['orders']} orders: filled in full {s['fill_rate']:.1%}, in part "
            f"{s['partial_rate']:.1%}, refused {s['reject_rate']:.1%}; from send to answer "
            f"{lat(s['submit_s'])}, from send to first fill {lat(s['fill_s'])}, of a decision {lat(s['decision_s'])}, "
            f"of the sizing {lat(s['plan_s'])}; shortfall against the quoted ask or bid: buys "
            f"{x(sf['buy'], '+.1f')} bp (n {n['buy']}), sales {x(sf['sell'], '+.1f')} bp (n {n['sell']}, quote read "
            f"just after the sale); against the middle: {x(md['buy'], '+.1f')} / {x(md['sell'], '+.1f')} bp.")
