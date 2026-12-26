"""Budgeted, bounded HTTPS GETs for ingestion (stdlib urllib only).

Every call: acquires the source's budget (common.ratelimit), refuses non-HTTPS URLs, has a timeout, reads at
most `max_bytes` (streamed in chunks, so a hostile or broken server cannot exhaust memory), and retries 429 /
5xx / network errors (R5-ENGINE-2: a body cut in the middle too) with capped exponential backoff. A 429 also holds
every other caller of the same source (`Budget.backoff`), honouring Retry-After up to 60 s. Treat the returned
body as untrusted.

Certificates: python.org's macOS Python ships without root certificates, so urllib's default context fails every
request with CERTIFICATE_VERIFY_FAILED. The default opener therefore verifies against certifi's bundle when certifi
is installed and SSL_CERT_FILE / SSL_CERT_DIR are not set (an explicit setting, as scripts/run_engine.sh exports, is
left to the default context exactly as before). Verification is never turned off. A failed verification is
permanent, so it raises `CertificateError` at once instead of being retried.

Audit 6, E36-11 (#1592): a redirect that leaves HTTPS is refused before it is followed (`HttpsOnlyRedirect`, in
the default opener), and a response whose final URL is not HTTPS is refused (any opener). T6-11 (#1688): with
KAIBOT_NO_NETWORK set (the test suite marks its child processes so) no request is made (`NetworkRefused`).
"""

from __future__ import annotations

import email.utils
import functools
import http.client
import json
import logging
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime

from kaibot.common.ratelimit import Budget, get_budget

log = logging.getLogger(__name__)
DEFAULT_MAX_BYTES = 16 * 1024 * 1024
_CHUNK = 64 * 1024
_URLOPEN = urllib.request.urlopen  # the real one: only it is given the certifi context (see _default_open)


CERT_HINT = ("the server's certificate could not be verified (missing root certificates). On macOS with "
             "python.org's Python run \"Install Certificates.command\" (in /Applications/Python 3.x/), or install "
             "certifi (pip install certifi) and run again")


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str, detail: str = ""):
        super().__init__(f"HTTP {status} for {_redact(url)}: {detail[:200]}")
        self.status = status
        self.url = url
        self.detail = detail[:200]


class ResponseTooLarge(HttpError):
    pass


class NetworkRefused(RuntimeError):
    """T6-11 (#1688): KAIBOT_NO_NETWORK is set (a test process): no connection is made. Not an HttpError and not a
    broker error, so no caller can take it for an outage of the source."""


def refuse_if_no_network(url: str) -> None:
    """T6-11: raise `NetworkRefused` when KAIBOT_NO_NETWORK is on (common/switches.py), before any connection."""
    from kaibot.common import switches

    if switches.get("KAIBOT_NO_NETWORK"):
        raise NetworkRefused(f"KAIBOT_NO_NETWORK is set: no connection to {_redact(url)}")


class HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """E36-11 (#1592): follows a redirect only to another https:// URL; any other is refused (HttpError), never
    followed, so no header or byte goes out in clear text."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise HttpError(code, req.full_url, f"refused redirect to non-HTTPS {_redact(newurl)}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def https_opener() -> urllib.request.OpenerDirector:
    """The default opener: certificate verification (`ssl_context`) and HTTPS-only redirects."""
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl_context()), HttpsOnlyRedirect())


class CertificateError(HttpError):
    """TLS certificate verification failed: permanent for this machine, never retried (status 0)."""

    def __init__(self, url: str, reason: object = ""):
        super().__init__(0, url, f"CERTIFICATE_VERIFY_FAILED: {CERT_HINT}")
        self.reason = str(reason)[:200]


@functools.cache
def ssl_context() -> ssl.SSLContext:
    """The verifying context for the default opener: certifi's bundle when available, else urllib's default."""
    if not (os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR")):
        try:
            import certifi
        except ImportError:
            pass
        else:
            return ssl.create_default_context(cafile=certifi.where())
    return ssl.create_default_context()


def _default_open(req, timeout):
    """urllib's urlopen with the verifying context. A urlopen replaced at runtime (test fakes) is called as before."""
    fn = urllib.request.urlopen
    if fn is _URLOPEN:
        return https_opener().open(req, timeout=timeout)
    return fn(req, timeout=timeout)


