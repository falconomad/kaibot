"""One persistent HTTPS connection per host and thread (fourth audit, E-7, #1196), stdlib only.

`urllib.request.urlopen` opens a new TCP and TLS connection for every request: from Berlin to Alpaca's and
Supabase's US hosts that is most of an order's cost (measured 1.5 s an order on 9 Dec, 4.9 s on 4 Dec, with a lease
renewal and the order itself per buy). `open_url` is a drop-in for `urlopen(request, timeout=...)` that keeps one
`http.client.HTTPSConnection` per (thread, host) and reuses it while it is fresh.

The callers' semantics are unchanged: an HTTP status of 400 or more raises `urllib.error.HTTPError` (with the body
readable), and so does a redirect (urlopen would follow it; this connection does not); a connection or protocol
failure raises `urllib.error.URLError` (the connection is dropped), a timeout raises `TimeoutError`. Their own retry
rules decide what happens next, exactly as with `urlopen`; nothing is retried here. A connection idle for longer
than IDLE_S is not reused (the server may have closed it), so a request is not written into a socket the far end
already dropped after a quiet spell.

Only for plain `https://` requests without a proxy: with HTTPS_PROXY / https_proxy / ALL_PROXY set (a sandbox, a
corporate network) every request goes through `urlopen` as before, which honours the proxy.
"""

from __future__ import annotations

import contextlib
import http.client
import os
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message

IDLE_S = 20.0  # a connection idle longer than this is closed and a new one opened
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")

_local = threading.local()
_ctx: ssl.SSLContext | None = None


def _context() -> ssl.SSLContext:
    global _ctx
    if _ctx is None:
        _ctx = ssl.create_default_context()  # the same verification urlopen does
    return _ctx


def proxied() -> bool:
    return any(os.environ.get(v) for v in PROXY_VARS)


class _Response:
    """What the callers use of urlopen's answer: a context manager with `read()` and `status`."""

    def __init__(self, status: int, raw: bytes, headers) -> None:
        self.status, self._raw, self.headers = status, raw, headers

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


def _pool() -> dict:
    p = getattr(_local, "conns", None)
    if p is None:
        p = _local.conns = {}
    return p


def _drop(key) -> None:
    c = _pool().pop(key, None)
    if c is not None:
        with contextlib.suppress(Exception):  # closing a broken connection
            c[0].close()


def reused() -> int:
    """Requests this thread sent on a connection it had already used (for the tests and the log)."""
    return int(getattr(_local, "reused", 0))


def open_url(req: urllib.request.Request, timeout: float | None = None, *, connect=None):
    """`urlopen(req, timeout)` over a kept-alive connection. `connect(host, port, timeout)`: the connection factory
    (tests); default an `HTTPSConnection` with the default TLS context."""
    u = urllib.parse.urlsplit(req.full_url)
    if u.scheme != "https" or proxied():
        return urllib.request.urlopen(req, timeout=timeout)
    host, port = u.hostname or "", u.port or 443
    key = (host, port)
    pool = _pool()
    now = time.monotonic()
    have = pool.get(key)
    if have is not None and now - have[1] > IDLE_S:
        _drop(key)
        have = None
    if have is None:
        make = connect or (lambda h, p, t: http.client.HTTPSConnection(h, p, timeout=t, context=_context()))
        conn = make(host, port, timeout)
        pool[key] = [conn, now]
    else:
        conn = have[0]
        _local.reused = reused() + 1
        if timeout is not None:
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    headers = {k: v for k, v in req.header_items()}
    try:
        conn.request(req.get_method(), path, body=req.data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
    except TimeoutError as e:
        _drop(key)
        raise TimeoutError(str(e) or "timed out") from None
    except (OSError, http.client.HTTPException) as e:
        _drop(key)
        raise urllib.error.URLError(e) from None
    if r.will_close:
        _drop(key)
    else:
        pool[key][1] = time.monotonic()
    if not 200 <= r.status < 300:
        # #1196: urlopen follows a redirect, this connection does not: a 3xx (a captive portal, a moved host) is an
        # HTTPError too, never its empty body handed back as an answer (the store reads an empty answer as None, and
        # the lease reads None as "not ours")
        import io

        msg = Message()
        for k, v in r.getheaders():
            msg[k] = v
        raise urllib.error.HTTPError(req.full_url, r.status, r.reason, msg, io.BytesIO(raw))
    return _Response(r.status, raw, r.getheaders())
