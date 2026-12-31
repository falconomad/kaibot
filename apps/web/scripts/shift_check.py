"""Nothing on a page moves while it loads (owner, 24 Dec 2026). Dev-only, on the mock, like mobile_check.py.

    cd apps/web && npm run check:shift                       # builds against the placeholder project, then opens every page
    python scripts/shift_check.py --dist DIR [--only /safety,/] [--orders 3] [--width 390] [--verbose]

Each page is opened cold, on a phone and on a desktop, on a first visit and on a second one (with what this device keeps
from the first). The answers come one by one and in several orders, 0.1 to 1.6 s after they were asked for, and the lazy
files up to 0.4 s late, so every part of a page lands at a moment of its own, as on a slow connection. The browser's own
layout-shift entries say what moved, how far and when. A page fails above LIMIT; `--verbose` prints every move.

The window is taller than a phone's: a move under the first screen is seen by whoever has scrolled there.
"""
# ruff: noqa: E501  (browser scripts are JavaScript inside strings)
from __future__ import annotations

import argparse
import asyncio
import base64
import datetime as dt
import json
import mimetypes
import pathlib
import random
import sys

from playwright.async_api import async_playwright

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mobile_check as mc  # noqa: E402
from mobile_check import audit, mock_data  # noqa: E402
from states.b25_rule_builder import RulesMock  # noqa: E402

#: the sum of a load's layout shifts (0.1 is "good" by the web's own measure); 0.01 is a line of text moving a few px
LIMIT = 0.01
#: a company logo: one blue pixel
LOGO = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPj/HwADBwIAMCbHYQAAAABJRU5ErkJggg==")
#: a move shorter than this is a rounding of a font or a half pixel, not something a person sees
MIN_PX = 3
#: nothing moves further up or down than this in one step, however small the thing (the score of a row far down is next to nothing);
#: sideways a price that changes its length moves its neighbours a few px, which the score covers. The chart's own scale (.chart-scale) moves with its prices
MAX_PX = 12
#: the one move that is wanted: Safety is drawn before the figures are here, because its two controls never wait for them, and
#: on a device's first visit nothing tells that a halt is in force (every day here has one: three losses, and on "halt" the red
#: bar too). What says so then comes in above. Later visits keep its place.
WANTED = ("/safety ", "first", 0.07)
SIZES = [(390, 1400), (1440, 1400)]
#: "#sheet": the first stock's sheet, opened once the page is still; its answers come later than its opening
PAGES = ["/", "/positions", "/positions#sheet", "/positions?show=closed", "/positions/140", "/activity", "/rule/rules", "/rule/lists", "/rule", "/safety", "/more",
         "/results", "/settings", "/how", "/start", "/profiles/custom"]

#: what the page area looks like, for --film: a new picture each time it changes
LOOK = "() => [...document.querySelectorAll('header.top *, main *')].map((e) => { const r = e.getBoundingClientRect(); return `${Math.round(r.y)},${Math.round(r.height)}`; }).join() + document.body.innerText.length"
#: a sheet opens and closes over a page with a scrollbar that takes room (a Mac with a mouse, Windows): each frame, how far the page and
#: the sheet itself stand from where they were, sideways. The browser's own entries leave out what moves right after a click.
BESIDE = """async () => {
  const bar = innerWidth - document.documentElement.clientWidth, out = [], page = [...document.querySelectorAll('header.top *, main *')].filter((e) => e.getClientRects().length && !e.closest('.brand')); // the logo hops on its own
  if (!bar) return ['no scrollbar that takes room: this check saw nothing'];
  const xs = () => page.map((e) => e.getBoundingClientRect().x), was = xs();
  let far = 0, side = 0, sheet = null, gone = false, run = true;
  const frame = () => { xs().forEach((x, i) => { far = Math.max(far, Math.abs(x - was[i])); });
    const s = document.querySelector('.sheet'); if (s && !s.getClientRects().length) gone = true; else if (s) { const x = s.getBoundingClientRect().x; sheet ??= x; side = Math.max(side, Math.abs(x - sheet)); }
    if (run) requestAnimationFrame(frame); };
  requestAnimationFrame(frame);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  document.querySelector('button.kb-runsw').click(); await wait(900);
  if (!document.querySelector('.sheet')) out.push('the sheet did not open');
  if (getComputedStyle(document.body).overflowY !== 'hidden') out.push('the page behind still scrolls');
  document.querySelector('.sheet-x')?.click(); await wait(600); run = false;
  if (document.querySelector('.sheet')) out.push('the sheet did not close');
  if (innerWidth - document.documentElement.clientWidth !== bar) out.push('the scrollbar did not come back');
  if (gone) out.push('the sheet was hidden at once instead of sliding away');
  if (far >= 1) out.push(`the page moved ${far.toFixed(1)} px sideways`);
  if (side >= 1) out.push(`the sheet moved ${side.toFixed(1)} px sideways`);
  return out; }"""
