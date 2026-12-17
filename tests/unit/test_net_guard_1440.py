"""#1440: tests never reach a real Supabase project, nor Nasdaq Trader (#1201) (tests/net_guard.py,
tests/conftest.py `_no_real_supabase`)."""

from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
import textwrap
import urllib.request
from pathlib import Path

import net_guard
import pytest

TESTS = Path(__file__).resolve().parents[1]
SRC = TESTS.parent / "src"


@pytest.mark.parametrize("host", ["abcdefgh.supabase.co", "ABC.Supabase.CO.", "x.supabase.co:443", b"x.supabase.co",
                                  "db.x.supabase.com", "x.supabase.in"])
def test_supabase_hosts_are_blocked(host):
    assert net_guard.is_blocked(host)


@pytest.mark.parametrize("host", ["www.nasdaqtrader.com", "nasdaqtrader.com", "WWW.NasdaqTrader.com.",
                                  "www.nasdaqtrader.com:443", b"www.nasdaqtrader.com"])
def test_nasdaq_trader_hosts_are_blocked(host):
    """#1201: the trade-halt feed and the nasdaq_listings collector; tests use fixtures or a fake fetch."""
    assert net_guard.is_blocked(host)


def test_the_blocked_host_error_names_no_single_service():
    with pytest.raises(net_guard.BlockedHost) as e:
        socket.getaddrinfo("www.nasdaqtrader.com", 443)
    assert "www.nasdaqtrader.com" in str(e.value) and "Supabase" not in str(e.value)
    assert any("www.nasdaqtrader.com" in a for a in net_guard.take())


def test_the_halt_feed_cannot_reach_nasdaq_trader(monkeypatch):
    """The real fetch path (no fake): refused by the guard, so the feed reads unknown and the attempt is recorded."""
    from datetime import datetime

    from kaibot.ingest import trade_halts as th

    class AnySlot:  # a budget that always has a slot, so the request itself is made (and refused by the guard)
        class clock:
            monotonic = staticmethod(lambda: 0.0)

        def reserve(self, latest=None):
            return 0.0

    monkeypatch.setattr(th, "in_window", lambda now: True)
    status = th.HaltFeed(budget=AnySlot()).read(datetime(2026, 12, 16, 15, 0, tzinfo=th.ET))
    assert not status.known
    assert any("nasdaqtrader.com" in a for a in net_guard.take())


@pytest.mark.parametrize("host", ["localhost", "LOCALHOST.", "127.0.0.1", "127.0.0.1:8080", "127.1.2.3", "::1",
                                  "[::1]:443", "0.0.0.0", "api.localhost", None, "", 443, b"localhost"])
def test_this_machine_is_allowed(host):
    assert not net_guard.is_blocked(host)


@pytest.mark.parametrize("host", ["paper-api.alpaca.markets", "data.alpaca.markets", "api.alpaca.markets",
                                  "api.anthropic.com", "www.sec.gov", "data.sec.gov", "api.stlouisfed.org",
                                  "api.gdeltproject.org", "api.github.com", "ntfy.sh", "hc-ping.com", "example.com",
                                  "supabase.co.example.com", "8.8.8.8", "10.0.0.1", "localhost.evil.example",
                                  "paper-api.alpaca.markets:443", b"api.anthropic.com"])
def test_t6_11_every_other_host_is_refused(host):
    """Audit 6, T-11 (#1688): an allow list. Not only Supabase and Nasdaq Trader: every service the code talks to,
    and any other host, is refused in the test process."""
    assert net_guard.is_blocked(host)


def test_t6_11_a_lookup_of_the_paper_account_is_refused_and_recorded():
    with pytest.raises(net_guard.BlockedHost):
        socket.getaddrinfo("paper-api.alpaca.markets", 443)
    assert any("paper-api.alpaca.markets" in a for a in net_guard.take())


def test_the_guard_is_installed_in_this_process():
    assert net_guard._installed


def test_a_direct_lookup_is_refused_and_recorded():
    with pytest.raises(net_guard.BlockedHost):
        socket.getaddrinfo("abcdefgh.supabase.co", 443)
    assert any("abcdefgh.supabase.co" in a for a in net_guard.take())  # taken here, so this test itself stays green


def test_a_request_through_a_proxy_is_refused_before_any_byte_is_sent(monkeypatch):
    """The workspace's case: HTTPS_PROXY set, so the host is only named in the CONNECT (set_tunnel)."""
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")  # nothing listens; the guard refuses before connecting
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"https": "http://127.0.0.1:9"}))
    with pytest.raises(OSError) as e:
        opener.open("https://abcdefgh.supabase.co/rest/v1/heartbeat", timeout=2)
    assert "1440" in str(e.value) or isinstance(getattr(e.value, "reason", None), net_guard.BlockedHost)
    assert any("proxy CONNECT" in a for a in net_guard.take())


def test_a_swallowed_attempt_still_fails_the_test(tmp_path):
    """Code under test that catches the error (as the engine treats an outage) does not hide it: the test fails."""
    case = tmp_path / "test_case.py"
    case.write_text(textwrap.dedent("""
        import urllib.request

        def test_swallows():
            try:
                urllib.request.urlopen("https://abcdefgh.supabase.co/rest/v1/", timeout=2)
            except OSError:
                pass  # "Supabase is down": the code goes on

        def test_clean():
            assert True
    """))
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(TESTS), str(SRC)])}
    env.pop("KAIBOT_TEST_SHARD", None)
    env.pop("KAIBOT_MAX_SKIPPED", None)
    env.pop("KAIBOT_TEST_PG_AUTO", None)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-p", "no:xdist", "-p", "no:randomly", str(case)],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=300)
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    # test_swallows' own body passes and its teardown errors; test_clean is untouched
    assert "ERROR test_case.py::test_swallows" in out and "1 error" in out, out
    assert "test_case.py::test_clean" not in out, out
    assert "abcdefgh.supabase.co" in out and "#1440" in out, out


def test_a_soak_seed_that_tries_fails(monkeypatch):
    """The soak (tests/dst/soak.py, the nightly gate the release reads) counts such a seed as failed."""
    monkeypatch.syspath_prepend(str(TESTS / "dst"))
    import soak
    import world

    class Ok:
        ok, stats = True, {}

        def report(self, tail=0):
            return "ok"

    def run_seed(seed, **kw):
        with contextlib.suppress(OSError):  # swallowed, as an outage
            socket.getaddrinfo("abcdefgh.supabase.co", 443)
        return Ok()

    monkeypatch.setattr(world, "run_seed", run_seed)
    monkeypatch.setattr(soak, "seed_mode", lambda s: "")
    seed, ok, report, _ = soak._run(3)
    assert (seed, ok) == (3, False) and "#1440" in report and "abcdefgh.supabase.co" in report
    monkeypatch.setattr(world, "run_seed", lambda seed, **kw: Ok())
    assert soak._run(5)[1] is True
