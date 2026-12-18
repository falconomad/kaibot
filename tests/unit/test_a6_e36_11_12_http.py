"""Audit 6, E36-11 and E36-12 (#1592), and T6-11's src half (#1688).

E36-11: `common.http.get` refused a non-HTTPS URL but let urllib follow a redirect to plain HTTP, and
`HelperSession` signed in at whatever `SUPABASE_URL` the helper file named, `http://` included (and urllib follows
a 302 of a POST as a GET with the apikey and token headers). Now both refuse a non-HTTPS URL and a redirect that
leaves HTTPS, before any byte goes to it.

E36-12: `Settings.from_env` required FRED_API_KEY of every caller, though only the retired intraday path reads it.
A trimmed .env stopped the watchdog (the process that protects the positions) and the engine. Now the key is
required only when `intraday.enabled` is true in config/profiles.yaml, and never by the watchdog.

T6-11: with KAIBOT_NO_NETWORK set (the test suite exports it to child processes), the broker's `_Http` and
`common.http.get` refuse to connect (`NetworkRefused`) instead of reaching a real host."""

from __future__ import annotations

import io
import urllib.request

import pytest

from kaibot.broker import alpaca
from kaibot.common import helper_session, http, switches
from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.engine import config

# ---------------------------------------------------------------- E36-11


def _req(url="https://example.com/a"):
    return urllib.request.Request(url, method="GET")


def test_e36_11_a_redirect_to_plain_http_is_refused():
    h = http.HttpsOnlyRedirect()
    with pytest.raises(http.HttpError, match="non-HTTPS"):
        h.redirect_request(_req(), io.BytesIO(b""), 302, "Found", {}, "http://example.com/b")


def test_e36_11_a_redirect_that_stays_on_https_is_followed():
    h = http.HttpsOnlyRedirect()
    new = h.redirect_request(_req(), io.BytesIO(b""), 302, "Found", {}, "https://example.com/b")
    assert new is not None and new.full_url == "https://example.com/b"


def test_e36_11_the_default_opener_refuses_scheme_changes():
    op = http.https_opener()
    assert any(isinstance(h, http.HttpsOnlyRedirect) for h in op.handlers)
    assert not any(type(h) is urllib.request.HTTPRedirectHandler for h in op.handlers)


class _Resp(io.BytesIO):
    status = 200
    headers: dict = {}

    def __init__(self, url):
        super().__init__(b"{}")
        self._url = url

    def geturl(self):
        return self._url


def _budget():
    from test_http_certs import FakeClock

    return Budget("x", BudgetSpec(), FakeClock())


def test_e36_11_a_response_that_ended_on_plain_http_is_refused():
    with pytest.raises(http.HttpError, match="non-HTTPS"):
        http.get("https://example.com/a", source="x", attempts=1, budget=_budget(),
                 opener=lambda req, timeout: _Resp("http://example.com/b"))
    r = http.get("https://example.com/a", source="x", attempts=1, budget=_budget(),
                 opener=lambda req, timeout: _Resp("https://example.com/b"))
    assert r.body == b"{}"


def test_e36_11_the_helper_signs_in_only_over_https():
    with pytest.raises(ValueError, match="https"):
        helper_session.HelperSession("http://example.supabase.co", "sb_publishable_x", "a@example.com", "pw")
    helper_session.HelperSession("https://example.supabase.co", "sb_publishable_x", "a@example.com", "pw",
                                 opener=lambda req, timeout: None)


def test_e36_11_the_helper_refuses_a_redirect_off_https():
    h = helper_session.HttpsOnlyRedirect()
    req = urllib.request.Request("https://example.supabase.co/auth/v1/token", data=b"{}", method="POST")
    with pytest.raises(urllib.error.URLError, match="non-HTTPS"):
        h.redirect_request(req, io.BytesIO(b""), 302, "Found", {}, "http://evil.example/x")


# ---------------------------------------------------------------- E36-12

KEYS = {"ALPACA_API_KEY": "a", "ALPACA_SECRET": "b", "SUPABASE_SERVICE_KEY": "d",
        "KAIBOT_ENV_FILE": "/nonexistent/.env"}


@pytest.fixture
def env(monkeypatch):
    for k in ("FRED_API_KEY", "ALPACA_API_SECRET", "SUPABASE_SERVICE_ROLE_KEY", "ALPACA_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in KEYS.items():
        monkeypatch.setenv(k, v)
    switches.reset()
    yield monkeypatch
    switches.reset()


def test_e36_12_the_watchdog_starts_without_the_fred_key(env):
    s = config.Settings.from_env(strict_switches=False, need_fred=False)
    assert s.fred_key == ""


def test_e36_12_the_engine_starts_without_the_fred_key_while_the_intraday_path_is_off(env):
    env.setattr("kaibot.risk.profiles.intraday_enabled", lambda *a, **k: False)
    assert config.Settings.from_env().fred_key == ""


def test_e36_12_the_intraday_path_still_needs_the_fred_key(env):
    env.setattr("kaibot.risk.profiles.intraday_enabled", lambda *a, **k: True)
    with pytest.raises(SystemExit, match="FRED_API_KEY"):
        config.Settings.from_env()
    env.setenv("FRED_API_KEY", "f")
    assert config.Settings.from_env().fred_key == "f"


def test_e36_12_the_watchdog_does_not_ask_for_the_fred_key():
    import inspect

    from kaibot.engine import watchdog

    assert "need_fred=False" in inspect.getsource(watchdog.main)


def test_e36_12_the_other_keys_are_still_required(env):
    env.delenv("ALPACA_SECRET")
    with pytest.raises(SystemExit, match="ALPACA_SECRET"):
        config.Settings.from_env(need_fred=False)


# ---------------------------------------------------------------- T6-11 (src half)


def test_t6_11_the_broker_client_refuses_to_connect_with_no_network(monkeypatch):
    switches.reset()
    monkeypatch.setenv("KAIBOT_NO_NETWORK", "1")
    calls = []
    h = alpaca._Http("k", "s", opener=lambda req, timeout: calls.append(req))
    with pytest.raises(http.NetworkRefused):
        h.call("GET", "https://paper-api.alpaca.markets/v2/account")
    assert calls == []
    with pytest.raises(http.NetworkRefused):
        http.get("https://example.com/a", source="x", budget=_budget(), opener=lambda req, timeout: calls.append(req))
    assert calls == []


def test_t6_11_without_the_mark_the_client_connects(monkeypatch):
    switches.reset()
    monkeypatch.delenv("KAIBOT_NO_NETWORK", raising=False)
    calls = []

    class R(io.BytesIO):
        pass

    h = alpaca._Http("k", "s", opener=lambda req, timeout: calls.append(req) or R(b"{}"))
    assert h.call("GET", "https://paper-api.alpaca.markets/v2/account") == {}
    assert len(calls) == 1
