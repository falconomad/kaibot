"""R5-ENGINE-2: a download cut in the middle is asked again, however it was cut. The answers go through the real
http.client, as on the wire. Before, `common.http.get` gave a body shorter than its Content-Length back as whole (the
night's price fetch then stopped with "HTTP 200") and let the other three kinds through as they were."""

from __future__ import annotations

import http.client
import io
import json
import ssl
import urllib.request

import pytest
from daily_helpers import FakeAlpaca, bars, run, sessions

from kaibot.common import http as web
from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.ingest import daily_bars as db

URL = "https://data.alpaca.markets/v2/x"
CUTS = {"length": None, "chunked": None, "tls": ssl.SSLEOFError(8, "EOF occurred in violation of protocol"),
        "network": OSError(50, "Network is down")}


class _Socket:
    def __init__(self, raw, error):
        self.raw, self.error = raw, error

    def makefile(self, *a, **k):
        error = self.error

        class File(io.BytesIO):
            def _end(self, got):
                if not got and error is not None:
                    raise error
                return got

            def read(self, *a):
                return self._end(super().read(*a))

            def readinto(self, b):
                return self._end(super().readinto(b))

        return File(self.raw)


def answer(body: bytes, cut: str | None = None, extra: str = "") -> http.client.HTTPResponse:
    sent = body if cut is None else body[:len(body) // 2]
    size = f"Content-Length: {len(body)}\r\n"
    if cut == "chunked":
        size = f"Transfer-Encoding: chunked\r\n\r\n{len(body):x}"
    raw = f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n{extra}{size}\r\n".encode() + sent
    r = http.client.HTTPResponse(_Socket(raw, CUTS.get(cut)))
    r.begin()
    r.url = URL
    return r


class _Clock:
    t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


def get(script, **kw):
    asked = []

    def opener(req, timeout):
        asked.append(req.full_url)
        return script.pop(0)

    return web.get(URL, source="alpaca", opener=opener, budget=Budget("alpaca", BudgetSpec(), _Clock()), **kw), asked


@pytest.mark.parametrize("cut", CUTS)
def test_a_cut_body_is_asked_again_and_given_up_after_the_same_tries(cut):
    body = json.dumps(list(range(500))).encode()
    r, asked = get([answer(body, cut), answer(body)])
    assert r.body == body and len(asked) == 2
    script = [answer(body, cut) for _ in range(5)]
    with pytest.raises(web.HttpError, match="giving up after 5 attempts") as e:
        get(script)
    assert e.value.status == 0 and script == []


def test_a_compressed_body_is_not_measured_and_an_empty_one_is_whole():
    body = b"0123456789"
    r, asked = get([answer(body, "length", "Content-Encoding: gzip\r\n")])
    assert r.body == body[:5] and len(asked) == 1  # an opener may have unpacked it: its length is another one
    assert get([answer(b"")])[0].body == b""


def test_a_certificate_that_fails_during_the_read_is_still_final():
    r = answer(b"xx")
    r.read = lambda *a: (_ for _ in ()).throw(ssl.SSLCertVerificationError("bad"))
    with pytest.raises(web.CertificateError):
        get([r])


@pytest.mark.parametrize("cut", CUTS)
def test_the_nights_price_fetch_survives_one_cut_answer(tmp_path, monkeypatch, cut):
    fake, days, n = FakeAlpaca(), sessions("2026-09-01"), [0]
    for i, s in enumerate(["SPY", "AAA", "BBB", "CCC"]):
        fake.add(s, bars(days, [50.0 + i + j * 0.1 for j in range(len(days))]))

    def opener(req, timeout=None):
        n[0] += 1
        return answer(fake(req, timeout).read(), cut if n[0] == 5 else None)

    monkeypatch.setattr(urllib.request, "urlopen", opener)
    assert run(tmp_path, "--symbols", "AAA,BBB,CCC") == 0 and n[0] > 5
    root = tmp_path / "data" / "daily"
    assert len(db.store_keys(root)) == 4 and db.manifest_path(root).exists()