WATCH = """window.__moves = [];
new PerformanceObserver((l) => { for (const e of l.getEntries()) { if (e.hadRecentInput) continue;
  const name = (n) => { if (!n) return '?'; const x = n.nodeType === 1 ? n : n.parentElement; if (!x) return '?';
    const own = (y) => y.tagName.toLowerCase() + (y.id ? '#' + y.id : '') + (typeof y.className === 'string' && y.className ? '.' + y.className.trim().split(/\\s+/).slice(0, 2).join('.') : '');
    const up = x.parentElement; return (up ? own(up) + ' > ' : '') + own(x) + ' "' + (x.textContent || '').trim().slice(0, 28) + '"'; };
  window.__moves.push({ t: Math.round(e.startTime), v: e.value, s: e.sources.map((s) => ({ n: name(s.node),
    dy: Math.round(s.currentRect.y - s.previousRect.y), dx: Math.round(s.currentRect.x - s.previousRect.x), dh: Math.round(s.currentRect.height - s.previousRect.height), y: Math.round(s.previousRect.y), was: s.previousRect.height })) }); } })
  .observe({ type: 'layout-shift', buffered: true });"""


class LoadMock(RulesMock):
    """The book as production has it (mobile_check.HonestMock), with live prices, the news, a market notice, rules and lists."""
    HELD = mc.HonestMock.HELD

    def __init__(self, scenario: str, now: dt.datetime):
        super().__init__(now)
        self.book = mc.HonestMock(scenario, now)
        self.days, self.run, self.daily = self.book.days, self.book.run, self.book.daily

    def heartbeat(self):
        return self.book.heartbeat()

    def overview(self, run_id):
        return self.book.overview(run_id)

    def rpc(self, fn: str, a: dict):
        if fn == "kb_price_history":  # one stock in this book has no closes yet
            n = 1 if a.get("p_symbol") == "BIIB" else 90
            return {"symbol": a.get("p_symbol"), "held": True, "sessions": 90, "source": "daily_close", "adjusted": True,
                    "points": [{"session": str(self.now.date() - dt.timedelta(days=n - i)), "close": 280 + i % 9, "sma100": 275 + i / 9} for i in range(n)]}
        if fn == "kb_headlines":
            return {"items": [{"id": -i, "symbols": [s], "headline": t, "source": "alpaca_benzinga", "licence": "owner_only", "url": "https://example.com/a", "tags": [],
                               "focus": True, "created_at": mock_data.iso(self.now - dt.timedelta(minutes=58))}
                              for i, (s, t) in enumerate([("GILD", "Gilead Sciences to present at the healthcare conference, with a webcast of the talk"), ("AAPL", "Apple opens a new campus")])]}
        if fn in ("kb_book", "kb_equity_series", "kb_upcoming_earnings"):
            return self.book.rpc(fn, a)
        return super().rpc(fn, a)

    def marks(self):
        return {"available": True, "as_of": mock_data.iso(self.now - dt.timedelta(seconds=4)),
                "spy": {"price": 668.4, "prev_close": 665.1, "as_of": mock_data.iso(self.now - dt.timedelta(seconds=5)), "prev_session": str(self.days[-1])},
                "positions": [{"symbol": s, "qty": q, "price": round(m * 1.01, 2), "prev_close": m} for s, q, _, m in self.HELD]}


class HaltMock(LoadMock):
    """The same book on a day with a halt: the red bar, the notices and the rows that come with it."""

    def overview(self, run_id):
        return {**super().overview(run_id), "halts_today": self.halts()}


#: the days: the mock and the moment. "early" is before the market opens and "evening" after it closed: the extended-hours lines
#: are only there then (the owner's recording of 24 Dec 2026, 04:34 in New York, showed what the check at 12:40 could not see)
MOCKS = {"calm": (LoadMock, mc.OPEN), "halt": (HaltMock, mc.OPEN), "early": (LoadMock, mc.OPEN.replace(hour=9, minute=34)), "evening": (LoadMock, mc.CLOSED)}


def extended(mock) -> dict:
    """/api/extended: a price for some of the stocks held, not for all, as early in the morning."""
    at = mock_data.iso(mock.now - dt.timedelta(minutes=16))
    return {"available": True, "as_of": mock_data.iso(mock.now), "window": "pre" if mock.now < mc.OPEN else "after", "feed": "delayed_sip",
            "prints": [{"symbol": s, "price": round(m * 1.01, 2), "at": at} for s, _, _, m in mock.HELD[:2]]}


