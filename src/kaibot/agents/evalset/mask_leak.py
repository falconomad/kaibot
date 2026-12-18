"""How often the masked arm still shows who the company is (A6-6, #1516). No model call; nothing in the engine.

`mask_leak_v1.jsonl` holds hand-written headlines about real companies, each with the words in it that name the
company (`identifiers`: issuer name, tickers, brands, products, people) and words that must stay readable
(`keep`). Groups:
- `top`: companies with an entry in `agents/preopen_aliases.yaml`;
- `other`: companies without one (issuer name, ticker and reference data only), the honest estimate for the rest of
  the universe;
- `control`: no identifier, only ordinary words that are also a company's name or ticker ("price target", "visa",
  "now"), which must survive (over-masking).

A headline leaks when any identifier survives masking as a whole word (case-sensitive). The same author wrote the
alias file and this set, so the `top` rate after the change is an upper bound on how well the list covers its own
names, not an independent test; `other` is the part that the list does not cover.

    python -m kaibot.agents.evalset.mask_leak            # prints the leak rates of the current mask
    python -m kaibot.agents.evalset.mask_leak --record   # ... and appends them to mask_leak_runs.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

from kaibot.agents import preopen_mask

HERE = Path(__file__).resolve().parent
SET = HERE / "mask_leak_v1.jsonl"
RUNS = HERE / "mask_leak_runs.jsonl"
GROUPS = ("top", "other", "control")


def load(path: Path = SET) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def set_sha256(path: Path = SET) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _present(word: str, text: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(word)}(?![\w])", text) is not None


def current_mask(text: str, symbol: str) -> str:
    return preopen_mask.mask_text(text, symbol, "STOCK_A", preopen_mask.names_for(symbol))


def measure(mask: Callable[[str, str], str] = current_mask, items: list[dict] | None = None) -> dict:
    """Per group: headlines, leaked headlines, leak rate, the identifiers that survived, over-masked controls."""
    items = load() if items is None else items
    out: dict = {}
    for g in GROUPS:
        rows = [it for it in items if it["group"] == g]
        leaked, survived, over = 0, [], []
        for it in rows:
            masked = mask(it["headline"], it["symbol"])
            left = [w for w in it["identifiers"] if _present(w, masked)]
            if left:
                leaked += 1
                survived += [f"{it['symbol']}:{w}" for w in left]
            lost = [w for w in it.get("keep") or [] if not _present(w, masked)]
            over += [f"{it['symbol']}:{w}" for w in lost]
        n_id = sum(1 for it in rows if it["identifiers"])
        out[g] = {"n": len(rows), "leaked": leaked,
                  "leak_rate": round(leaked / n_id, 3) if n_id else None,
                  "survived": survived, "over_masked": over}
    return out


def record_row(result: dict, mask_version: str = preopen_mask.MASK_VERSION) -> dict:
    return {"mask_version": mask_version, "set_sha256": set_sha256(), "result": result}


def runs(path: Path = RUNS) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", action="store_true", help="append the result to mask_leak_runs.jsonl")
    a = ap.parse_args(argv)
    row = record_row(measure())
    json.dump(row, sys.stdout, indent=1)
    print()
    if a.record:
        with RUNS.open("a") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
