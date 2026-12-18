"""The Content-Security-Policy of vercel.json, enforced, in a real browser (fourth audit O-11, #1271). Dev-only.

    cd apps/web && npm run check:csp        (builds to /tmp/kb-dist-csp, then runs this)
    python3 scripts/csp_check.py --dist DIR [--policy-from vercel.json]

The build is made with the Supabase project's address from the policy's own connect-src (the address only). Every
request to that host, over https and wss, is answered here by the design audit's mock (docs/design/audit_2026-11-16/
tools); every other outside host (the logo CDN, Finnhub, FMP, Google Fonts) is answered here too; anything else is
refused. Nothing leaves the machine: no production data, account or key is used.

The build is served from a local port (a secure context, so the service worker runs) with every header of
vercel.json's "/(.*)" rule, as Vercel sends them, and the page is opened in headless Chromium at a phone's size,
signed in to the mock. It fails on:

1. a policy that is not enforcing (the header must be `Content-Security-Policy`, with no Report-Only copy);
2. any violation: a `securitypolicyviolation` event in a page, a console line about the policy, or a report posted
   to /api/csp-report while the check runs;
3. a page (every route of the audit's list) that shows fewer than MIN_WORDS words or throws;
4. the service worker not taking control of the page;
5. a company logo from this site's /api/logo (P7-9, #1640) not drawn while the worker controls the page (the worker
   keeps logos in its own bucket, under its own copy of the policy), or any request to an outside logo host;
6. the Supabase price stream (wss) not opened, or a call to a Vercel function (/api/*) refused.

Exit code 1 and one line per failure.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import http.server
import json
import mimetypes
import os
import pathlib
import re
import subprocess
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[3]
WEB = ROOT / "apps" / "web"
TOOLS = ROOT / "docs" / "design" / "audit_2026-11-16" / "tools"
sys.path.insert(0, str(TOOLS))
import audit  # noqa: E402  (the routes)
import mock_data  # noqa: E402

# Playwright routes a service worker's own requests (the logo fetch) only with this set, in Chromium
os.environ.setdefault("PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS", "1")
from playwright.sync_api import sync_playwright  # noqa: E402

MIN_WORDS = 20
# the clock of every page and of the mock (mobile_check.py's OPEN): a Thursday, 12:40 in New York, the market open, so
# the price stream is opened; the check never reads the wall clock
OPEN = dt.datetime(2026, 11, 19, 17, 40, tzinfo=dt.UTC)
logo_hits: list[str] = []  # P7-9: the /api/logo requests the check's site answered
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
                       "AAAABJRU5ErkJggg==")
WATCH = """
window.__csp = [];
document.addEventListener('securitypolicyviolation',
  (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
"""


def rule_headers(vercel: dict) -> dict[str, str]:
    """The headers vercel.json sends on every path."""
    rule = next(h for h in vercel["headers"] if h["source"] == "/(.*)")
    return {h["key"]: h["value"] for h in rule["headers"]}


def supabase_origin(csp: str) -> str:
    """The Supabase project of the policy's connect-src (https)."""
    src = next(d for d in csp.split(";") if d.strip().startswith("connect-src")).split()[1:]
    return next(s for s in src if re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", s))


def site(dist: pathlib.Path, headers: dict[str, str], domains: dict[str, str], reports: list[str], mock):
    """The build as Vercel serves it, with vercel.json's headers on every answer."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            for k, v in headers.items():
                self.send_header(k, v)
            if self.path.split("?")[0] == "/sw.js":
                self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/logo-domain":
                sym = (self.path.split("symbol=")[1] if "symbol=" in self.path else "").split("&")[0].upper()
                return self._send(200, json.dumps({"domain": domains.setdefault(sym, f"{sym.lower()}.com")}).encode(),
                                  "application/json")
            if path == "/api/marks":
                marks = getattr(mock, "marks", None)
                return self._send(200, json.dumps(marks() if marks else {}).encode(), "application/json")
            if path == "/api/logo":
                logo_hits.append(self.path)
                return self._send(200, PNG, "image/png")
            if path.startswith("/api/"):
                return self._send(404, b"{}", "application/json")
            f = dist / path.lstrip("/")
            if path == "/" or not f.is_file():
                f = dist / "index.html"
            kind = ("application/manifest+json" if f.suffix == ".webmanifest"
                    else mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            self._send(200, f.read_bytes(), kind)

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path.split("?")[0] == "/api/csp-report":
                reports.append(body.decode("utf-8", "replace")[:400])
                return self._send(204, b"", "text/plain")
            self._send(404, b"{}", "application/json")

        def log_message(self, *_):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def outside(supa: str, mock, now: dt.datetime, seen: dict[str, int], seen_sw: dict[str, int]):
    """Every request to another host: the mock for Supabase, a one-pixel image for the logo hosts, an empty sheet
    for Google Fonts. Anything else is refused (nothing leaves the machine)."""
    def handler(route):
        url = route.request.url
        host = url.split("/")[2] if "://" in url else url
        seen[host] = seen.get(host, 0) + 1
        if route.request.service_worker is not None:
            seen_sw[host] = seen_sw.get(host, 0) + 1
        if url.startswith(supa):
            if "/rest/v1/rpc/" in url:
                fn = url.split("/rest/v1/rpc/")[1].split("?")[0]
                try:
                    args = json.loads(route.request.post_data or "{}")
                except ValueError:
                    args = {}
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(mock.rpc(fn, args)))
            return route.fulfill(status=200, content_type="application/json",
                                 body=json.dumps(mock_data.session_blob(now)))
        if host in ("cdn.tickerlogos.com", "static2.finnhub.io", "static9.finnhub.io", "financialmodelingprep.com"):
            return route.fulfill(status=200, content_type="image/png", body=PNG,
                                 headers={"Access-Control-Allow-Origin": "*"})
        if host == "fonts.googleapis.com":
            return route.fulfill(status=200, content_type="text/css", body="")
        if host.startswith("127.0.0.1") or host.startswith("localhost"):
            return route.continue_()
        return route.abort()
    return handler


def build(supa: str, out: pathlib.Path) -> None:
    env = {**os.environ, "VITE_SUPABASE_URL": supa, "VITE_SUPABASE_PUBLISHABLE_KEY": "mock"}
    subprocess.run(["npx", "vite", "build", "--outDir", str(out), "--emptyOutDir"], cwd=WEB, env=env, check=True,
                   stdout=subprocess.DEVNULL)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dist", default="/tmp/kb-dist-csp")
    ap.add_argument("--build", action="store_true", help="build first, with the policy's Supabase address")
    ap.add_argument("--policy-from", default=str(WEB / "vercel.json"))
    a = ap.parse_args(argv)
    headers = rule_headers(json.loads(pathlib.Path(a.policy_from).read_text()))
    fails: list[str] = []
    csp = headers.get("Content-Security-Policy", "")
    if not csp or "Content-Security-Policy-Report-Only" in headers:
        fails.append("the policy is not enforcing: vercel.json must send Content-Security-Policy and no "
                     "Report-Only copy")
        csp = csp or headers.get("Content-Security-Policy-Report-Only", "")
    supa = supabase_origin(csp)
    dist = pathlib.Path(a.dist)
    if a.build:
        build(supa, dist)
    if supa not in (dist / "index.html").read_text():
        fails.append(f"the build at {dist} is not made for {supa}: run with --build")
        print("\n".join(fails))
        return 1
    now = OPEN
    mock = mock_data.Mock("running", now)
    reports: list[str] = []
    domains: dict[str, str] = {}
    seen: dict[str, int] = {}
    seen_sw: dict[str, int] = {}
    srv = site(dist, headers, domains, reports, mock)
    app = f"http://localhost:{srv.server_address[1]}"
    ref = supa.split("//")[1].split(".")[0]
    sockets: list[str] = []
    with sync_playwright() as pw:
        # a dead proxy for anything a route does not answer, so no request can reach the network
        browser = pw.chromium.launch(proxy={"server": "http://127.0.0.1:9", "bypass": "localhost,127.0.0.1"})
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                  service_workers="allow")
        ctx.clock.set_fixed_time(now)
        ctx.add_init_script(WATCH)
        ctx.add_init_script(f"localStorage.setItem('sb-{ref}-auth-token', "
                            f"JSON.stringify({json.dumps(mock_data.session_blob(now))}));")
        ctx.route("**/*", outside(supa, mock, now, seen, seen_sw))
        ctx.route_web_socket(re.compile(r"^wss?://"), lambda ws: sockets.append(ws.url))  # answered here, never sent
        console: list[str] = []
        errors: list[str] = []
        ctx.on("console", lambda m: console.append(m.text) if "Content Security Policy" in m.text else None)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.goto(app + "/", wait_until="networkidle")
        try:
            page.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.controller !== null",
                                   timeout=15000)
        except Exception:  # noqa: BLE001 - said below
            page.reload(wait_until="networkidle")
        controlled = page.evaluate("!!(navigator.serviceWorker && navigator.serviceWorker.controller)")
        if not controlled:
            fails.append("the service worker never took control of the page")
        for name, path, act in audit.ROUTES:
            if act:  # the audit's actions (signed out, a tab) need its own harness; the routes are what counts here
                continue
            errors.clear()
            page.goto(app + path, wait_until="networkidle")
            page.wait_for_timeout(600)
            words = len(page.evaluate("document.body.innerText").split())
            if words < MIN_WORDS:
                fails.append(f"{name} ({path}): {words} words shown")
            if errors:
                fails.append(f"{name} ({path}): uncaught {errors[:2]}")
            got = page.evaluate("window.__csp")
            if got:
                fails.append(f"{name} ({path}): blocked by the policy: {sorted(set(got))[:4]}")
        # 5. the worker's logo fetch: a logo image asked by the page with the worker in control (fresh, so no store)
        page.goto(app + "/", wait_until="networkidle")
        probe = page.evaluate("""(u) => new Promise((ok) => { const i = new Image(); i.crossOrigin = 'anonymous';
            i.onload = () => ok(i.naturalWidth > 0); i.onerror = () => ok(false); i.src = u; })""",
                              "/api/logo?t=csp-check.example")
        if controlled and not probe:
            fails.append("a logo from /api/logo is not drawn with the worker in control")
        elif controlled and not any("csp-check.example" in p for p in logo_hits):
            fails.append("the logo probe never reached /api/logo (the check did not test it)")
        logo_hosts = ("cdn.tickerlogos.com", "static2.finnhub.io", "static9.finnhub.io", "financialmodelingprep.com")
        outside_logos = {h: n for h, n in seen.items() if h in logo_hosts}
        if outside_logos:
            fails.append(f"the browser asked an outside logo host itself (P7-9: /api/logo only): {outside_logos}")
        if not any(u.startswith("wss://" + supa.split("//")[1]) for u in sockets):
            fails.append(f"the price stream (wss to {supa}) was never opened: {sockets[:3]}")
        page.wait_for_timeout(1000)
        browser.close()
    srv.shutdown()
    if console:
        fails.append(f"console lines about the policy: {sorted(set(console))[:4]}")
    if reports:
        fails.append(f"{len(reports)} violation report(s) posted to /api/csp-report: {reports[:2]}")
    print(f"csp_check: {app}, Supabase {supa} (mock), hosts answered here {dict(sorted(seen.items()))}, "
          f"from the worker {seen_sw}, sockets {len(sockets)}, worker in control {controlled}")
    for f in fails:
        print(f"FAIL {f}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