def _is_cert_error(e: BaseException) -> bool:
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(
        getattr(e, "reason", None), ssl.SSLCertVerificationError)


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    def last_modified(self) -> datetime | None:
        v = self.headers.get("last-modified")
        if not v:
            return None
        try:
            t = email.utils.parsedate_to_datetime(v)
        except (TypeError, ValueError):
            return None
        return t.astimezone(UTC) if t.tzinfo else t.replace(tzinfo=UTC)


def _redact(url: str) -> str:
    """Never log query values that may hold keys (FRED api_key, Finnhub token)."""
    parts = urllib.parse.urlsplit(url)
    if not parts.query:
        return url
    q = [(k, "***" if k.lower() in {"api_key", "apikey", "token", "key"} else v)
         for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(q)))


def _read_bounded(r, max_bytes: int, url: str) -> bytes:
    declared = r.headers.get("Content-Length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise ResponseTooLarge(r.status, url, f"Content-Length {declared} > {max_bytes}")
    buf = bytearray()
    while True:
        chunk = r.read(_CHUNK)
        if not chunk:
            # R5-ENGINE-2: http.client gives a body cut short as if it were whole when it is read in chunks
            if declared and declared.isdigit() and len(buf) < int(declared) and not r.headers.get("Content-Encoding"):
                raise http.client.IncompleteRead(bytes(buf), int(declared) - len(buf))
            return bytes(buf)
        buf += chunk
        if len(buf) > max_bytes:
            raise ResponseTooLarge(r.status, url, f"body > {max_bytes} bytes")


def _retry_after(headers) -> float:
    v = (headers.get("Retry-After") if headers else None) or ""
    return min(float(v), 60.0) if v.strip().isdigit() else 0.0


def get(
    url: str,
    *,
    source: str,
    headers: dict[str, str] | None = None,
    params: dict | None = None,
    timeout: float = 30.0,
    max_bytes: int = DEFAULT_MAX_BYTES,
    attempts: int = 5,
    ok_statuses: tuple[int, ...] = (),
    budget: Budget | None = None,
    opener=None,
) -> Response:
    """GET `url` under `source`'s budget. Raises HttpError for non-retryable statuses unless in `ok_statuses`."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError(f"refusing non-HTTPS URL {_redact(url)}")
    refuse_if_no_network(url)
    b = budget or get_budget(source)
    open_ = opener or _default_open
    last = "no attempt"
    for attempt in range(attempts):
        b.acquire()
        delay = min(2**attempt, 20)
        try:
            req = urllib.request.Request(url, headers=headers or {}, method="GET")
            with open_(req, timeout=timeout) as r:
                final = r.geturl() if callable(getattr(r, "geturl", None)) else None
                if isinstance(final, str) and urllib.parse.urlsplit(final).scheme != "https":  # E36-11
                    raise HttpError(0, url, f"refused: the answer came from non-HTTPS {_redact(final)}")
                body = _read_bounded(r, max_bytes, url)
                return Response(r.status, {k.lower(): v for k, v in r.headers.items()}, body)
        except urllib.error.HTTPError as e:
            if e.code in ok_statuses:
                return Response(e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, b"")
            if e.code == 429:
                wait = max(delay, _retry_after(e.headers))
                log.warning("%s: 429 from %s, backing off %.0fs", source, _redact(url), wait)
                b.backoff(wait)
                last = "429"
                continue
            if e.code >= 500:
                last = f"HTTP {e.code}"
                b.clock.sleep(delay)
                continue
            raise HttpError(e.code, url, e.reason if isinstance(e.reason, str) else "") from None
        except (ResponseTooLarge, HttpError):
            raise
        except (OSError, http.client.HTTPException) as e:  # URLError, timeouts, resets, TLS errors, a cut body
            if _is_cert_error(e):
                raise CertificateError(url, getattr(e, "reason", e)) from None
            last = type(e).__name__
            b.clock.sleep(delay)
    raise HttpError(0, url, f"giving up after {attempts} attempts ({last})")


def get_json(url: str, *, source: str, **kw) -> object:
    r = get(url, source=source, **kw)
    try:
        return json.loads(r.body, strict=False)
    except ValueError as e:
        raise HttpError(r.status, url, f"invalid JSON: {e}") from None
