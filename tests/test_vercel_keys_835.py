"""#835 (M22 10B.2, audit 3 O-3 / O-12): the dashboard's API routes on Vercel hold no trading pair.

Alpaca paper keys cannot be scoped: a pair that reads positions can place orders. So the routes in apps/web/api/ read
the held stocks from the database and use only the data pair of the second, empty paper account (the names of
data.env), never the trading pair of the real paper run. The code half is Frontend's (apps/web/); until it is merged
the test is a strict expected failure, and it must lose the marker in the PR that makes it pass. The owner's half
(Vercel's environment, one rotation of the trading pair): docs/ops/secrets.md, "Vercel's keys"."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1] / "apps" / "web" / "api"
TRADING_NAMES = ("ALPACA_API_KEY", "ALPACA_SECRET", "ALPACA_API_SECRET")
DATA_NAMES = ("ALPACA_DATA_KEY", "ALPACA_DATA_SECRET")


def routes() -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted(API.glob("*.ts")) if not p.name.endswith(".test.ts")}


def trading_pair_reads(src: str) -> list[str]:
    """Every read of a trading-pair name: env.X, env["X"], process.env.X, a destructured { X }."""
    names = "|".join(TRADING_NAMES)
    member = rf"\benv\s*(?:\.\s*|\[\s*['\"])({names})\b"
    destructured = rf"\{{[^}}]*\b({names})\b[^}}]*\}}\s*=\s*(?:process\.)?env"
    return re.findall(f"{member}|{destructured}", src)


def test_the_check_sees_every_way_of_reading_a_name():
    for src in ('const k = env.ALPACA_API_KEY;', 'env["ALPACA_SECRET"]', "process.env.ALPACA_API_SECRET",
                "const { ALPACA_API_KEY, X } = process.env;"):
        assert trading_pair_reads(src), src
    for src in ("const k = env.ALPACA_DATA_KEY;", "// no ALPACA_API_KEY here", 'const s = "ALPACA_SECRET";'):
        assert not trading_pair_reads(src), src


def test_the_routes_are_found():
    assert {"marks.ts", "check-ticker.ts", "summary.ts"} <= set(routes())


@pytest.mark.xfail(strict=True, reason="#835 code half (Frontend, apps/web/api): the routes still read the trading "
                                       "pair and GET /v2/positions")
def test_no_api_route_reads_the_trading_pair_or_the_positions():
    bad = {}
    for name, src in routes().items():
        found = [n for pair in trading_pair_reads(src) for n in pair if n]
        if "/v2/positions" in src:
            found.append("GET /v2/positions (the held stocks come from the database)")
        if found:
            bad[name] = sorted(set(found))
    assert bad == {}, f"routes that can trade the real paper run: {bad}"
    alpaca_routes = [n for n, s in routes().items() if "alpaca.markets" in s]
    assert all(any(d in routes()[n] for d in DATA_NAMES) for n in alpaca_routes), \
        f"each Alpaca route reads the data pair ({', '.join(DATA_NAMES)}): {alpaca_routes}"
