"""Regime, attribution and capacity tables for the scored runs (#1344, follow-up of audit 4 R-12).

.venv/bin/python scripts/run_tables.py                                  reads data/, writes docs/research/results
.venv/bin/python scripts/run_tables.py --data data --trades-dir data/run_trades --pot 100000

Reads `<results>/gate_v3_rescore.json` and the committed daily series it names (`rescore_series/`, each checked
against its sha256), and from `--data`: SPY, IWM and the sector ETFs of `config/universe_seed.yaml` from the daily
store (`<data>/daily`), the VIX from `<data>/inputs/fred_vixcls.json` (FRED VIXCLS), and, for the capacity note,
one trade list per run at `<trades-dir>/<report stem>.csv` (date, symbol, notional in dollars at `--pot`). Every
input is cut at the research window's end; the hold-out guard runs first. A missing input leaves its column
`unknown` or its table "not computed"; it never stops the others.

Reporting only: it runs no simulator, logs no trial and changes nothing judged. Writes <out>/run_tables.md and .json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.evaluation import holdout  # noqa: E402
from kaibot.evaluation import run_tables as rt  # noqa: E402
from kaibot.ingest.daily_store import DailyStore  # noqa: E402

RULE = "run_tables"
SIZE_ETF = "IWM"
LEAD_DAYS = 400  # calendar days of SPY closes before the window, so the 200-session mean is known on its first day


def load_vix(data: Path, end) -> pd.Series | None:
    p = data / "inputs" / "fred_vixcls.json"
    if not p.exists():
        return None
    obs = json.loads(p.read_text())
    obs = obs.get("observations", obs) if isinstance(obs, dict) else obs
    s = pd.Series({pd.Timestamp(o["date"]): float(o["value"]) for o in obs if o.get("value") not in (".", None)})
    return rt.cut(s.sort_index(), end)  # unshifted: `regimes` reads the last close before each session


def load_returns(store: DailyStore | None, key: str, start, end) -> pd.Series | None:
    if store is None or key not in set(store.keys()):
        return None
    tr = store.total_return(key, start, end)
    return pd.Series(tr["ret"].to_numpy(), index=pd.DatetimeIndex(tr["date"]), name=key).dropna()


def load_close(store: DailyStore | None, start, end) -> pd.Series | None:
    if store is None or "SPY" not in set(store.keys()):
        return None
    tr = store.total_return("SPY", start, end)
    return pd.Series(tr["index"].to_numpy(), index=pd.DatetimeIndex(tr["date"])).dropna()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--results", type=Path, default=ROOT / "docs" / "research" / "results")
    ap.add_argument("--out", type=Path, default=None, help="default: --results")
    ap.add_argument("--trades-dir", type=Path, default=None)
    ap.add_argument("--pot", type=float, default=100_000.0)
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    lo, hi = json.loads((a.results / "gate_v3_rescore.json").read_text())["window"]
    holdout.enforce(script=__file__, end=hi, rule=RULE, opening=a.open_holdout, data=a.data)

    daily = a.data / "daily"
    store = DailyStore(daily) if (daily / "bars").is_dir() else None
    start = pd.Timestamp(lo) - pd.Timedelta(days=LEAD_DAYS)
    spy = load_returns(store, "SPY", start, hi)
    factors = None
    if spy is not None:
        seed = yaml.safe_load((ROOT / "config" / "universe_seed.yaml").read_text())
        sectors = {e: r for e in seed.get("sectors", {}) if (r := load_returns(store, e, start, hi)) is not None}
        factors = rt.factor_returns(spy, size=load_returns(store, SIZE_ETF, start, hi), sectors=sectors)
        factors = factors.dropna(axis=1, how="all")

    trades, bars = {}, {}
    if a.trades_dir is not None and a.trades_dir.is_dir():
        for f in sorted(a.trades_dir.glob("*.csv")):
            trades[f"{f.stem}.json"] = pd.read_csv(f, parse_dates=["date"])
        symbols = sorted({s for t in trades.values() for s in t["symbol"].unique()})
        if store is not None:
            keys = set(store.keys())
            bars = {s: store.bars(s, start, hi) for s in symbols if s in keys}

    rep = rt.report(a.results, vix=load_vix(a.data, hi), spy_close=load_close(store, start, hi), factors=factors,
                    trades=trades, bars=bars, pot=a.pot)
    out = a.out or a.results
    out.mkdir(parents=True, exist_ok=True)
    (out / "run_tables.json").write_text(json.dumps(rep, indent=1, default=str) + "\n")
    (out / "run_tables.md").write_text(rt.render(rep))
    print(f"{len(rep['runs'])} runs, {len(rep['without_series'])} without a committed series, "
          f"{len(rep['problems'])} problems -> {out / 'run_tables.md'}")
    return 1 if rep["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
