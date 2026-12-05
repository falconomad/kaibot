"""#877 (M26 12.8, audit 3 D-17): no trading package imports or names Alpha Vantage's earnings data or the earnings
calendar. They are research and dashboard data (decision 20; kaibot.earnings_calendar is written for the web), never
an input of a live decision."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kaibot.engine.config import ROOT

TRADING = ("engine", "risk", "broker", "strategies", "agents", "features", "news", "replay")
FORBIDDEN_MODULES = ("kaibot.ingest.alphavantage", "kaibot.data.av_earnings", "kaibot.ingest.earnings_pit")
FORBIDDEN_NAMES = ("earnings_calendar", "alphavantage", "av_earnings")


def _files():
    for pkg in TRADING:
        yield from sorted((ROOT / "src" / "kaibot" / pkg).rglob("*.py"))


def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
            out |= {f"{node.module}.{a.name}" for a in node.names}
    return out


@pytest.mark.parametrize("path", list(_files()), ids=lambda p: str(p.relative_to(ROOT / "src")))
def test_no_trading_module_imports_or_names_the_earnings_calendar(path):
    bad = {m for m in _imports(path) if m.startswith(FORBIDDEN_MODULES)}
    assert not bad, f"{path.name} imports {sorted(bad)}"
    text = path.read_text().lower()
    named = [n for n in FORBIDDEN_NAMES if n in text]
    assert not named, f"{path.name} names {named}"


def test_the_scan_sees_every_trading_package():
    assert all((ROOT / "src" / "kaibot" / p).is_dir() for p in TRADING)
    assert sum(1 for _ in _files()) > 50
