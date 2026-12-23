#!/usr/bin/env python3
# ruff: noqa: E501  (the browser scripts here are JavaScript inside strings, as in apps/web/scripts/mobile_check.py)
"""DEV ONLY: each screen of the phone app beside the live web app, at the same size, with the same made-up data.

    cd apps/mobile
    python3 tools/shots/shoot.py                            # every route of routes.json, 393 px, dark and light
    python3 tools/shots/shoot.py home safety --widths 360,393,412 --tall 2200
    python3 tools/shots/shoot.py home --mock stress --no-web-build --sheet /home/claude/work/ios/sheet_A.png

The app is exported for the browser with react-native-web (metro.config.js here), the web app is built as its own checks
build it; both are answered by the web checks' mock (docs/design/audit_2026-11-16/tools/mock_data.py) with the clock
fixed. No production data, account or key. Output: one PNG per route, width and theme in --out (left: web, right: app),
one sheet with all of them, and shots.json (page errors, sideways scroll, how much of the picture differs).

It is a browser's drawing of the app, not a phone: fonts, safe areas, haptics, gestures and speed are only proved on a
real one. A small difference score is not a pass and a large one not a fault; look at the pictures."""
from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parents[1]
ROOT = APP.parents[1]
WEB = ROOT / "apps" / "web"
sys.path.insert(0, str(WEB / "scripts"))
SUPA = "https://shots.kaibo.test"  # nothing answers there: every request is caught below
ORIGIN = "http://app.kaibo.test"
CHUNK = 1800  # src/secureStorage.ts


