"""How long a tap takes: every tab and the main sub-pages, first and second visit, on a slow phone. Dev-only lab numbers.

    cd apps/web && VITE_SUPABASE_URL=http://localhost:54321 VITE_SUPABASE_PUBLISHABLE_KEY=mock npx vite build --outDir /tmp/kb-dist-nav
    python3 scripts/nav_speed.py --dist /tmp/kb-dist-nav [--runs 3] [--json out.json] [--check] [--early]

The profile: Chromium (not Safari), 390 x 844, touch, CPU slowed 4 times. The app's own files pass through 1.6 Mbit/s with
150 ms a request; every answer of the (mock) database takes RPC_MS and every logo LOGO_MS. No production data is used.

For each tap, from the click event on, in the page's own frames:
  answer   the first frame that shows the tap: the tab marked, or the page changed
  content  the first frame with the new page's own content, at least half opaque, and no skeleton bar in view
  still    the last frame in which a finite animation in view (or a page transition) was running, or a skeleton showed
  busy     the long tasks (over 50 ms) between the tap and `still`, added up
  asks     what was fetched from the tap until 1.5 s after it (data calls, page files, logos)

--early opens the app afresh for each tab and taps it EARLY_MS after Home's figures appear, before the idle warm-up is done.
--stored answers the app's own files at once, as the service worker does on a device that had the app open before.
--check fails when a tap is not answered within CHECK_ANSWER ms or a page seen before takes over CHECK_CONTENT ms.
"""
# ruff: noqa: E501  (browser scripts are JavaScript inside strings)
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import statistics
import sys

from playwright.async_api import async_playwright

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mobile_check as mc  # noqa: E402  (its clock and session)
import perf_check as pc  # noqa: E402  (its server, network profile and pixel)
import stress_mock  # noqa: E402
from mobile_check import audit, mock_data  # noqa: E402

RPC_MS, LOGO_MS, EARLY_MS = 250, 300, 300
CHECK_ANSWER, CHECK_CONTENT = 100, 200

INIT = """(() => {
  const long = []; try { new PerformanceObserver((l) => { for (const e of l.getEntries()) long.push([e.startTime, e.duration]); }).observe({ type: 'longtask', buffered: true }); } catch (e) {}
  const inView = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight; };
  const page = () => [...document.querySelectorAll('#main > .page-keep')].find((e) => e.style.display !== 'none') || null;
  const tab = () => document.querySelector('.tabbar [aria-current=page]')?.getAttribute('href') + '|' + (document.querySelector('.tabbar .active')?.textContent || '');
  let rec = null;
  window.__arm = () => {
    rec = { t0: null, page: page(), path: location.pathname + location.search, tab: tab(), answer: null, content: null, still: null, frames: [] };
    addEventListener('click', (e) => { rec.t0 = e.timeStamp; requestAnimationFrame(tick); }, { capture: true, once: true });
  };
  const tick = () => {
    const r = rec, now = performance.now(), p = page();
    const changed = p !== r.page;
    let fade = 1, moving = false;
    for (const a of document.getAnimations()) {
      const ef = a.effect, t = ef.getComputedTiming(), ps = ef.pseudoElement || '';
      if (a.playState !== 'running' || t.iterations === Infinity || t.endTime === Infinity) continue;
      if (ps.startsWith('::view-transition')) { moving = true; if (ps.startsWith('::view-transition-new') && /rise|in$/.test(a.animationName || '')) fade = Math.min(fade, t.progress ?? 0); }
      else if (ef.target && ef.target.closest('#main') && inView(ef.target) && t.duration > 0) moving = true;
    }
    const sk = p ? [...p.querySelectorAll('.sk, .psk')].some(inView) : true;
    if (r.answer === null && (changed || tab() !== r.tab)) r.answer = now - r.t0;
    if (r.content === null && changed && !sk && fade >= 0.5 && p.innerText.trim().length > 20) r.content = now - r.t0;
    if (moving || sk || !changed) r.still = now - r.t0;
    r.frames.push(Math.round(now - r.t0));
    if (now - r.t0 < 4000) requestAnimationFrame(tick); else r.done = true;
  };
  window.__read = () => { const r = rec, end = r.t0 + (r.still ?? 0) + 30;
    const busy = long.filter(([s, d]) => s + d > r.t0 && s < end);
    let gap = 0; for (let i = 1; i < r.frames.length && r.frames[i - 1] < (r.still ?? 0); i++) gap = Math.max(gap, r.frames[i] - r.frames[i - 1]);
    return { t0: r.t0, answer: r.answer, content: r.content, still: r.still, busy: busy.reduce((a, [, d]) => a + d, 0), longest: Math.max(0, ...busy.map(([, d]) => d)), gap, path: location.pathname }; };
})();"""

