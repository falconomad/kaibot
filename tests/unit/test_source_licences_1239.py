"""#1239 (audit 4, D4-5): every source in config/sources.yaml states its licence: what the engine may do with it,
whether the owner and other users may see it, and where it may be stored. A new source without one fails here."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KEYS = {"terms", "engine", "owner", "others", "store"}


def sources() -> dict[str, dict]:
    doc = yaml.safe_load((ROOT / "config" / "sources.yaml").read_text())
    return {name: v for sec in doc.values() for name, v in sec.items() if isinstance(v, dict)}


def test_every_source_has_a_licence_line():
    missing = [n for n, v in sources().items() if not isinstance(v.get("licence"), dict)]
    assert missing == [], f"sources without a licence line: {missing}"


def test_each_licence_line_is_complete_and_typed():
    for name, v in sources().items():
        lic = v["licence"]
        assert set(lic) == KEYS, (name, set(lic) ^ KEYS)
        assert isinstance(lic["terms"], str) and len(lic["terms"]) > 10, name
        assert isinstance(lic["engine"], bool) and isinstance(lic["owner"], bool), name
        assert lic["others"] in (True, False, "ask"), name
        assert isinstance(lic["store"], str) and lic["store"], name


def test_personal_and_vendor_licences_are_owner_only():
    """The audit's list: Alpha Vantage, Benzinga through Alpaca, Alpaca's market data, the free plans."""
    s = sources()
    for name in ("alphavantage", "alpaca", "alpaca_daily_bars", "alpaca_news_ws", "alpaca_news_rest", "finnhub",
                 "finnhub_earnings_calendar", "massive", "tiingo", "yfinance", "databento"):
        assert s[name]["licence"]["others"] is False, name


def test_the_licence_page_names_every_owner_only_source():
    text = (ROOT / "docs" / "data" / "licences.md").read_text()
    for name, v in sources().items():
        if v["licence"]["others"] is not True:
            assert f"`{name}`" in text, name
