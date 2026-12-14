"""The daily series each gate v3 re-score row was judged on, committed beside the table (#1245, audit 4 R-6).

The re-score (`scripts/gate_v3_rescore.py`) reads report files and daily CSVs that live only on the research Mac,
so a stranger can verify the table's arithmetic but not its inputs. This module writes, for every scored sleeve row
and book row, the series the gate actually read, on the research window (plus the one session before it, whose
close exposure is the sleeve's starting exposure, amendment 1): `net`, `spy`, `exposure`, `costs`,
`exposure_intraday`. Hold-out sessions are never written. The Treasury-bill rate the sleeves were judged with goes in
one more file (`rates`). Each file is a gzip'd CSV named after the sha256 of its uncompressed text, and that hash
is in the row's `series` entry of `gate_v3_rescore.json`, so the series id of a row is its content hash.

`check(results_dir)` then re-derives, from the committed files alone, the numbers that depend only on the series:
S1 and S2 for a sleeve (the active return against its benchmark, its bootstrap interval, the cost multiples) and
B1 to B3 for a book (with the N the row printed for B2's chance test). CI runs it on the table on main
(`tests/unit/test_rescore_series_1245.py`). S3 (the control's p-value, stored in the report), S4's N (the trial
registry), S5 and S6 (other runs) are inputs the table prints, not re-derived here.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation.gate_v2 import _clean

FOLDER = "rescore_series"
COLUMNS = ("net", "spy", "exposure", "costs", "exposure_intraday")
RATE_LEAD_DAYS = 40  # the bill rate before the window's first session (mtm.tbill_daily reads the last one before t)


def _series(x) -> pd.Series | None:
    if x is None:
        return None
    s = pd.Series(x).astype(float)
    s.index = pd.DatetimeIndex(pd.to_datetime(s.index)).tz_localize(None).normalize()
    return s.sort_index()


def frame(gate: g3.GateV3, acc: g3.Account) -> pd.DataFrame:
    """The account's series on the research window and the session before it (never a hold-out session)."""
    lo, hi = gate.window
    cols = {c: _series(v) for c, v in zip(COLUMNS, (acc.net, acc.spy, acc.exposure, acc.costs,
                                                     acc.intraday_exposure), strict=True)}
    cols = {c: s for c, s in cols.items() if s is not None}
    before = [s.index[s.index < lo][-1] for c, s in cols.items() if c in ("net", "exposure") and (s.index < lo).any()]
    start = max(before) if before else lo
    df = pd.DataFrame({c: s[(s.index >= start) & (s.index <= hi)] for c, s in cols.items()})
    df.index.name = "date"
    return df.sort_index()


def _text(df: pd.DataFrame) -> bytes:
    out = df.copy()
    out.index = out.index.strftime("%Y-%m-%d")
    return out.to_csv(lineterminator="\n").encode()


def write(df: pd.DataFrame, folder: Path) -> dict:
    """Write one series file; returns its entry {"file", "sha256", "rows", "first", "last"}."""
    raw = _text(df)
    sha = hashlib.sha256(raw).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{sha[:16]}.csv.gz"
    (folder / name).write_bytes(gzip.compress(raw, mtime=0))
    return {"file": name, "sha256": sha, "rows": int(len(df)),
            "first": None if df.empty else df.index[0].date().isoformat(),
            "last": None if df.empty else df.index[-1].date().isoformat()}


def read(folder: Path, entry: Mapping) -> pd.DataFrame:
    """A committed series, its content checked against the hash the table records."""
    raw = gzip.decompress((Path(folder) / str(entry["file"])).read_bytes())
    if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
        raise ValueError(f"{entry['file']}: content does not match the sha256 in gate_v3_rescore.json")
    df = pd.read_csv(io.BytesIO(raw), parse_dates=["date"]).set_index("date")
    return df


def rates_frame(gate: g3.GateV3, rate: pd.Series | None) -> pd.DataFrame | None:
    """The bill rate (FRED DTB3, percent) from RATE_LEAD_DAYS before the window to its end."""
    if rate is None:
        return None
    s = _series(rate)
    lo, hi = gate.window
    s = s[(s.index >= lo - pd.Timedelta(days=RATE_LEAD_DAYS)) & (s.index <= hi)]
    return pd.DataFrame({"rate": s}).rename_axis("date")


def prune(folder: Path, keep: set[str]) -> list[str]:
    """Delete the series files no row refers to any more (an older re-score's)."""
    gone = []
    for f in sorted(Path(folder).glob("*.csv.gz")) if Path(folder).is_dir() else []:
        if f.name not in keep:
            f.unlink()
            gone.append(f.name)
    return gone


def _col(df: pd.DataFrame, c: str) -> pd.Series | None:
    return df[c].dropna() if c in df.columns and df[c].notna().any() else None