# (name, what to tap). Tabs are tapped in the tab bar; the rest by a link in the page on screen.
TABS = {"Home": "/", "Portfolio": "/positions", "Rules": "/rule/rules", "Safety": "/safety", "More": "/more"}
VISIBLE = "#main > .page-keep:not([style*='display: none'])"


def tab(name: str) -> str:
    return f".tabbar a:has-text('{name}')"


STEPS: list[tuple[str, str]] = [
    ("Portfolio", tab("Portfolio")), ("Rules", tab("Rules")), ("Safety", tab("Safety")), ("More", tab("More")), ("Home", tab("Home")),
    ("Portfolio", tab("Portfolio")), ("Rules", tab("Rules")), ("Safety", tab("Safety")), ("More", tab("More")), ("Home", tab("Home")),
]
SUBS: list[tuple[str, str]] = [
    ("-", tab("More")), ("Results", f"{VISIBLE} a[href='/results']"), ("-", tab("More")), ("Settings", f"{VISIBLE} a[href='/settings']"),
    ("-", tab("More")), ("Help", f"{VISIBLE} a[href='/how']"), ("-", tab("Rules")), ("My lists", f"{VISIBLE} a[href='/rule/lists']"),
    ("-", tab("Rules")), ("Current rule", f"{VISIBLE} a[href='/rule']"), ("-", tab("Portfolio")), ("Activity", f"{VISIBLE} a[href='/activity']"),
]


async def open_app(browser, app: str, net: list, stored: pathlib.Path | None = None) -> tuple:
    now = mc.OPEN
    ctx = await browser.new_context(**pc.PHONE, color_scheme="dark", reduced_motion="no-preference", service_workers="block")
    await ctx.clock.set_fixed_time(now)
    # the fixed clock would freeze performance.now too: keep the page's real one
    await ctx.add_init_script(INIT)
    await ctx.add_init_script(mc.signed_in(now))
    mock = stress_mock.StressMock("running", now, live=True)

    async def handler(route):
        url = route.request.url
        if url.startswith(app):
            p = url[len(app):].split("?")[0]
            if p.startswith("/api/marks"):
                net.append("marks")
                await asyncio.sleep(RPC_MS / 1000)
                return await route.fulfill(status=200, content_type="application/json", body=json.dumps(mock.marks()))
            if p.startswith("/api/logo"):
                net.append("logo")
                await asyncio.sleep(LOGO_MS / 1000)
                return await route.fulfill(status=200, content_type="image/png", body=pc.PIXEL)
            if p.startswith("/api/"):
                net.append(p[5:])
                await asyncio.sleep(RPC_MS / 1000)
                return await route.fulfill(status=404, body="")
            net.append("file")
            if stored and (stored / p.lstrip("/")).is_file():
                return await route.fulfill(path=stored / p.lstrip("/"))
            return await route.continue_()
        if url.startswith(audit.SUPA):
            await asyncio.sleep(RPC_MS / 1000)
            if "/rest/v1/rpc/" in url:
                fn = url.split("/rest/v1/rpc/")[1].split("?")[0]
                net.append(fn)
                body = json.dumps(mock.rpc(fn, json.loads(route.request.post_data or "{}")))
            else:
                body = json.dumps(mock_data.session_blob(now))
            return await route.fulfill(status=200, content_type="application/json", body=body)
        net.append("other")
        return await route.abort()

    await ctx.route("**/*", handler)
    page = await ctx.new_page()
    cdp = await ctx.new_cdp_session(page)
    await cdp.send("Network.enable")
    await cdp.send("Network.emulateNetworkConditions", pc.NETWORK)
    await cdp.send("Emulation.setCPUThrottlingRate", {"rate": pc.CPU_SLOWDOWN})
    await page.goto(app + "/", wait_until="load", timeout=120_000)
    await page.wait_for_selector(".home-hero .hero", timeout=120_000)
    return ctx, page


