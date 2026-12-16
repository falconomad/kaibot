"""Regime, attribution and capacity tables for scored runs (#1344, follow-up of audit 4 R-12, #1251).

Reporting only. Nothing here is read by the gate, the engine or a verdict: the tables help a reader see *where*
a scored run made or lost its active return. Nothing judged changes. The realised-cost / fill-quality report is
#1249 (R-10, `tracking.py`) and is not repeated here.

Inputs are the daily series each gate v3 re-score row was judged on, committed under
`docs/research/results/rescore_series/` and checked against the sha256 the table records (`rescore_series.read`).
Every series is cut at the table's research window, so no hold-out session reaches a table (`cut`).

1. **Regime table.** Each session is labelled by what was known at the close before it (point in time):

   - trend: SPY's prior close above (``up``) or below (``down``) the mean of its last `TREND_WINDOW` closes up to
     that prior close; fewer closes than that: ``unknown``;
   - VIX: the last VIX close before the session at or above `VIX_HIGH` (``high``) or below it (``low``); none:
     ``unknown``. The line is a fixed round number, not the window's median, so a label never depends on later data.

   Per regime and per trend x VIX cell: sessions, the run's and SPY's mean return a year, the active return a year
   (run minus SPY) with its Newey-West t, the run's maximum drawdown and the drawdown of run-over-SPY wealth, each
   on that regime's sessions chained together. A "fail" can then be read by where it failed.

2. **Attribution table.** OLS of the run's daily return on factor returns (`factor_returns`): ``market`` (SPY),
   ``size`` (IWM minus SPY) and ``sector XLK`` ... (each sector ETF minus SPY), with Newey-West errors (the
   lag rule of `mtm.nw_lag`). Because OLS residuals have mean zero, the active return a year splits exactly into
   ``(beta - 1) x market`` + ``loading x factor mean`` per factor + the intercept (alpha, unexplained).
   This is a returns-based split (the factor part of a standard tear sheet), not a holdings-based one.

3. **Capacity note.** Each trade's dollars as a share of the name's average daily dollar volume over the
   `ADV_WINDOW` sessions before the trade (point in time), at the paper pot and at 10x. Informational only:
   paper trading does not need it.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from kaibot.evaluation import mtm, rescore_series
from kaibot.evaluation.gate_v3 import mean_stats

PERIODS = mtm.PERIODS
TREND_WINDOW = 200  # sessions in SPY's moving average
VIX_HIGH = 20.0  # a VIX close at or above this is a "high" session
ADV_WINDOW = 20  # sessions in a name's average daily dollar volume
CAPACITY_SCALES = (1, 10)
CAPACITY_LINES = (0.01, 0.05, 0.1)  # shares of the average daily volume counted in the summary
CAPACITY_NOTE = ("informational only: paper trading does not need it; it says how far the same orders are from "
                 "moving the price at the paper pot and at 10x")
MIN_SESSIONS = 10


def _ts(x) -> pd.Timestamp:
    return pd.Timestamp(x).tz_localize(None).normalize() if pd.Timestamp(x).tzinfo else pd.Timestamp(x).normalize()


def _series(s: pd.Series) -> pd.Series:
    s = pd.Series(s).astype(float)
    s.index = pd.DatetimeIndex(pd.to_datetime(s.index)).tz_localize(None).normalize()
    return s.sort_index()


def cut(s, end, start=None):
    """Keep only sessions up to `end` (the research window's last day) and from `start`: no hold-out session."""
    keep = s.index <= _ts(end)
    if start is not None:
        keep &= s.index >= _ts(start)
    return s[keep]


# ---------------------------------------------------------------- 1. regimes


def regimes(index: Iterable, *, spy_close: pd.Series | None = None, spy_returns: pd.Series | None = None,
            vix: pd.Series | None = None, window: int = TREND_WINDOW) -> pd.DataFrame:
    """Labels `trend` (up/down/None) and `vix` (high/low/None) per session of `index`, from data before it."""
    idx = pd.DatetimeIndex(pd.to_datetime(list(index))).normalize()
    trend = pd.Series([None] * len(idx), index=idx, dtype=object)
    close = None
    if spy_close is not None:
        close = _series(spy_close).dropna()
    elif spy_returns is not None:
        close = (1.0 + _series(spy_returns).fillna(0.0)).cumprod()
    if close is not None and len(close):
        prev = close.shift(1)
        sma = close.rolling(window).mean().shift(1)
        lab = pd.Series(np.where(prev > sma, "up", "down"), index=close.index, dtype=object)
        lab[sma.isna() | prev.isna()] = None
        # a session missing from the close series takes the label of the last close before it
        pos = close.index.searchsorted(idx, side="left")
        for i, (t, p) in enumerate(zip(idx, pos, strict=True)):
            if p < len(close) and close.index[p] == t:
                trend.iloc[i] = lab.iloc[p]
            elif p > 0 and pd.notna(close.iloc[p - 1]):
                past = close.iloc[:p]
                if len(past) >= window:
                    trend.iloc[i] = "up" if past.iloc[-1] > past.iloc[-window:].mean() else "down"
    vol = pd.Series([None] * len(idx), index=idx, dtype=object)
    if vix is not None:
        v = _series(vix).dropna()
        pos = v.index.searchsorted(idx, side="left") - 1
        for i, p in enumerate(pos):
            if p >= 0:
                vol.iloc[i] = "high" if v.iloc[p] >= VIX_HIGH else "low"
    return pd.DataFrame({"trend": trend, "vix": vol}, index=idx)


def max_drawdown(returns) -> float:
    """Largest fall from a peak of the wealth chained from daily returns (0.25 = 25%)."""
    r = np.asarray(returns, dtype=float)
    if r.size == 0:
        return 0.0
    w = np.r_[1.0, np.cumprod(1.0 + r)]
    return float((1.0 - w / np.maximum.accumulate(w)).max())


def _relative_drawdown(net: pd.Series, spy: pd.Series) -> float:
    if len(net) == 0:
        return 0.0
    rel = np.r_[1.0, np.cumprod(1.0 + net.to_numpy()) / np.cumprod(1.0 + spy.to_numpy())]
    return float((1.0 - rel / np.maximum.accumulate(rel)).max())


def _regime_row(name: str, net: pd.Series, spy: pd.Series, total: int) -> dict:
    n = len(net)
    row: dict[str, Any] = {"regime": name, "sessions": n, "share": n / total if total else 0.0,
                           "net_annualised": None, "spy_annualised": None, "active_annualised": None,
                           "active_t": None, "max_drawdown": None, "active_drawdown": None}
    if n == 0:
        return row
    active = net - spy
    row.update(net_annualised=float(net.mean() * PERIODS), spy_annualised=float(spy.mean() * PERIODS),
               active_annualised=float(active.mean() * PERIODS), max_drawdown=max_drawdown(net),
               active_drawdown=_relative_drawdown(net, spy))
    if n >= 3 and float(active.std(ddof=1)) > 0:
        row["active_t"] = float(mean_stats(active.to_numpy())["t"])
    return row


def regime_table(net: pd.Series, spy: pd.Series, labels: pd.DataFrame) -> list[dict]:
    """One row per regime (all, trend, VIX, trend x VIX) on the sessions of `net` (= those of `spy`, `labels`)."""
    net, spy = _series(net), _series(spy)
    lab = labels.copy()
    lab.index = pd.DatetimeIndex(lab.index).normalize()
    if not (net.index.equals(spy.index) and net.index.equals(lab.index)):
        raise ValueError("net, spy and the regime labels must cover the same sessions")
    total = len(net)
    trend = lab["trend"].where(lab["trend"].notna(), "unknown")
    vix = lab["vix"].where(lab["vix"].notna(), "unknown")
    groups: list[tuple[str, np.ndarray]] = [("all", np.ones(total, dtype=bool))]
    groups += [(f"trend {t}", (trend == t).to_numpy()) for t in ("up", "down", "unknown")]
    groups += [(f"VIX {v}", (vix == v).to_numpy()) for v in ("high", "low", "unknown")]
    groups += [(f"trend {t}, VIX {v}", ((trend == t) & (vix == v)).to_numpy())
               for t in ("up", "down") for v in ("high", "low")]
    return [_regime_row(name, net[m], spy[m], total) for name, m in groups]


# ---------------------------------------------------------------- 2. attribution


def factor_returns(spy: pd.Series, *, size: pd.Series | None = None,
                   sectors: Mapping[str, pd.Series] | None = None) -> pd.DataFrame:
    """Daily factor returns: market = SPY; size = IWM - SPY; `sector <ETF>` = ETF - SPY (sessions of SPY)."""
    m = _series(spy)
    cols = {"market": m}
    if size is not None:
        cols["size"] = _series(size).reindex(m.index) - m
    for name, s in (sectors or {}).items():
        cols[f"sector {name}"] = _series(s).reindex(m.index) - m
    return pd.DataFrame(cols, index=m.index)


def attribution(net: pd.Series, factors: pd.DataFrame) -> dict:
    """Loadings of the run's daily return on `factors` (must hold `market`) and the exact split of the active
    return a year (run minus market) into (beta - 1) x market, each factor's part and the alpha."""
    if "market" not in factors.columns:
        raise ValueError("factors need a `market` column (SPY's daily return)")
    f = factors.copy()
    f.index = pd.DatetimeIndex(f.index).normalize()
    df = pd.concat([_series(net).rename("__net__"), f], axis=1, join="inner").dropna()
    names = list(f.columns)
    n, k = len(df), len(names)
    if n < max(MIN_SESSIONS, k + 3):
        raise ValueError(f"need at least {max(MIN_SESSIONS, k + 3)} sessions with every factor, have {n}")
    y = df["__net__"].to_numpy()
    x = np.column_stack([np.ones(n), df[names].to_numpy()])
    xtx_inv = np.linalg.pinv(x.T @ x)
    b = xtx_inv @ x.T @ y
    e = y - x @ b
    lag = mtm.nw_lag(n)
    v = n / (n - k - 1.0) * xtx_inv @ (n * mtm.hac_long_run(x * e[:, None], lag)) @ xtx_inv
    se = np.sqrt(np.maximum(np.diag(v), 0.0))
    tss = float(((y - y.mean()) ** 2).sum())
    means = df[names].mean().to_numpy()

    def _t(i: int) -> float:
        return float(b[i] / se[i]) if se[i] > 0 else 0.0

    loadings = [{"factor": nm, "loading": float(b[i + 1]), "se": float(se[i + 1]), "t": _t(i + 1)}
                for i, nm in enumerate(names)]
    im = names.index("market")
    split = [{"part": "market (beta - 1)", "annualised": float((b[im + 1] - 1.0) * means[im] * PERIODS)}]
    split += [{"part": nm, "annualised": float(b[i + 1] * means[i] * PERIODS)}
              for i, nm in enumerate(names) if nm != "market"]
    split.append({"part": "alpha (unexplained)", "annualised": float(b[0] * PERIODS)})
    return {"sessions": n, "lags": lag, "beta": loadings[im]["loading"], "loadings": loadings,
            "alpha_annualised": float(b[0] * PERIODS), "alpha_t": _t(0),
            "r2": 1.0 - float(e @ e) / tss if tss > 0 else 0.0,
            "active_annualised": float((y.mean() - means[im]) * PERIODS), "split": split}


# ---------------------------------------------------------------- 3. capacity


def _bars(bars: pd.DataFrame) -> pd.Series:
    b = bars.copy()
    if "date" in b.columns:
        b = b.set_index("date")
    b.index = pd.DatetimeIndex(pd.to_datetime(b.index)).tz_localize(None).normalize()
    return (b["c"].astype(float) * b["v"].astype(float)).sort_index()


def adv_before(bars: pd.DataFrame, dates: Sequence, window: int = ADV_WINDOW) -> pd.Series:
    """Mean dollar volume (close x volume) of the `window` sessions strictly before each date; NaN if fewer."""
    dv = _bars(bars)
    out = []
    for d in dates:
        p = dv.index.searchsorted(_ts(d), side="left")
        prior = dv.iloc[max(0, p - window):p].dropna()
        out.append(float(prior.mean()) if p >= window and len(prior) == window else math.nan)
    return pd.Series(out, dtype=float)


def _key(scale) -> str:
    return f"{scale}x"


def capacity(trades: pd.DataFrame, bars: Mapping[str, pd.DataFrame], *, pot: float,
             scales: Sequence[int] = CAPACITY_SCALES, window: int = ADV_WINDOW,
             lines: Sequence[float] = CAPACITY_LINES) -> dict:
    """`trades`: date, symbol, notional (dollars traded at the paper pot `pot`, either sign). Per name and in all:
    traded dollars as a share of the name's average daily dollar volume, at the pot and at each multiple."""
    t = trades.copy()
    t["date"] = pd.to_datetime(t["date"]).dt.tz_localize(None).dt.normalize() if len(t) else t["date"]
    t["adv"] = math.nan
    for sym, g in t.groupby("symbol"):
        if sym in bars:
            t.loc[g.index, "adv"] = adv_before(bars[sym], list(g["date"]), window).to_numpy()
    ok = t[t["adv"].notna() & (t["adv"] > 0)].copy()
    base = ok["notional"].abs().astype(float) / ok["adv"]
    names = []
    for sym, g in ok.groupby("symbol"):
        sh = base[g.index]
        names.append({"symbol": sym, "trades": int(len(g)),
                      "median_share": {_key(s): float(sh.median() * s) for s in scales},
                      "max_share": {_key(s): float(sh.max() * s) for s in scales}})
    names.sort(key=lambda r: (-r["max_share"][_key(scales[0])], r["symbol"]))
    summary = {"trades": int(len(t)), "without_volume": int(len(t) - len(ok)), "pot": float(pot),
               "adv_window": window, "scales": [_key(s) for s in scales],
               "above": {_key(s): {str(x): int((base * s >= x).sum()) for x in lines} for s in scales},
               "percentiles": {_key(s): ({"p50": float(np.percentile(base * s, 50)),
                                          "p95": float(np.percentile(base * s, 95)),
                                          "max": float((base * s).max())} if len(base) else None)
                               for s in scales}}
    return {"summary": summary, "names": names, "note": CAPACITY_NOTE}


# ---------------------------------------------------------------- the report for the scored runs


def _verdict(entry: Mapping) -> str | None:
    g = entry.get("gate_v3") or {}
    return g.get("verdict") if isinstance(g, Mapping) else None


def report(results_dir: Path | str, *, vix: pd.Series | None = None, spy_close: pd.Series | None = None,
           factors: pd.DataFrame | None = None, trades: Mapping[str, pd.DataFrame] | None = None,
           bars: Mapping[str, pd.DataFrame] | None = None, pot: float = 100_000.0) -> dict:
    """The three tables for every row and book of `<results_dir>/gate_v3_rescore.json` with a committed series.

    `vix`, `spy_close`, `factors` (see `factor_returns`), `trades` (by report file name) and `bars` (by symbol)
    are optional extra inputs; each is cut at the research window's end before use. Without `spy_close` the
    trend is rebuilt from the series' own SPY returns, so the window's first `TREND_WINDOW` sessions are unknown."""
    results_dir = Path(results_dir)
    js = json.loads((results_dir / "gate_v3_rescore.json").read_text())
    lo, hi = js["window"]
    folder = results_dir / rescore_series.FOLDER
    vix_c = cut(_series(vix), hi) if vix is not None else None
    close_c = cut(_series(spy_close), hi) if spy_close is not None else None
    fac_c = cut(factors, hi) if factors is not None else None
    runs, without, problems = [], [], []
    entries = [("sleeve", r, r.get("rule")) for r in js.get("rows") or []]
    entries += [("book", b, b.get("book")) for b in js.get("books") or []]
    for kind, entry, name in entries:
        label = f"{name} ({entry.get('report')})"
        if not entry.get("series"):
            without.append(label)
            continue
        try:
            df = rescore_series.read(folder, entry["series"])
        except (OSError, ValueError, KeyError) as e:
            problems.append(f"{label}: {e}")
            continue
        df.index = pd.DatetimeIndex(df.index).normalize()
        df = cut(df, hi, lo)[["net", "spy"]].dropna()
        net, spy = df["net"], df["spy"]
        lab = regimes(df.index, spy_close=close_c, spy_returns=None if close_c is not None else spy, vix=vix_c)
        run: dict[str, Any] = {"kind": kind, "rule": name, "report": entry.get("report"),
                               "label": entry.get("label"), "verdict": _verdict(entry), "sessions": len(df),
                               "first": df.index[0].date().isoformat() if len(df) else None,
                               "last": df.index[-1].date().isoformat() if len(df) else None,
                               "regimes": regime_table(net, spy, lab)}
        f = fac_c if fac_c is not None else pd.DataFrame({"market": spy})
        try:
            run["attribution"] = attribution(net, f)
        except ValueError as e:
            run["attribution"] = {"beta": None, "error": str(e)}
        t = (trades or {}).get(str(entry.get("report")))
        if t is None:
            run["capacity"] = None
        else:
            t = t[pd.to_datetime(t["date"]).dt.tz_localize(None) <= _ts(hi)]
            run["capacity"] = capacity(t, {s: cut(_bars_frame(b), hi) for s, b in (bars or {}).items()}, pot=pot)
        runs.append(run)
    return {"window": [lo, hi], "source": "gate_v3_rescore.json", "source_generated_at": js.get("generated_at"),
            "trend_window": TREND_WINDOW, "vix_high": VIX_HIGH, "vix": vix is not None,
            "spy_close": spy_close is not None,
            "factors": list(fac_c.columns) if fac_c is not None else ["market"],
            "runs": runs, "without_series": without, "problems": problems}


def _bars_frame(b: pd.DataFrame) -> pd.DataFrame:
    b = b.copy()
    if "date" in b.columns:
        b = b.set_index("date")
    b.index = pd.DatetimeIndex(pd.to_datetime(b.index)).tz_localize(None).normalize()
    return b.sort_index()


# ---------------------------------------------------------------- markdown


def _p(x, fmt: str = "{:.2%}") -> str:
    return "-" if x is None or (isinstance(x, float) and not math.isfinite(x)) else fmt.format(x)


def render(rep: Mapping) -> str:
    lo, hi = rep["window"]
    out = ["# Regime, attribution and capacity tables for scored runs (#1344)", "",
           f"Research window {lo} to {hi} (no hold-out session is read). Source: `{rep['source']}` "
           f"({rep.get('source_generated_at')}), the committed daily series of each scored row.", "",
           "Reporting only. Nothing judged changes: no gate threshold, verdict or rule reads these tables.", "",
           f"Regimes are known at the prior close: SPY above or below its {rep['trend_window']}-session mean; "
           f"VIX at or above {rep['vix_high']:g} is high. "
           + ("" if rep.get("spy_close") else "Without stored SPY closes the trend is rebuilt from the series' own "
              "SPY returns, so the first sessions of the window are `unknown`. ")
           + ("" if rep.get("vix") else "No VIX file was read: every session is VIX `unknown`."), ""]
    if not rep["runs"]:
        out += ["No scored row has a committed series yet; the queued re-score writes them (#1245).", ""]
    for r in rep["runs"]:
        out += [f"## {r['rule']} ({r['kind']}, `{r['report']}`)", "",
                f"Verdict as scored: {r.get('verdict') or '-'}. Sessions {r['sessions']} ({r['first']} to "
                f"{r['last']}).", "", "### Regime table", "",
                "| Regime | Sessions | Share | Run a year | SPY a year | Active a year | Active t | Max drawdown "
                "| Drawdown against SPY |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for g in r["regimes"]:
            out.append(f"| {g['regime']} | {g['sessions']} | {_p(g['share'], '{:.0%}')} | "
                       f"{_p(g['net_annualised'])} | {_p(g['spy_annualised'])} | {_p(g['active_annualised'])} | "
                       f"{_p(g['active_t'], '{:.2f}')} | {_p(g['max_drawdown'])} | {_p(g['active_drawdown'])} |")
        a = r["attribution"]
        out += ["", "### Attribution table", ""]
        if a.get("error"):
            out += [f"Not computed: {a['error']}.", ""]
        else:
            out += [f"Beta {a['beta']:.2f}, R2 {a['r2']:.2f}, alpha {_p(a['alpha_annualised'])} a year "
                    f"(t {a['alpha_t']:.2f}, Newey-West, {a['lags']} lags), {a['sessions']} sessions.", "",
                    "| Factor | Loading | t |", "|---|---:|---:|"]
            out += [f"| {x['factor']} | {x['loading']:.3f} | {x['t']:.2f} |" for x in a["loadings"]]
            out += ["", f"Active return a year {_p(a['active_annualised'])}, split:", "",
                    "| Part | A year |", "|---|---:|"]
            out += [f"| {x['part']} | {_p(x['annualised'])} |" for x in a["split"]]
            out.append("")
        out += ["### Capacity note", ""]
        c = r.get("capacity")
        if c is None:
            out += ["No trade list for this run was given; not computed.", ""]
        else:
            s = c["summary"]
            out += [f"{s['trades']} trades at a ${s['pot']:,.0f} pot ({s['without_volume']} without {s['adv_window']}"
                    f" sessions of volume history). Informational only: {c['note']}.", "",
                    "| Scale | Median share of ADV | 95th percentile | Max | " +
                    " | ".join(f">= {float(x):.0%}" for x in next(iter(s["above"].values()))) + " |",
                    "|---|---:|---:|---:|" + "---:|" * len(next(iter(s["above"].values())))]
            for sc in s["scales"]:
                pc = s["percentiles"][sc] or {}
                out.append(f"| {sc} | {_p(pc.get('p50'))} | {_p(pc.get('p95'))} | {_p(pc.get('max'))} | "
                           + " | ".join(str(v) for v in s["above"][sc].values()) + " |")
            out += ["", "Names by largest share at the pot (top 10):", "", "| Name | Trades | Max at 1x | Max at 10x |",
                    "|---|---:|---:|---:|"]
            for nm in c["names"][:10]:
                mx = nm["max_share"]
                out.append(f"| {nm['symbol']} | {nm['trades']} | {_p(mx.get('1x'))} | {_p(mx.get('10x'))} |")
            out.append("")
    if rep.get("without_series"):
        out += ["## Scored rows without a committed series", ""] + [f"- {x}" for x in rep["without_series"]] + [""]
    if rep.get("problems"):
        out += ["## Problems", ""] + [f"- {x}" for x in rep["problems"]] + [""]
    return "\n".join(out)