def account(df: pd.DataFrame, universe: str = "point_in_time", intraday_fills: bool = False) -> g3.Account:
    return g3.Account(df["net"].dropna(), df["spy"].dropna(), _col(df, "exposure"), _col(df, "costs"), None,
                      universe, intraday_exposure=_col(df, "exposure_intraday"), intraday_fills=intraday_fills)


def rederive_sleeve(gate: g3.GateV3, df: pd.DataFrame, kind: str, rate: pd.Series | None = None) -> dict:
    """S1 and S2 numbers from the committed series alone (the gate's own functions)."""
    a = g3.active_return(gate, kind, account(df), rate)
    return {"s1": g3.s1(gate, a["active"])["numbers"], "s2": g3.s2(gate, a["active"], a["costs"])["numbers"]}


def rederive_book(gate: g3.GateV3, df: pd.DataFrame, configurations: int | None) -> dict:
    """B1, B2 and B3 numbers from the committed series alone, with the N the row printed."""
    marks = g3._book_1_to_3(gate, account(df), configurations)
    return {k: m["numbers"] for k, m in marks.items()}


def _plain(x: Any) -> Any:
    return json.loads(json.dumps(_clean(x), default=str))


def differences(committed: Any, new: Any, path: str = "", rel: float = 1e-9) -> list[str]:
    """Where two JSON-ready values differ (numbers within `rel`)."""
    if isinstance(committed, dict) and isinstance(new, dict):
        out = []
        for k in sorted(set(committed) | set(new)):
            out += differences(committed.get(k), new.get(k), f"{path}.{k}", rel)
        return out
    if isinstance(committed, list) and isinstance(new, list) and len(committed) == len(new):
        return [d for i, (a, b) in enumerate(zip(committed, new, strict=True))
                for d in differences(a, b, f"{path}[{i}]", rel)]
    if isinstance(committed, int | float) and isinstance(new, int | float) and not isinstance(committed, bool) \
            and not isinstance(new, bool):
        if math.isclose(float(committed), float(new), rel_tol=rel, abs_tol=1e-12):
            return []
    elif committed == new:
        return []
    return [f"{path}: table {committed!r}, re-derived {new!r}"]


def check(results_dir: Path | str, root: Path | str | None = None) -> dict:
    """Re-derive every row of `<results_dir>/gate_v3_rescore.json` that names a committed series. Returns
    {"checked": n, "rows": n with a series, "problems": [...]}. A table scored under another gate hash than the
    one in `root` is checked under its own (it is the table's arithmetic that is verified, not today's gate)."""
    results_dir = Path(results_dir)
    js = json.loads((results_dir / "gate_v3_rescore.json").read_text())
    gate = g3.GateV3.load(root)
    folder = results_dir / FOLDER
    problems: list[str] = []
    if js.get("gate_sha") != gate.sha:
        return {"checked": 0, "rows": 0, "problems": [], "skipped": "the table is scored on another gate hash"}
    rate = None
    if js.get("series_rates"):
        try:
            rate = read(folder, js["series_rates"])["rate"]
        except (OSError, ValueError) as e:
            problems.append(f"rates: {e}")
    checked = with_series = 0
    for r in js.get("rows") or []:
        if not r.get("series"):
            continue
        with_series += 1
        name = f"{r.get('rule')} ({r.get('report')})"
        try:
            df = read(folder, r["series"])
            kind = ((r.get("gate_v3") or {}).get("statistics") or {}).get("kind") or "selection"
            new = rederive_sleeve(gate, df, kind, rate if (r.get("gate_v3") or {}).get("statistics", {}).get(
                "cash", "").startswith("Treasury") else None)
        except (OSError, ValueError, KeyError) as e:
            problems.append(f"{name}: {e}")
            continue
        marks = (r.get("gate_v3") or {}).get("marks") or {}
        for k in ("s1", "s2"):
            problems += [f"{name} {k}{d}" for d in differences((marks.get(k) or {}).get("numbers"), _plain(new[k]))]
        checked += 1
    for b in js.get("books") or []:
        if not b.get("series"):
            continue
        with_series += 1
        name = f"{b.get('book')} ({b.get('report')})"
        try:
            df = read(folder, b["series"])
            n = ((b.get("gate_v3") or {}).get("book_configurations") or {}).get("configurations")
            new = rederive_book(gate, df, n)
        except (OSError, ValueError, KeyError) as e:
            problems.append(f"{name}: {e}")
            continue
        marks = (b.get("gate_v3") or {}).get("marks") or {}
        for k in ("b1", "b2", "b3"):
            problems += [f"{name} {k}{d}" for d in differences((marks.get(k) or {}).get("numbers"), _plain(new[k]))]
        checked += 1
    return {"checked": checked, "rows": with_series, "problems": problems}
