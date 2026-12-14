"""The data snapshot a research run read (#1245, audit 4 R-6): a manifest hash of the daily store and the files
that choose its universe, so a stranger can tell whether a rerun reads the same inputs.

`store_snapshot(data_dir)` hashes, file by file (contents, streamed), every bar file of the daily store
(`<data>/daily/bars/*.parquet`), its reference and corporate-action tables when present, and the universe files of
the repository (`config/universe_history.yaml`, the S&P 500 membership tables in `src/kaibot/ingest/sp500/`) and
the store's key map (`<data>/daily/keys.csv`). The manifest is the sorted list
of `<relative path> <size> <sha256>` lines; the snapshot id is the sha256 of that text. Two runs with the same id
read byte-identical inputs. `keys` is the number of bar files (store keys), the figure audit 4 found quoted three
ways (713, 716, "726").

Standard library only. Reads, never writes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from pathlib import Path

CHUNK = 1 << 20
STORE_PARTS = ("bars", "ref_all", "actions")  # under <data>/daily
CONFIG_GLOBS = ("config/universe_history.yaml", "src/kaibot/ingest/sp500/*.csv")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def manifest(files: Iterable[tuple[str, Path]]) -> list[str]:
    """`<name> <size> <sha256>` per file, sorted by name."""
    return sorted(f"{name} {p.stat().st_size} {file_sha256(p)}" for name, p in files)


def _store_files(data_dir: Path, repo: Path) -> list[tuple[str, Path]]:
    out = []
    daily = Path(data_dir) / "daily"
    for part in STORE_PARTS:
        folder = daily / part
        if folder.is_dir():
            out += [(f"daily/{part}/{p.relative_to(folder).as_posix()}", p)
                    for p in folder.rglob("*") if p.is_file()]
    if (daily / "keys.csv").is_file():
        out.append(("daily/keys.csv", daily / "keys.csv"))
    for pattern in CONFIG_GLOBS:
        out += [(p.relative_to(repo).as_posix(), p) for p in repo.glob(pattern) if p.is_file()]
    return out


def store_snapshot(data_dir: Path | str, repo: Path | str | None = None) -> dict:
    """{"id": "sha256:<hex>", "keys": bar files, "files": files hashed, "bytes": their size}. A store that does not
    exist gives `id: None` and says so (a fixture run, or the wrong folder)."""
    from kaibot.engine.config import ROOT

    repo = Path(repo or ROOT)
    files = _store_files(Path(data_dir), repo)
    keys = sum(1 for name, _ in files if name.startswith("daily/bars/"))
    if not keys:
        return {"id": None, "keys": 0, "files": len(files), "bytes": 0,
                "note": f"no daily store under {Path(data_dir).name}/daily: nothing to hash"}
    lines = manifest(files)
    return {"id": "sha256:" + hashlib.sha256("\n".join(lines).encode()).hexdigest(), "keys": keys,
            "files": len(lines), "bytes": sum(int(x.split(" ")[1]) for x in lines)}


def text(snap: dict | None) -> str:
    """One line for a report page."""
    if not snap or not snap.get("id"):
        return "Data snapshot: not recorded" + (f" ({snap['note']})" if snap and snap.get("note") else "") + "."
    return (f"Data snapshot `{snap['id'][:19]}…` ({snap['keys']} store keys, {snap['files']} files, "
            f"{snap['bytes']:,} bytes; `kaibot.evaluation.snapshot`, #1245).")