#: /api/summary: the card of a stock as it mostly comes
SUMMARY = {"summary": {"symbol": "ABBV", "day": "2026-11-27", "ai": False, "sources": [{"name": "Finnhub profile", "as_of": "2026-11-27"}, {"name": "Alpaca news", "as_of": "2026-11-27"}],
                       "body": {"about": "AbbVie Inc.: Biotechnology, listed on NEW YORK STOCK EXCHANGE, INC.", "earnings": {"date": "2027-02-02", "hour": "bmo"}, "actions": [],
                                "news": [{"headline": f"AbbVie Resubmits FDA Application for Fast-Acting Wrinkle Injectable {i}", "date": "2026-11-26", "source": "fool.at"} for i in range(3)]}}}
#: what a sheet asks for as it opens: after the 0.5 s in which the browser puts a move down to the tap itself
SHEET_ASKS = ("kb_price_history", "/api/summary")
#: how many sheets to go through: the next stocks' answers come late too
SHEETS = 2


def lateness(order: int):
    """How late each answer and each lazy file is, in seconds: the same for the same order, whatever is asked first."""
    def late(name: str, most: float) -> float:
        return round(random.Random(f"{order}/{name}").uniform(0.1 if most > 1 else 0, most) + (0.8 if name in SHEET_ASKS else 0), 3)
    return late


