"""A6-6 (#1516): the masked arm of the shadow pre-open review must not show who the company is."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kaibot.agents import preopen
from kaibot.agents import preopen_mask as pm
from kaibot.agents import veto_prereg as vp
from kaibot.agents.evalset import golden, mask_leak

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("symbol, headline, gone, kept", [
    ("GOOGL", "Google faces antitrust ruling; GOOGL shares fall; YouTube ad revenue", ["Google", "YouTube", "GOOGL"],
     ["antitrust"]),
    ("META", "Facebook parent META sued; Instagram and WhatsApp outage; Zuckerberg testifies",
     ["Facebook", "META", "Instagram", "WhatsApp", "Zuckerberg"], ["sued"]),
    ("AAPL", "AAPL iPhone sales slump; AAPL falls, aapl.com outage, Tim Cook comments",
     ["AAPL", "aapl", "iPhone", "Tim", "Cook"], ["outage"]),
    ("BRK.B", "BRKB slips; BRK B and BRK.B flat; Berkshire (BRK) and Buffett", ["BRKB", "BRK", "Berkshire", "Buffett"],
     ["slips"]),
    ("GOOG", "Alphabet's GOOGL and goog slip", ["Alphabet", "GOOGL", "goog"], ["slip"]),
])
def test_a6_6_brands_products_people_and_ticker_forms_are_masked(symbol, headline, gone, kept):
    t = pm.mask_text(headline, symbol, "STOCK_A", pm.names_for(symbol))
    for w in gone:
        assert f" {w} " not in f" {t} ".replace(";", " ").replace(",", " ").replace("(", " ").replace(")", " "), t
    for w in kept:
        assert w in t


def test_a6_6_former_tickers_and_names_come_from_the_reference_data():
    assert "FB" in pm.former_tickers("META")
    assert any("Facebook" in n for n in pm.names_for("META"))
    t, hit = pm.mask_hits("FB and Anthem news", "META", "STOCK_A", pm.names_for("META"))
    assert t == "STOCK_A and Anthem news" and hit


def test_a6_6_common_words_stay_readable():
    t = pm.mask_text("Target misses; analysts cut price target; Price Target lowered", "TGT", "STOCK_A",
                     pm.names_for("TGT"))
    assert t == "STOCK_A misses; analysts cut price target; Price Target lowered"
    assert pm.mask_text("now is the time; NOW falls", "NOW", "STOCK_B", pm.names_for("NOW")) == \
        "now is the time; STOCK_B falls"
    t = pm.mask_text("new visa rules; Visa sued", "V", "STOCK_C", pm.names_for("V"))
    assert t == "new visa rules; STOCK_C sued"


def test_a6_6_the_masker_records_alias_hits_and_masks_the_source():
    from datetime import date

    from kaibot.strategies.base import TargetList

    d = date(2026, 12, 18)
    tl = TargetList("trend_momentum", d, {"GOOGL": 0.5, "MSFT": 0.5}, features={"GOOGL": {}, "MSFT": {}})
    ev = {"GOOGL": [{"id": "n1", "headline": "YouTube fined", "source": "Google blog", "scope": "ticker"},
                    {"id": "n2", "headline": "GOOGL falls", "source": "wire", "scope": "ticker"}],
          "MSFT": [{"id": "n3", "headline": "Azure outage hits Google Cloud too", "source": "wire", "scope": "ticker"}]}
    m = pm.Masker()
    out = m(preopen.candidates(d, [tl], {("trend_momentum", "GOOGL"): 5, ("trend_momentum", "MSFT"): 5}, {}, ev))
    text = json.dumps([c.shown() for c in out])
    for w in ("YouTube", "Google", "GOOGL", "Azure", "MSFT"):
        assert w not in text, w
    assert m.alias_hits == {"n1": True, "n2": False, "n3": True}


def test_a6_6_leak_rate_on_the_evalset_is_recorded_and_fell():
    rows = mask_leak.runs()
    before = next(r for r in rows if r["mask_version"] == "mask-v1")
    last = rows[-1]
    assert last["mask_version"] == pm.MASK_VERSION and last["set_sha256"] == mask_leak.set_sha256()
    assert last["result"] == mask_leak.measure()  # the recorded numbers are today's
    r, b = last["result"], before["result"]
    assert r["top"]["leak_rate"] == 0.0 and b["top"]["leak_rate"] == 1.0
    assert r["other"]["leak_rate"] < b["other"]["leak_rate"]
    assert r["control"]["over_masked"] == [] and b["control"]["over_masked"]


def test_a6_6_the_evalset_groups_follow_the_alias_file():
    for it in mask_leak.load():
        if it["group"] == "control":
            assert not it["identifiers"]
        else:
            assert (it["group"] == "top") == bool(pm.aliases_for(it["symbol"])), it["symbol"]


def test_a6_6_the_fingerprint_covers_the_mask_and_the_amendment_is_written(monkeypatch):
    fp = preopen.fingerprint(vp.PINNED_MODEL)
    assert fp == vp.FROZEN_FINGERPRINT
    monkeypatch.setattr(pm, "MASK_VERSION", "mask-test")
    assert preopen.fingerprint(vp.PINNED_MODEL) != fp
    text = (ROOT / "docs" / "prereg" / "preopen_negative_news_veto.md").read_text()
    assert "## Amendment 2" in text and "mask-v2" in text and vp.FROZEN_FINGERPRINT in text


def test_a6_6_the_golden_set_was_rerun_for_mask_v2():
    last = golden.runs()[-1]
    assert last["mask_version"] == pm.MASK_VERSION and last["fingerprint"] == vp.FROZEN_FINGERPRINT
