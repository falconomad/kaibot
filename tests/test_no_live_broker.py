"""M38 Q1 (#1916; CLAUDE.md "Paper trading only"; decision 31 section 4 guardrail 1): no live broker base URL and no
live key in the code or the configuration, whatever a profile switches off.

Alpaca's live trading host is `api.alpaca.markets` (the paper one is `paper-api.alpaca.markets`; market data is
`data.alpaca.markets`, which trades nothing). Live key ids start with `AK` and paper ones with `PK`, both 20
characters. Test files are not scanned (`*.test.*`, `test_*.py`, `tests/`): they name the live host to prove it is
refused; neither is documentation, which may describe what is refused."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNED = ("src", "config", "scripts", "migrations", "supabase", "apps/web/src", "apps/web/api", "apps/mobile/src",
           "packages", "ops", ".github", "Dockerfile", "compose.yaml")
SUFFIXES = {".py", ".ts", ".tsx", ".js", ".mjs", ".sql", ".yaml", ".yml", ".json", ".toml", ".sh", ".env", ".txt",
            ".cfg", ".ini", ""}
LIVE_HOST = re.compile(r"(?<![\w.-])" + "api" + r"\.alpaca\.markets")
LIVE_KEY = re.compile(r"(?<![A-Za-z0-9])A" + r"K[A-Z0-9]{18}(?![A-Za-z0-9])")


def is_test(f: Path) -> bool:
    return ".test." in f.name or f.name.startswith("test_") or "tests" in f.parts or "__tests__" in f.parts


def files():
    for top in SCANNED:
        p = ROOT / top
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and f.suffix in SUFFIXES and "node_modules" not in f.parts and not is_test(f) \
                        and f.stat().st_size < 2_000_000:
                    yield f


def test_the_patterns_match_what_they_should():
    host = "https://" + "api." + "alpaca.markets/v2/orders"
    assert LIVE_HOST.search(host)
    assert not LIVE_HOST.search("https://paper-" + "api.alpaca.markets/v2/orders")
    assert not LIVE_HOST.search("https://data.alpaca.markets/v2/stocks")
    assert LIVE_KEY.search("key=" + "AK" + "ABCDEFGHIJ01234567")
    assert not LIVE_KEY.search("key=" + "PK" + "ABCDEFGHIJ01234567")


def test_no_live_broker_url_or_key_in_code_or_config():
    hits = []
    for f in files():
        try:
            text = f.read_text(errors="ignore")
        except OSError:
            continue
        for rx, what in ((LIVE_HOST, "live trading host"), (LIVE_KEY, "live key id")):
            for m in rx.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                hits.append(f"{f.relative_to(ROOT)}:{line}: {what}")
    assert not hits, "\n".join(hits[:40])


def test_the_scan_reads_the_broker_and_the_engine_config():
    seen = {f.relative_to(ROOT).as_posix() for f in files()}
    assert {"src/kaibot/broker/alpaca.py", "src/kaibot/engine/config.py", "compose.yaml"} <= seen
    assert len(seen) > 300
