"""The colour under a company logo (owner, 22 Dec 2026): apps/web/scripts/logo_colors.py. The rule answers every drawn
case of logo_fixtures.json as src/lib/logotile.ts does (apps/web/src/logotile.test.ts); a run reads the image the apps
show and never loses a colour to a host that is down. No network, no Pillow (the file's own pixels are used)."""

from __future__ import annotations

import base64
import importlib.util
import json
import urllib.error
import zlib
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "apps" / "web" / "scripts"
spec = importlib.util.spec_from_file_location("logo_colors", SCRIPTS / "logo_colors.py")
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)
CASES = json.loads((SCRIPTS / "logo_fixtures.json").read_text())
OWN = "https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/AAPL.png"
FMP = "https://financialmodelingprep.com/image-stock/AAPL.png"
BLUE = {"bg": "#0052CC", "pad": 0}
OLD = {"bg": "#123456", "pad": 0, "sampled": True, "from": lc.CDN + "apple.com"}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_rule_on_every_drawn_logo(case):
    assert lc.tile(zlib.decompress(base64.b64decode(case["rgba_zlib"])), case["w"], case["h"]) == case["tile"]


def test_an_empty_image_has_no_tile():
    assert lc.tile(bytes(32 * 32 * 4), 32, 32) is None


def run(monkeypatch, answers: dict, old=None, meta=None, domain="apple.com"):
    asked = []

    def get(url):
        asked.append(url)
        if isinstance(answers.get(url), Exception):
            raise answers[url]
        return answers[url]

    monkeypatch.setattr(lc, "colours", lambda image: BLUE if image == b"blue" else _unreadable())
    entry, why = lc.sample("AAPL", {"logo": OWN} if meta is None else meta, domain, old, get=get)
    return entry, why, asked


def _unreadable():
    raise ValueError("empty image")


def test_the_first_source_that_has_a_logo_is_the_one_read(monkeypatch):
    entry, why, asked = run(monkeypatch, {lc.CDN + "apple.com": b"blue"})
    assert (entry, why) == ({**BLUE, "sampled": True, "from": lc.CDN + "apple.com"}, "") and len(asked) == 1
    gone = lc.NoLogo("HTTP 404")
    entry, _, asked = run(monkeypatch, {lc.CDN + "apple.com": gone, OWN: gone, FMP: b"blue"})
    assert entry["from"] == FMP and asked == [lc.CDN + "apple.com", OWN, FMP]
    assert run(monkeypatch, {FMP: b"blue"}, meta={"logo": None}, domain=None)[2] == [FMP]


def test_a_host_that_is_down_changes_nothing(monkeypatch):
    down = {lc.CDN + "apple.com": urllib.error.URLError("down"), OWN: b"blue"}
    entry, why, asked = run(monkeypatch, down, old=OLD)
    assert entry == OLD and "kept" in why and asked == [lc.CDN + "apple.com"] * 2
    assert run(monkeypatch, down)[0] == {"bg": None, "pad": 12, "sampled": False}


def test_our_own_logo_that_cannot_be_read_is_marked_and_no_logo_is_no_colour(monkeypatch):
    gone = lc.NoLogo("HTTP 404")
    entry, _, _ = run(monkeypatch, {lc.CDN + "apple.com": gone, OWN: b"", FMP: gone}, old=OLD)
    assert entry == {"bg": None, "pad": 12, "sampled": False, "unreadable": True}
    assert run(monkeypatch, {lc.CDN + "apple.com": gone, OWN: gone, FMP: gone}, old=OLD)[0]["sampled"] is False


def test_only_what_api_logo_would_pass_on_is_read(monkeypatch):
    class Answer:
        def __init__(self, kind, data):
            self.headers, self.data = {"content-type": kind}, data

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return None

        def read(self, n):
            return self.data[:n]

    def answer(kind, data):
        monkeypatch.setattr(lc.urllib.request, "urlopen", lambda *a, **k: Answer(kind, data))

    answer("image/png", b"x")
    assert lc.fetch(FMP) == b"x"
    big = bytes(lc.MAX_BYTES + 1)
    for kind, data in (("image/svg+xml", b"x"), ("text/html", b"x"), ("image/png", b""), ("image/png", big)):
        answer(kind, data)
        with pytest.raises(lc.NoLogo):
            lc.fetch(FMP)