def build(native: pathlib.Path, web: pathlib.Path, do_native: bool, do_web: bool) -> None:
    if do_native:
        env = {**os.environ, "EXPO_OVERRIDE_METRO_CONFIG": str(HERE / "metro.config.js"), "EXPO_PUBLIC_SUPABASE_URL": SUPA,
               "EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY": "mock", "EXPO_NO_TELEMETRY": "1", "EXPO_OFFLINE": "1", "CI": "1", "NODE_ENV": "production"}
        subprocess.run(["npx", "expo", "export", "-p", "web", "--output-dir", str(native)], cwd=APP, env=env, check=True,
                       stdout=subprocess.DEVNULL)
    if do_web:
        env = {**os.environ, "VITE_SUPABASE_URL": "http://localhost:54321", "VITE_SUPABASE_PUBLISHABLE_KEY": "mock"}
        subprocess.run(["npx", "vite", "build", "--outDir", str(web), "--emptyOutDir"], cwd=WEB, env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def mock_class(spec: str):
    """running | empty | stress, or path/to/file.py:Class for a screen that needs answers of its own."""
    import mock_data
    import stress_mock
    if spec in ("running", "empty"):
        return lambda now: mock_data.Mock(spec, now)
    if spec == "stress":
        return lambda now: stress_mock.StressMock("running", now)
    file, name = spec.rsplit(":", 1)
    m = importlib.util.module_from_spec(s := importlib.util.spec_from_file_location("shots_mock", file))
    s.loader.exec_module(m)
    return lambda now: getattr(m, name)("running", now)


def serve_app(mock, dist: pathlib.Path, now, mock_data):
    cors = {"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*"}

    def handler(route):
        url = route.request.url
        if url.startswith(SUPA):
            if route.request.method == "OPTIONS":
                return route.fulfill(status=204, headers=cors)
            if "/rest/v1/rpc/" in url:
                args = json.loads(route.request.post_data or "{}")
                body = mock.rpc(url.split("/rest/v1/rpc/")[1].split("?")[0], args)
            else:
                body = mock_data.session_blob(now)
            return route.fulfill(status=200, content_type="application/json", headers=cors, body=json.dumps(body))
        if url.startswith(ORIGIN):
            f = dist / url[len(ORIGIN):].split("?")[0].split("#")[0].lstrip("/")
            f = f if f.is_file() else dist / "index.html"
            return route.fulfill(status=200, content_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream", body=f.read_bytes())
        return route.abort()
    return handler


def cuttable(inner, cut: list):
    """`cut[0]`: True, no request gets out; "data", only the pages' own files do (a start without a connection: a phone has
    its app on board, and so has the installed web app)."""
    def handler(route):
        data = "/rest/v1/" in route.request.url or "/auth/v1/" in route.request.url or "/api/" in route.request.url
        return route.abort("internetdisconnected") if cut[0] is True or (cut[0] == "data" and data) else inner(route)
    return handler


def session_script(now, mock_data) -> str:
    """The made-up session where src/secureStorage.ts reads it (generation a, in chunks)."""
    v = json.dumps(mock_data.session_blob(now))
    parts = [v[i:i + CHUNK] for i in range(0, len(v), CHUNK)]
    items = {f"ss.sb-shots-auth-token.a.{i}": p for i, p in enumerate(parts)}
    items["ss.sb-shots-auth-token.n"] = f"a:{len(parts)}:{len(v)}"
    return f"for (const [k, v] of Object.entries({json.dumps(items)})) if (localStorage.getItem(k) === null) localStorage.setItem(k, v);"


# The phone's own text size (a browser has none): every text's size and line grow together, as React Native grows them.
BIGGER = """(k) => {
  const own = [...document.querySelectorAll('#root *, [role=dialog] *')].filter((e) => !e.closest('svg') && ([...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim()) || e.tagName === 'INPUT'));
  const was = own.map((e) => { const c = getComputedStyle(e); return [parseFloat(c.fontSize), parseFloat(c.lineHeight)]; });
  own.forEach((e, i) => { e.style.fontSize = was[i][0] * k + 'px'; if (was[i][1]) e.style.lineHeight = was[i][1] * k + 'px'; });
}"""
# Text that is cut: its box is smaller than its words. One line that ends in dots is meant to.
CUT = """() => [...document.querySelectorAll('#root *, [role=dialog] *')].filter((e) => {
  if (e.closest('svg') || e.closest('[aria-hidden=true]') || ![...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim())) return false;
  const c = getComputedStyle(e), r = e.getBoundingClientRect();
  if (!r.width || c.textOverflow === 'ellipsis') return false;
  for (let p = e.parentElement; p; p = p.parentElement) {
    const o = getComputedStyle(p), b = p.getBoundingClientRect();
    if (/auto|scroll/.test(o.overflowX + o.overflowY)) return false;
    if (/hidden|clip/.test(o.overflowX + o.overflowY) && (r.right > b.right + 2 || r.bottom > b.bottom + 2 || r.left < b.left - 2)) return true;
  }
  return false;
}).map((e) => 'cut: ' + e.textContent.trim().slice(0, 40))"""
# axe: names, roles and contrast as drawn. The rest of its rules are about web pages (landmarks,
# titles, zoom, list items: a phone's screen readers have no such part of a list).
AXE = """async () => (await axe.run(document, { resultTypes: ['violations'], runOnly: ['color-contrast', 'button-name', 'link-name', 'label', 'image-alt', 'svg-img-alt',
  'aria-input-field-name', 'aria-toggle-field-name', 'aria-command-name', 'aria-valid-attr-value', 'nested-interactive'] }))
  .violations.flatMap((v) => v.nodes.map((n) => v.id + ': "' + (document.querySelector(n.target[0])?.textContent || '').trim().slice(0, 40) + '" ' + ((n.any[0] || n.all[0] || n.none[0] || {}).message || v.help).slice(0, 150)))"""
SMALL = """() => [...document.querySelectorAll('a[href], button, input, [role=button], [role=link], [role=radio], [role=switch], [role=tab], [role=checkbox]')].flatMap((e) => {
  const r = e.getBoundingClientRect();
  if (!r.width || !r.height || e.closest('[aria-hidden=true]')) return [];
  // a link inside a sentence is as high as its line (WCAG 2.5.8, inline); the same step has a 48 px button beside it
  if (getComputedStyle(e).display === 'inline' && e.parentElement.textContent.trim() !== e.textContent.trim()) return [];
  return r.height < 43.5 || r.width < 43.5 ? ['small: "' + (e.getAttribute('aria-label') || e.textContent || '').trim().slice(0, 40) + '" ' + Math.round(r.width) + 'x' + Math.round(r.height)] : [];
})"""


def act(page, steps: list) -> None:
    """A route's steps before its picture: {"tap": "words"} | {"wait": ms} | {"scroll": px} | {"type": ["label", "text"]}."""
    for s in steps:
        if "tap" in s:
            page.get_by_text(s["tap"], exact=False).locator("visible=true").first.click(timeout=6000)
        elif "press" in s:
            page.get_by_role("button", name=s["press"], exact=False).or_(page.get_by_role("tab", name=s["press"], exact=False)).locator("visible=true").first.click(timeout=6000)
        elif "type" in s:
            page.get_by_label(s["type"][0]).first.fill(s["type"][1], timeout=6000)
        elif "scroll" in s:
            page.mouse.move(200, 400)
            page.mouse.wheel(0, s["scroll"])
        page.wait_for_timeout(s.get("wait", 500))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="names in routes.json (default: all)")
    ap.add_argument("--routes", default=str(HERE / "routes.json"))
    ap.add_argument("--widths", default="393")
    ap.add_argument("--height", type=int, default=852)
    ap.add_argument("--tall", type=int, help="a screen this high, to see a whole page at once")
    ap.add_argument("--themes", default="dark,light")
    ap.add_argument("--mock", default="running", help="running | empty | stress | file.py:Class")
    ap.add_argument("--offline", action="store_true", help="the connection is cut after the first answers")
    ap.add_argument("--a11y", action="store_true", help="names, roles, contrast (axe) and 44 px targets of the app's side")
    ap.add_argument("--text", type=float, default=1, help="the phone's text size, e.g. 1.3; text that gets cut fails")
    ap.add_argument("--out", default="/tmp/kb-shots")
    ap.add_argument("--sheet", help="where the sheet goes (default: <out>/sheet.png)")
    ap.add_argument("--native-dist", default="/tmp/kb-shots-app")
    ap.add_argument("--web-dist", default="/tmp/kb-shots-web")
    ap.add_argument("--only", choices=("web", "app"), help="one side alone, quicker; --a11y and --text then look at that side")
    ap.add_argument("--no-build", action="store_true", help="use the app's last export")
    ap.add_argument("--no-web-build", action="store_true", help="use the web app's last build")
    a = ap.parse_args()
    if not (WEB / "node_modules").exists():
        sys.exit("apps/web/node_modules is missing: npm ci there, or on the shared machine ln -s /home/claude/wt/m37-d/apps/web/node_modules apps/web/node_modules")
    import mobile_check as mc
    from mobile_check import audit, mock_data
    from PIL import Image, ImageChops, ImageDraw
    from playwright.sync_api import sync_playwright

    native, web, out = pathlib.Path(a.native_dist), pathlib.Path(a.web_dist), pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    build(native, web, a.only != "web" and not (a.no_build and (native / "index.html").exists()), a.only != "app" and not (a.no_web_build and (web / "index.html").exists()))
    routes = [r for r in json.loads(pathlib.Path(a.routes).read_text()) if not a.names or r["name"] in a.names]
    unknown = set(a.names) - {r["name"] for r in routes}
    if unknown:
        sys.exit(f"not in {a.routes}: {', '.join(sorted(unknown))}")
    h, results, pairs = a.tall or a.height, [], []
    blob = mock_data.session_blob
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for r in routes:
            now = mc.CLOSED if r.get("clock") == "closed" else mc.OPEN
            make = mock_class(r.get("mock", a.mock))
            # "factor": the account has an authenticator app and this session has not used it
            mock_data.session_blob = (lambda n: (b := blob(n)) | {"user": b["user"] | {"factors": [{"id": "f1", "factor_type": "totp", "status": "verified"}]}}) if r.get("factor") else blob
            for w in map(int, a.widths.split(",")):
                for theme in a.themes.split(","):
                    shots = {}
                    for side in ((a.only,) if a.only else ("web", "app")):
                        errors: list[str] = []
                        ctx = mc.context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, device_scale_factor=2, color_scheme=theme)
                        cut = [False]
                        if r.get("signed", True):
                            ctx.add_init_script(mc.signed_in(now) if side == "web" else session_script(now, mock_data))
                        for k, v in r.get("store", {}).items():  # what the device already keeps, e.g. the builder's drafts
                            ctx.add_init_script(f"localStorage.setItem({json.dumps(k)}, {json.dumps(json.dumps(v))});")
                        inner = mc.serve(make(now), web, now) if side == "web" else serve_app(make(now), native, now, mock_data)
                        ctx.route("**/*", cuttable(inner, cut))
                        ctx.route_web_socket(lambda _u: True, lambda ws: None)  # live channels: open, silent, and never out of here
                        pg = ctx.new_page()
                        pg.on("pageerror", lambda e, x=errors: x.append(str(e)[:200]))
                        pg.goto((audit.APP if side == "web" else ORIGIN) + r[side], wait_until="load")
                        pg.wait_for_timeout(r.get("settle", 2500))
                        if r.get("offline") == "start":  # opened once with a connection, then again without
                            pg.close()
                            cut[0] = "data"
                            ctx.add_init_script("Object.defineProperty(navigator, 'onLine', { get: () => false })")
                            pg = ctx.new_page()
                            pg.on("pageerror", lambda e, x=errors: x.append(str(e)[:200]))
                            pg.goto((audit.APP if side == "web" else ORIGIN) + r[side], wait_until="load")
                            pg.wait_for_timeout(2500)
                        elif a.offline or r.get("offline"):
                            cut[0] = True
                            ctx.set_offline(True)
                            pg.wait_for_timeout(1500)
                        try:
                            act(pg, r.get("steps", []) + r.get(f"{side}Steps", []))
                        except Exception as e:
                            errors.append(f"step failed: {str(e).splitlines()[0][:160]}")
                        wide = pg.evaluate("Math.max(document.documentElement.scrollWidth, ...[...document.querySelectorAll('body *')].slice(0, 4000).filter((e) => getComputedStyle(e).position !== 'fixed' && e.children.length === 0 && e.textContent.trim()).map((e) => { const b = e.getBoundingClientRect(); let p = e.parentElement; while (p) { if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(p).overflowX)) return 0; p = p.parentElement; } return b.width > 1 ? b.right : 0; }))")
                        if a.text != 1 and side == (a.only or "app"):
                            pg.evaluate(BIGGER, a.text)
                            pg.wait_for_timeout(400)
                            errors += pg.evaluate(CUT)
                        if a.a11y and side == (a.only or "app"):
                            pg.add_script_tag(path=str(WEB / "node_modules" / "axe-core" / "axe.min.js"))
                            errors += pg.evaluate(AXE) + pg.evaluate(SMALL)
                        f = out / f"{r['name']}_{w}_{theme}_{side}.png"
                        pg.screenshot(path=str(f))
                        shots[side] = f
                        results.append({"route": r["name"], "width": w, "theme": theme, "side": side, "errors": errors, "wide": round(wide) if wide > w + 1 else None})
                        ctx.close()
                    if a.only:
                        x = results[-1]
                        print(f"{r['name']:18} {w} {theme:5} {''.join(chr(10) + '      ' + y for y in x['errors'])}{f' wider than the screen ({x['wide']} px)' if x['wide'] else ''}", flush=True)
                        pairs.append(Image.open(shots[a.only]).convert("RGB"))
                        continue
                    left, right = (Image.open(shots[s]).convert("RGB") for s in ("web", "app"))
                    diff = ImageChops.difference(left, right).convert("L").point(lambda p: 255 if p > 24 else 0)
                    share = round(100 * sum(diff.histogram()[255:]) / (diff.width * diff.height), 1)
                    results[-1]["differs_pct"] = share
                    pair = Image.new("RGB", (left.width * 2 + 24, left.height + 56), (110, 110, 118))
                    ImageDraw.Draw(pair).text((8, 6), f"{r['name']} {w} {theme}   left: web   right: app   differs {share}%", fill="white", font_size=30)
                    pair.paste(left, (0, 56))
                    pair.paste(right, (left.width + 24, 56))
                    pair.save(out / f"{r['name']}_{w}_{theme}.png")
                    pairs.append(pair)
                    bad = [f"{x['side']}: {''.join(chr(10) + '      ' + y for y in x['errors'])}{f' wider than the screen ({x['wide']} px)' if x['wide'] else ''}" for x in results[-2:] if x["errors"] or x["wide"]]
                    print(f"{r['name']:18} {w} {theme:5} differs {share:5}%  {' | '.join(bad)}", flush=True)
        browser.close()
    per = min(8 if a.only else 4, len(pairs))
    if pairs:
        small = [p.resize((p.width // 2, p.height // 2)) for p in pairs]
        rows = [small[i:i + per] for i in range(0, len(small), per)]
        sheet = Image.new("RGB", (max(sum(p.width + 16 for p in row) for row in rows), sum(max(p.height for p in row) + 16 for row in rows)), (60, 60, 66))
        y = 0
        for row in rows:
            x = 0
            for p in row:
                sheet.paste(p, (x, y))
                x += p.width + 16
            y += max(p.height for p in row) + 16
        target = pathlib.Path(a.sheet or out / "sheet.png")
        sheet.save(target)
        print("sheet:", target)
    (out / "shots.json").write_text(json.dumps(results, indent=1))
    return 1 if any(x["side"] == "app" and (x["errors"] or x["wide"]) for x in results) else 0


if __name__ == "__main__":
    sys.exit(main())