async def open_page(browser, dist, mock, path: str, w: int, h: int, order: int, first: set[str], kept: str | None, film: str | None = None, still: list[str] | None = None) -> tuple[list[dict], str]:
    phone = w <= 760
    ctx = await browser.new_context(viewport={"width": w, "height": h}, is_mobile=phone, has_touch=phone, color_scheme="dark", service_workers="block")
    await ctx.clock.set_fixed_time(mock.now)
    at = int((mock.now - dt.timedelta(hours=8)).timestamp() * 1000)
    if kept:
        await ctx.add_init_script(f"if (!sessionStorage.kbseed) {{ sessionStorage.kbseed = 1; const k = {kept}; for (const n in k) localStorage.setItem(n, k[n]); localStorage.setItem('kb.lastLook.1', JSON.stringify({{ at: {at} }})); }}")
    await ctx.add_init_script(mc.signed_in(mock.now))
    await ctx.add_init_script(WATCH)
    late = lateness(order)
    waits = {"n": 0, "last": 0.0}  # answers on their way, and when the last one landed

    async def after(sec: float) -> None:
        waits["n"] += 1
        await asyncio.sleep(sec)
        waits["n"] -= 1
        waits["last"] = asyncio.get_running_loop().time()

    async def handler(route):
        url, req = route.request.url, route.request
        try:
            if url.startswith(audit.SUPA):
                if "/rest/v1/rpc/" in url:
                    fn = url.split("/rest/v1/rpc/")[1].split("?")[0]
                    args = json.loads(req.post_data or "{}")
                    await after(late(fn, 1.6))
                    body = json.dumps(mock.rpc(fn, args))
                else:
                    body = json.dumps(mock_data.session_blob(mock.now))
                return await route.fulfill(status=200, content_type="application/json", body=body)
            if not url.startswith(audit.APP):
                return await route.abort()
            p = url[len(audit.APP):].split("?")[0].split("#")[0]
            if p == "/api/marks":
                await after(late(p, 1.6))
                return await route.fulfill(status=200, content_type="application/json", body=json.dumps(mock.marks()))
            if p == "/api/summary":
                await after(late(p, 1.6))
                return await route.fulfill(status=200, content_type="application/json", body=json.dumps(SUMMARY))
            if p == "/api/extended":
                await after(late(p, 1.6))
                return await route.fulfill(status=200, content_type="application/json", body=json.dumps(extended(mock)))
            if p == "/api/logo-domain":  # some stocks have none
                sym = url.split("symbol=")[-1]
                await after(late(url, 1.2))
                return await route.fulfill(status=200, content_type="application/json", body=json.dumps({"domain": f"{sym.lower()}.example"})) if sym < "S" else await route.fulfill(status=404, body="")
            if p == "/api/logo":  # one source in four has no picture: the next one is asked
                await after(late(url, 1.2))
                return await route.fulfill(status=200, content_type="image/png", body=LOGO) if random.Random(url).random() > 0.25 else await route.fulfill(status=404, body="")
            f = dist / p.lstrip("/")
            if p == "/" or not f.is_file():
                f = dist / "index.html"
            elif f.suffix in (".js", ".css") and f.name not in first:
                await after(late(f.name.rsplit("-", 1)[0], 0.4))
            await route.fulfill(status=200, content_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream", body=f.read_bytes())
        except Exception as e:  # the page was closed while an answer waited
            if "closed" not in str(e):
                raise

    await ctx.route("**/*", handler)
    page = await ctx.new_page()
    await page.goto(audit.APP + path, wait_until="load")
    look, n = "", 0

    async def settled() -> None:  # no answer for 0.6 s and none on its way (6 s at most)
        nonlocal look, n
        for _ in range(60):
            await asyncio.sleep(0.1)
            if film and (now := await page.evaluate(LOOK)) != look:
                look, n = now, n + 1
                await page.screenshot(path=f"{film}-{n:02}.png")
            if not waits["n"] and asyncio.get_running_loop().time() - waits["last"] > 0.6:
                break

    await settled()
    if path.endswith("#sheet"):
        await page.get_by_text("AbbVie").locator("visible=true").first.click()
        for i in range(SHEETS):
            if i:
                await page.locator(".sheet-nav .sheet-step:not([disabled])").last.click()
            await page.locator(".sheet .ss").wait_for()
            await settled()
    if still is not None:
        still += await page.evaluate(BESIDE)
    moves = await page.evaluate("() => window.__moves")
    await page.evaluate("() => window.dispatchEvent(new Event('pagehide'))")  # the figures kept for the next visit
    store = await page.evaluate("() => JSON.stringify(Object.fromEntries(Object.entries(localStorage)))")
    await ctx.close()
    return moves, store


def seen(moves: list[dict]) -> list[dict]:
    """The moves a person sees: something that was there (a row the browser had not drawn yet was nowhere) is now MIN_PX or more away."""
    out = [{**m, "s": [s for s in m["s"] if s["was"] and (abs(s["dy"]) >= MIN_PX or abs(s["dx"]) >= MIN_PX)]} for m in moves]
    return [m for m in out if m["s"]]


async def main(a) -> int:
    dist = pathlib.Path(a.dist).resolve()
    html = (dist / "index.html").read_text()
    first = {f.name for f in (dist / "assets").iterdir() if f.name in html}
    pages = a.only.split(",") if a.only else PAGES
    sizes = [s for s in SIZES if not a.width or s[0] == a.width]
    fails: list[str] = []
    gate = asyncio.Semaphore(a.jobs)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()

        async def one(path: str, day: str, size: tuple[int, int], order: int) -> list[str]:
            async with gate:
                rows, kept = [], None
                for visit in ("first", "again"):
                    moves, kept = await open_page(browser, dist, MOCKS[day][0]("running", MOCKS[day][1]), path, *size, order, first, kept,
                                                  f"{a.film}/{path.strip('/').replace('/', '-').replace('?', '-') or 'home'}-{day}-{size[0]}-{order}-{visit}" if a.film else None)
                    moves = seen(moves)
                    total = sum(m["v"] for m in moves)
                    rows.append((f"{path} {day} {size[0]} order {order} {visit}", total, moves))
                return rows

        jobs = [one(p, d, s, o) for p in pages for d in (a.days.split(",") if a.days else MOCKS) for s in sizes for o in range(a.orders)]
        for rows in await asyncio.gather(*jobs):
            for name, total, moves in rows:
                far = max((abs(s["dy"]) for m in moves for s in m["s"] if "chart-scale" not in s["n"]), default=0)
                wanted = name.startswith(WANTED[0]) and name.endswith(WANTED[1])
                bad = (far > MAX_PX and not wanted) or total > (WANTED[2] if wanted else LIMIT)
                print(f"{'FAIL' if bad else 'ok  '} {total:.3f} {far:>3} px {name}")
                if bad:
                    fails.append(name)
                if a.verbose:
                    for m in moves:
                        print(f"        {m['t']:>5} ms {m['v']:.3f} " + " | ".join(f"{s['n']} y{s['y']} dy{s['dy']:+} dx{s['dx']:+}" for s in sorted(m["s"], key=lambda s: -abs(s["dy"]))[:3]))
        await browser.close()
        if not a.only or "/results" in pages:
            browser = await pw.chromium.launch(ignore_default_args=["--hide-scrollbars"])
            still: list[str] = []
            await open_page(browser, dist, MOCKS["calm"][0]("running", MOCKS["calm"][1]), "/results", 1440, 700, 0, first, None, still=still)
            print(f"{'FAIL' if still else 'ok  '} a sheet opens and closes beside the scrollbar" + "".join(f"; {x}" for x in still))
            fails += still
            await browser.close()
    print(f"FAIL: {len(fails)} finding(s)" if fails else "PASS: nothing moved while loading, or when a sheet opened")
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", required=True)
    ap.add_argument("--only", help="comma-separated addresses")
    ap.add_argument("--days", help="comma-separated: calm, halt, early, evening")
    ap.add_argument("--width", type=int)
    ap.add_argument("--orders", type=int, default=3, help="how many orders the answers come in")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--film", help="a folder: a picture of each load every time the page changes")
    ap.add_argument("--verbose", action="store_true")
    sys.exit(asyncio.run(main(ap.parse_args())))