async def tap(page, sel: str, net: list) -> dict | None:
    if not await page.locator(sel).count():
        return None
    await page.evaluate("window.__arm()")
    net.clear()
    # a real finger's click: found, scrolled to, touched
    await page.locator(sel).first.tap(timeout=20_000)
    await page.wait_for_timeout(1500)
    asks = list(net)
    await page.wait_for_function("() => window.__read && window.__read().t0 !== null", timeout=10_000)
    await page.wait_for_timeout(2800)
    m = await page.evaluate("window.__read()")
    m["asks"] = {k: asks.count(k) for k in dict.fromkeys(asks)}
    return m


async def main(a) -> int:
    server = pc.static_server(pathlib.Path(a.dist).resolve())
    app = f"http://127.0.0.1:{server.server_address[1]}"
    rows: dict[tuple[str, int], list[dict]] = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        dist = pathlib.Path(a.dist).resolve() if a.stored else None
        for name, sel in STEPS[:4] * a.runs if a.early else []:
            net = []
            ctx, page = await open_app(browser, app, net, dist)
            await page.wait_for_timeout(EARLY_MS)
            rows.setdefault((name, 1), []).append(await tap(page, sel, net))
            await ctx.close()
        for _ in range(0 if a.early else a.runs):
            net = []
            ctx, page = await open_app(browser, app, net, dist)
            await page.wait_for_timeout(9000)
            seen: dict[str, int] = {}
            steps = STEPS + ([] if a.tabs else SUBS + SUBS)
            for name, sel in steps:
                if name == "-":  # to the tab's first page: a tab opens where it was left, a second tap goes to its first
                    for _twice in (1, 2):
                        await page.locator(sel).first.tap()
                        await page.wait_for_timeout(1200)
                    continue
                m = await tap(page, sel, net)
                seen[name] = seen.get(name, 0) + 1
                if m is None:
                    print(f"  no link for {name}", file=sys.stderr)
                    continue
                visit = seen[name] + (1 if name == "Home" else 0)
                if visit <= 2:
                    rows.setdefault((name, visit), []).append(m)
            await ctx.close()
        await browser.close()
    server.shutdown()
    med = lambda ms, k: statistics.median([m[k] if m[k] is not None else 9999 for m in ms])  # noqa: E731
    fails, out = [], []
    print(f"{'page':13} visit  answer content  still   busy longest  gap  asks (from the tap to 1.5 s after it)")
    for (name, visit), ms in rows.items():
        r = {k: round(med(ms, k)) for k in ("answer", "content", "still", "busy", "longest", "gap")}
        asks = ", ".join(f"{k}{'' if n == 1 else f' x{n}'}" for k, n in ms[-1]["asks"].items())
        print(f"{name:13} {visit:5}  {r['answer']:6} {r['content']:7} {r['still']:6} {r['busy']:6} {r['longest']:7} {r['gap']:4}  {asks}")
        out.append({"page": name, "visit": visit, **r, "asks": ms[-1]["asks"], "runs": ms})
        if r["answer"] > CHECK_ANSWER:
            fails.append(f"{name}, visit {visit}: the tap is answered after {r['answer']} ms (limit {CHECK_ANSWER})")
        if visit > 1 and r["content"] > CHECK_CONTENT:
            fails.append(f"{name}, visit {visit}: content after {r['content']} ms (limit {CHECK_CONTENT})")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(out, indent=1))
    if a.check:
        print("\n".join("FAIL " + f for f in fails) or "PASS: every tap answered, every page seen before back in time")
        return 1 if fails else 0
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--json")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--early", action="store_true")
    ap.add_argument("--stored", action="store_true")
    ap.add_argument("--tabs", action="store_true", help="the five tabs only")
    sys.exit(asyncio.run(main(ap.parse_args())))
