"""#1440: no test reaches a real Supabase project, nor Nasdaq Trader's network (#1201).

A DST run once tried an HTTPS connection to a real `*.supabase.co` host; the workspace proxy refused it (403), the
engine's code took the refusal for an outage and went on, and the test passed. Tests must never reach a real project,
and an attempt must fail the test that made it, even when the code under test catches the error. The same holds
for `*.nasdaqtrader.com` (the trade-halt feed of #1201 and the `nasdaq_listings` collector, config/sources.yaml):
tests read the fixtures in tests/fixtures/trade_halts and tests/fixtures/listings or a fake fetch, never the site.

`install()` (called from tests/conftest.py's `pytest_configure`, in every xdist worker too) wraps the two places a
connection is opened from Python's standard library, which every HTTP client in `src/kaibot` goes through
(`urllib`, `http.client`, `broker/keepalive.py`):

    socket.getaddrinfo                     a direct connection resolves the host first
    http.client.HTTPConnection.set_tunnel  through an HTTPS proxy the host is only named in the CONNECT

A blocked host raises `BlockedHost` (an `OSError`, so the code under test sees what it would see with the network
down) and is recorded; the autouse fixture in tests/conftest.py fails the test with every recorded attempt and where
it came from. There is no switch that turns the guard off.
"""

from __future__ import annotations

import http.client
import socket
import traceback

BLOCKED_SUFFIXES = (".supabase.co", ".supabase.com", ".supabase.in", ".nasdaqtrader.com")

attempts: list[str] = []
_installed = False


class BlockedHost(OSError):
    """A test tried to reach a host that tests must never reach (#1440): see BLOCKED_SUFFIXES."""


def is_blocked(host: object) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    h = host.strip().rstrip(".").lower()
    if h.startswith("[") or ":" in h.split("]")[-1]:  # "host:port" as set_tunnel may get it
        h = h.rsplit(":", 1)[0].strip("[]")
    return any(h == s[1:] or h.endswith(s) for s in BLOCKED_SUFFIXES)


def _refuse(how: str, host: object) -> None:
    stack = "".join(traceback.format_stack(limit=12)[:-2])
    attempts.append(f"{how} {host!r}\n{stack}")
    raise BlockedHost(f"#1440: a test tried to reach the blocked host {host!r} ({how}); tests use fakes and fixtures, "
                      "never the real service")


def install() -> None:
    global _installed
    if _installed:
        return
    real_getaddrinfo = socket.getaddrinfo
    real_set_tunnel = http.client.HTTPConnection.set_tunnel

    def getaddrinfo(host, *args, **kwargs):
        if is_blocked(host):
            _refuse("getaddrinfo", host)
        return real_getaddrinfo(host, *args, **kwargs)

    def set_tunnel(self, host, *args, **kwargs):
        if is_blocked(host):
            _refuse("proxy CONNECT", host)
        return real_set_tunnel(self, host, *args, **kwargs)

    socket.getaddrinfo = getaddrinfo
    http.client.HTTPConnection.set_tunnel = set_tunnel
    _installed = True


def take() -> list[str]:
    """The attempts recorded since the last call (and forget them)."""
    out = list(attempts)
    attempts.clear()
    return out
