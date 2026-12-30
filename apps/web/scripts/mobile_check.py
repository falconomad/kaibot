"""Mobile check for the v4 PRs (docs/design/mobile_first_v4.md). Dev-only.

At 375, 390 and 430 px (phone emulation) it fails on a page wider than the screen or a tap target under 44 px (inline
text links excepted), and at every width on a page that throws an uncaught error or shows under MIN_WORDS words (in
any step, an uncaught error fails the check). It also prints text under 12 px, tables wider than their box and layout shift, and measures
1280 and 1440 px for layout shift. It reuses the design audit's mock and measurements
(docs/design/audit_2026-11-16/tools): every request to the placeholder Supabase URL is answered from the mock, so no
production data, account or key is used.

    cd apps/web && VITE_SUPABASE_URL=http://localhost:54321 VITE_SUPABASE_PUBLISHABLE_KEY=mock npm run build
    python scripts/mobile_check.py --dist dist [--routes home,tape] [--widths 390] [--json out.json] [--interact]

--interact (v4 PR 2) also checks, at 390 px: the top bar is 97 px with the status strip under it, #1915 (80 px at 1280 and 1440; 105 px, two rows, with a
More menu at 820 and 1024, #1347); the tab bar has five 48 px items; every page
is reachable from the tab bar or More; the experiment sheet opens as a dialog with focus inside, closes on Escape and
returns focus; and with reduced motion on, nothing animates.

Text contrast (#265): axe-core's color-contrast rule runs on every page at every width; a failure fails the check.

The theme (#720): every page at every width is measured twice, with the device set to dark and to light (Settings'
Theme is System by default, so the device picks it; --themes dark limits it). Each must be drawn in that theme, set before the
first paint and never switched after it (no flash), with the browser bar's colour on the page colour. --interact also
checks Settings' Theme: a saved Dark or Light wins over the device, System chosen by keyboard follows the device, and
the device switching while the page is open switches the page.

The display name (#254): every page at every width fails if it shows the name wrongly in its text, its tab title or in
what a screen reader says. Wrong is the earlier name ("kaibot"), or today's name with a capital, written so or put in
capitals by CSS: it is always lowercase, as the first word of a sentence too (stakeholder, 16 Nov 2026). Text inside
<code> is a literal path or command and is not counted. --interact also checks the tab title, the logo in the header,
and that the favicon, the home-screen icon and the manifest load.

The clock: the check never reads the wall clock. Every page's clock, and the mock behind it, reads OPEN (a Thursday
at 12:40 in New York) or CLOSED (17:30 the same day), so a run gives the same answer at any hour and on any day.

--interact also checks the owner's notices of #724 (ticket 8.6), each visible at 375, 390 and 430 px with the engine
offline in market hours and the dashboard's copy behind: "last seen on <host>" (N6), the database-lag line (N7),
"Since you last looked" with its rows (N10), the price-source line in Home's details (N12), the halt reason as a chip
on Engine that opens a sheet with the engine's words, "How kaibo decides" from More, and with kb_overview failing at
the connection, "Can't reach kaibo's database" (N9).
--interact also loses the connection after Home has loaded (fourth audit M-1, M-2; #1279), at 360, 375, 390 and 430 px:
the database stops answering and the clock moves on 3 minutes, then the device goes offline. The strip that dates the
figures is on screen each time, and the header says the connection is lost, never "Not running", "Off" or "needs you".

--interact also checks the honest texts of the third audit (W-2, W-3, W-4, W-6), at 360, 375, 390 and 430 px, with a
book like the live one (six stocks without a stop order by design, 13% invested) and the engine blocking buys while
its `state` still says the entry window is open: the top bar's compact line is whole and amber ("Sell only · Open"),
its name and tooltip say the block in plain words (no code); under the chart's legend one line says how much is
invested and how much is cash and the hero says the pot against the same amount in SPY, without opening Details; the
"Next" line and the earnings card ("Report dates not listed in the calendar for 5 of your 6 holdings") fit; and "How kaibo decides" says the rule keeps no stop order at the broker.

--stress also puts the daily note (#311) at its worst on Home after the close: a long note, a long template fallback
with its reason, and text with nowhere to break (a link, a ticker list), on the card and in its sheet.

--stress also measures the live state (stakeholder, 19 Nov 2026), with the market open: /api/marks is answered from the
stress mock, so Home and Positions mark the crowded book at live prices. The freshness line ("Live · prices 4 s ago"),
six-digit values and gains, each row's change today and the position sheet must fit at 375, 390 and 430 px. Live
figures carry no freshness line (#604; stakeholder, 23 Nov 2026); a late one's line must fit on one line.

Not in CI (#673): a full run (--interact --stress) took about 4.5 minutes headless in one theme, because every page
waits a fixed 1.2-1.8 s for its motion and data to settle (65 page loads at five widths, then about 60 more for
--interact and --stress). With both themes (#720) it is 130 page loads before --interact: about 9 minutes (--themes
dark for the old run). That is over the 2 minutes a check may add to the web job. Run it before a PR that changes
layout. Third audit, W-18 (#887): it runs every night instead (.github/workflows/web-nightly.yml), with check:a11y and
check:pwa, and Home, Positions and Activity are also measured at 360x640 (SMALLEST). Mobile audit (4 Dec 2026): every
page is also measured at 320x568 (TINY), for horizontal overflow only.
"""
# ruff: noqa: E501  (the browser scripts in this file are JavaScript inside strings; a few lines run past 120)
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import mimetypes
import pathlib
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[3]
WEB = ROOT / "apps" / "web"
TOOLS = ROOT / "docs" / "design" / "audit_2026-11-16" / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import audit  # noqa: E402  (routes, init script, app and mock URLs)
import mock_data  # noqa: E402

PHONES = [(375, 812), (390, 844), (430, 932)]
# Third audit, W-18 (#887): the smallest phone, 360x640, for the three pages the owner reads most (Home, Positions,
# Activity); the header row was the only thing measured there before. The nightly job (.github/workflows/web-nightly.yml)
# runs this check, so a layout that breaks at 360 px is found without anyone remembering to run it.
SMALLEST = (360, 640)
SMALLEST_ROUTES = {"home", "trades", "tape"}  # audit.ROUTES names: Home, Positions (/trades), Activity (/tape)
# Mobile audit (owner, 4 Dec 2026): the narrowest phones (320 px: iPhone SE 1st gen, small Androids, a zoomed iPhone) on
# every route. At 320 the one-row header was 7 px too wide and every page scrolled sideways, and no size here caught it.
# Measured for horizontal overflow only (the owner's rule: no horizontal scroll at 320 px), so the run stays short.
TINY = (320, 568)
DESKTOP = [(1280, 800), (1440, 900)]

# The check's clock. No result may depend on when the check runs: Home shows the daily note only outside market hours
# and the engine's line changes at the open and the close, so a run at 14:00 New York failed where the same code passed
# at 03:00. Every page's clock reads one of these two instants, and the mock is built at the same instant.
OPEN = dt.datetime(2026, 11, 19, 17, 40, tzinfo=dt.UTC)    # a Thursday, 12:40 in New York: the market is open
CLOSED = dt.datetime(2026, 11, 19, 22, 30, tzinfo=dt.UTC)  # the same day, 17:30 in New York: after the close


# A page that throws or shows (almost) nothing is a failure, whatever else it measures. Settings rendered blank with a
# TypeError against this mock (the invite card read `invites.length` of the mock's catch-all answer) and the check
# passed, as a blank page has no overflow, no small tap target and no contrast failure; it only printed words=0.
# MIN_WORDS: with the mock the fewest words are the sign-in page's 25 and New run's 40 (every other page shows 75 or
# more); a page that threw shows none (React unmounts the whole tree), a half-drawn one a handful.
MIN_WORDS = 15
# Every uncaught error on any page of any context made by context() below, as "<path>: <message>" (read by main()).
PAGE_ERRORS: list[str] = []
# #738: since the error boundaries (src/components/ErrorBoundary.tsx), React catches a render error, so it is no
# pageerror and the header and nav keep the word count up. A boundary's fallback (role="alert" with data-part, the
# boundary's name) on the page is that error: it fails the page too.
BOUNDARY_JS = "() => [...document.querySelectorAll('[role=alert][data-part]')].map((e) => e.getAttribute('data-part'))"
# The words a person can read on the page (visible text, as innerText has it).
WORDS_JS = "() => ((document.body && document.body.innerText) || '').split(/\\s+/).filter((w) => /[A-Za-z0-9]/.test(w)).length"


def watch_errors(page, into: list[str]) -> list[str]:
    """Record every uncaught error on `page` (pageerror: an exception React did not catch, or any other) into `into`."""
    def on_error(e):
        if page.url.startswith("about:"):  # the init scripts run on the blank page before goto (no localStorage there)
            return
        path = page.url.split("://", 1)[-1].split("/", 1)[-1] if "://" in page.url else page.url
        into.append(f"/{path}: {str(e).splitlines()[0][:200]}")
    page.on("pageerror", on_error)
    return into


def alive(page, name: str, errors: list[str], fails: list[str], min_words: int = MIN_WORDS) -> int:
    """Fail if `page` threw (anything in `errors`, or an error boundary's fallback is shown) or shows fewer than
    `min_words` words. Returns the word count."""
    words = page.evaluate(WORDS_JS)
    if errors:
        fails.append(f"{name}: the page threw {len(errors)} error(s): {errors[:2]}")
    caught = page.evaluate(BOUNDARY_JS)
    if caught:
        fails.append(f"{name}: a render error was caught by the error boundary of {', '.join(caught)} (see the console)")
    if words < min_words:
        fails.append(f"{name}: only {words} words on the page (fewer than {min_words}): blank or not drawn")
    return words


def context(browser, at: dt.datetime, **kw):
    """A browser context whose clock reads `at` and stays there (timers and animations keep running). Every page in it
    records its uncaught errors in PAGE_ERRORS, so no step of the check can miss one."""
    kw.setdefault("service_workers", "block")  # #481: these checks read the pages, not the app shell's store
    ctx = browser.new_context(**kw)
    ctx.clock.set_fixed_time(at)
    ctx.on("page", lambda pg: watch_errors(pg, PAGE_ERRORS))
    return ctx


def signed_in(at: dt.datetime) -> str:
    """The init script of a signed-in session for the mock project, issued at `at`."""
    return "localStorage.setItem('sb-localhost-auth-token', JSON.stringify(" + json.dumps(mock_data.session_blob(at)) + "));"


def serve(mock, dist: pathlib.Path, now: dt.datetime):
    def handler(route):
        url = route.request.url
        if url.startswith(audit.SUPA):
            if "/rest/v1/rpc/" in url:
                fn = url.split("/rest/v1/rpc/")[1].split("?")[0]
                try:
                    args = json.loads(route.request.post_data or "{}")
                except ValueError:
                    args = {}
                body = json.dumps(mock.rpc(fn, args))
            else:
                body = json.dumps(mock_data.session_blob(now))
            return route.fulfill(status=200, content_type="application/json", body=body)
        if url.startswith(audit.APP):
            p = url[len(audit.APP):].split("?")[0].split("#")[0]
            marks = getattr(mock, "marks", None)
            if p == "/api/marks" and marks and marks():
                # the live marks function (api/marks.ts), answered from the mock; any other mock serves the page
                # below instead, as a deployment without the function does, and the app falls back
                return route.fulfill(status=200, content_type="application/json", headers={"cache-control": "no-store"}, body=json.dumps(marks()))
            f = dist / p.lstrip("/")
            if not (p != "/" and f.is_file()):
                f = dist / "index.html"
            kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            return route.fulfill(status=200, content_type=kind, body=f.read_bytes())
        return route.abort()
    return handler


def brand_name() -> str:
    """The display name, read from the one place it is written (src/brand/brand.ts)."""
    source = (WEB / "src" / "brand" / "brand.ts").read_text()
    return re.search(r'^export const BRAND = "([^"]+)";$', source, re.M).group(1)


# TINY: the page's width against the screen's, and the outermost elements past its right edge (fixed bars included: a
# fixed bar is as wide as the page it sits on, so it is never the cause and is left out)
TINY_JS = r"""() => { const vw = window.visualViewport ? Math.round(window.visualViewport.width) : innerWidth;
  const page = document.documentElement.scrollWidth;
  const past = [...document.body.querySelectorAll('*')].filter((e) => { const r = e.getBoundingClientRect();
    return r.width > 0 && r.right > vw + 1 && getComputedStyle(e).position !== 'fixed'; });
  const top = past.filter((e) => !past.includes(e.parentElement)).slice(0, 3)
    .map((e) => `${e.tagName.toLowerCase()}.${(e.getAttribute('class') || '').split(' ')[0]} (${Math.round(e.getBoundingClientRect().right)})`);
  return { over: page > vw + 1, page, who: top.join(', ') }; }"""


# Where the app's name is shown wrongly: the earlier name ("kaibot", in any case), today's name with a capital, or
# today's name put in capitals by CSS (text-transform). Read: the tab title, the page's text (hidden text included,
# <code> left out) and the attributes a person reads or hears. Text nodes are joined with a space, so a word never runs
# into its neighbour's. KAIBOT_SOMETHING in an engine message is an env var, not the name.
WRONG_NAME = r"""(brand) => {
  const literal = (n) => n.parentElement.closest('code, script, style');
  const skip = (n) => (literal(n) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT);
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, { acceptNode: skip });
  const anyCase = new RegExp(`\\b(?:kaibot|${brand})\\b`, 'gi');
  const around = (s, m) => s.slice(Math.max(0, m.index - 24), m.index + m[0].length + 24).trim();
  const wrong = (s) => [...s.matchAll(anyCase)].filter((m) => m[0] !== brand).map((m) => around(s, m));
  const words = [];
  const byCss = [];
  while (walk.nextNode()) {
    const node = walk.currentNode;
    words.push(node.nodeValue);
    const shape = getComputedStyle(node.parentElement).textTransform;
    if (shape !== 'none' && new RegExp(`\\b${brand}\\b`, 'i').test(node.nodeValue))
      byCss.push(`${node.nodeValue.trim().slice(0, 40)} (CSS text-transform: ${shape})`);
  }
  const said = [...document.querySelectorAll('[aria-label], [alt], [title], [placeholder]')]
    .flatMap((e) => ['aria-label', 'alt', 'title', 'placeholder'].map((a) => e.getAttribute(a) || ''));
  return [document.title, words.join(' ').replace(/\s+/g, ' '), ...said].flatMap(wrong).concat(byCss);
}"""


GLOW_LAYER = """() => { const st = getComputedStyle(document.body, '::before');
  return { signin: document.body.dataset.glow === 'signin', drawn: st.content !== 'none', position: st.position, z: st.zIndex, image: st.backgroundImage.slice(0, 4) }; }"""
# axe-core (dev dependency) checks text contrast on every page at every width: WCAG 2 AA, the color-contrast rule.
AXE = (WEB / "node_modules" / "axe-core" / "axe.min.js").read_text()
AXE_RUN = """async () => {
  const r = await axe.run(document, { runOnly: { type: 'rule', values: ['color-contrast'] }, resultTypes: ['violations'] });
  return r.violations.flatMap((v) => v.nodes.map((n) => `${n.target.join(' ')}: ${(n.any[0] || {}).message || v.help}`));
}"""


def check(page, name: str, w: int, metrics: str, fails: list[str]) -> dict:
    m = page.evaluate(metrics)
    # a link in a sentence of a closed fold has a box but is not drawn: nobody can see or tap it
    unseen = page.evaluate("[...document.querySelectorAll('a, button')].filter((e) => !e.checkVisibility()).map((e) => { const r = e.getBoundingClientRect(); return `${Math.round(r.width)}x${Math.round(r.height)}`; })")
    m["tapSmall"] = [t for t in m["tapSmall"] if t["text"] or f"{t['w']}x{t['h']}" not in unseen]
    layer = page.evaluate(GLOW_LAYER)
    # the blue glow is sign-in's alone (owner, 23 Dec 2026): there one fixed layer behind the page, elsewhere none
    if layer["drawn"] != layer["signin"] or (layer["signin"] and (layer["position"] != "fixed" or not layer["image"].startswith("url(") or layer["z"] != "-1")):
        fails.append(f"{name}@{w}: the glow is not a fixed layer on sign-in only: {layer}")
    page.evaluate(AXE)
    low = page.evaluate(AXE_RUN)
    if low:
        fails.append(f"{name}@{w}: {len(low)} text contrast failures (axe): {low[:2]}")
    wrong = page.evaluate(WRONG_NAME, brand_name())
    if wrong:
        fails.append(f"{name}@{w}: the name is shown wrongly (always lowercase {brand_name()!r}): {wrong[:3]}")
    phone = w <= 430
    row = {"page": name, "w": w, "overflow": m["docOverflow"], "offscreen": m["offscreen"][:3],
           "tap<44": len(m["tapSmall"]), "taps": m["tapSmall"], "text<12": m["smallWords"],
           "small_font": m["smallFont"],
           "tables_wider": sum(t["wider"] for t in m["tables"]), "cls": m["cls"], "header": m["headerH"],
           "words": m["foldWords"], "fold": m["foldText"]}
    if phone and m["docOverflow"]:
        fails.append(f"{name}@{w}: page wider than the screen ({m['docScrollWidth']} px)")
    if phone and m["tapSmall"]:
        fails.append(f"{name}@{w}: {len(m['tapSmall'])} tap targets under 44 px: {m['tapSmall'][:3]}")
    over = "YES" if m["docOverflow"] else "no"
    print(f"{name:13} {w:5}  overflow={over:3}  tap<44={len(m['tapSmall']):3}  text<12={m['smallWords']:4}  contrast={len(low)}  "
          f"tables-wider={row['tables_wider']}  cls={m['cls']:.3f}  words={m['foldWords']}", flush=True)
    return row


# Page map v6 (#1600, docs/design/page_map_v6.md section 2): every place is a tab, a row of More, or one tap inside
# its tab: Activity is a segment of Portfolio; the current rule's card and My lists are on Rules.
# The top bar's height with the status strip under it (#1915): 4 + 44 + 44 + 4 px and its line; 8 px sides on a tablet.
HEADER_PHONE, HEADER_TABLET = 97, 105

REACH = ["/", "/positions", "/activity", "/rule/rules", "/rule/lists", "/rule", "/safety", "/more", "/results", "/settings", "/how"]

# The name and the logo as the browser has them (#254): the tab title, the header, the manifest, and every icon the page
# and the manifest point to (each must load as an image of the size it claims).
BRAND_JS = r"""async () => {
  const img = (src) => new Promise((done) => {
    const i = new Image();
    i.onload = () => done([i.naturalWidth, i.naturalHeight]);
    i.onerror = () => done(null);
    i.src = src;
  });
  const href = (sel) => document.querySelector(sel)?.getAttribute('href') || null;
  const m = await fetch(href('link[rel=manifest]')).then((r) => r.json()).catch(() => null);
  const icons = {};
  for (const sel of ['link[rel=icon][type="image/svg+xml"]', 'link[rel=apple-touch-icon]'])
    icons[href(sel)] = !!(await img(href(sel)));
  for (const i of (m?.icons || [])) { const s = await img(i.src); icons[i.src] = !!s && `${s[0]}x${s[1]}` === i.sizes; }
  const symbol = document.querySelector('header.top .brand svg.logo-word');
  return {
    title: document.title,
    label: document.querySelector('header.top .brand')?.getAttribute('aria-label') || null,
    word: symbol?.getAttribute('aria-label') || null,
    // the wordmark's ten paths: in its own <svg>, or with the point, the arm and the leg in their idle layers beside it
    symbol: !!symbol && document.querySelectorAll('header.top .brand svg path').length === 10 && !document.querySelector('header.top .brand img'),
    logos: document.querySelectorAll('.logo').length,
    homeLabel: document.querySelector('meta[name=apple-mobile-web-app-title]')?.getAttribute('content') || null,
    manifest: m ? [m.name, m.short_name, m.display] : null,
    icons,
    ico: href('link[rel=icon][sizes]'),
  };
}"""


# The header's parts on a phone: sizes as drawn, tap areas, one row, and the logo's box against its drawn letters.
HEADER_JS = r"""() => {
  const h = (sel) => document.querySelector(sel).getBoundingClientRect();
  const logo = document.querySelector('header.top .logo');
  const drawn = logo.querySelector('g').getBoundingClientRect(), box = logo.getBoundingClientRect();
  const tops = [...document.querySelector('header.top').children].filter((e) => e.getBoundingClientRect().height > 0)
    .map((e) => Math.round(e.getBoundingClientRect().top + e.getBoundingClientRect().height / 2));
  return {
    logo: Math.round(box.height * 10) / 10,
    pill: Math.round(h('header.top .pill').height),
    chip: Math.round(h('header.top .engine-chip').height - 2 * parseFloat(getComputedStyle(document.querySelector('header.top .engine-chip'), '::before').top)),
    chipTap: Math.round(h('header.top .engine-chip').height),
    homeTap: Math.round(h('header.top .brand').height),
    rows: new Set(tops).size,
    hug: Math.round((Math.abs(drawn.width - box.width) + Math.abs(drawn.height - box.height)) * 10) / 10,
    // PAPER in line with the wordmark: px from its middle and its right edge, and its text size
    tagMid: Math.round((h('header.top .pill').top + h('header.top .pill').height / 2 - box.top - box.height / 2) * 10) / 10,
    tagGap: Math.round((h('header.top .pill').left - box.right) * 10) / 10,
    tagFont: parseFloat(getComputedStyle(document.querySelector('header.top .pill')).fontSize),
  };
}"""

# The logo's motion (docs/design/logo): which of its animations are running now.
LOGO_MOTION = "document.getAnimations().filter(a => /^kb-logo-/.test(a.animationName) && a.playState === 'running').map(a => a.animationName)"
# The idle motion (stakeholder, 24 Nov 2026; components/Logo.tsx IDLE): once the intro has ended, the point hops and the
# arm redraws, in turn, for as long as the page is up. Those two run on purpose; only the intro's three must not replay.
IDLE_MOTION = {"kb-logo-hop", "kb-logo-arm"}


# The theme (#720): every change of <html data-theme>, with whether anything could have been painted yet (a <body>, or a
# paint entry), so a page that paints in one theme and then switches (a flash) is caught. Installed before the page's
# own scripts. (Not timestamps: the check's fixed clock also stops performance.now().)
THEME_WATCH = """
window.__themes = [];
new MutationObserver(() => window.__themes.push([!!document.body || performance.getEntriesByType('paint').length > 0, document.documentElement.dataset.theme]))
  .observe(document, { subtree: true, attributes: true, attributeFilter: ['data-theme'] });
"""
THEME_JS = """() => ({ theme: document.documentElement.dataset.theme, scheme: getComputedStyle(document.documentElement).colorScheme,
  changes: window.__themes || [],
  bar: document.querySelector('meta[name=theme-color]')?.content, paper: getComputedStyle(document.documentElement).getPropertyValue('--paper').trim() })"""


def theme_ok(page, name: str, want: str, fails: list[str]) -> dict:
    """The page is drawn in `want`, set once before the first paint and never switched after it (no flash), and the
    browser bar's colour is the page colour."""
    t = page.evaluate(THEME_JS)
    late = [c[1] for c in t["changes"] if c[0]]
    if t["theme"] != want or t["scheme"] != want or late or not t["changes"] or t["bar"] != t["paper"]:
        fails.append(f"{name}: theme {t['theme']} (scheme {t['scheme']}), want {want}; set after the first paint: {late}; bar {t['bar']} on {t['paper']}")
    return t


def theme_choice(browser, dist: pathlib.Path, now: dt.datetime, session: str, fails: list[str]) -> None:
    """Settings' Theme (#720) at 390 px: a saved Dark or Light wins over the device from the first paint; choosing System
    by keyboard follows the device, and the device switching while the page is open switches the page."""
    for device, saved in [("dark", "light"), ("light", "dark")]:
        ctx = context(browser, now, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, color_scheme=device)
        ctx.add_init_script(session)
        ctx.add_init_script(THEME_WATCH)
        ctx.add_init_script(f"try {{ if (!sessionStorage.getItem('kb-check')) {{ localStorage.setItem('kb-theme', '{saved}'); sessionStorage.setItem('kb-check', '1'); }} }} catch (e) {{}}")
        ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/settings?s=appearance", wait_until="load")  # S7-26: Theme is under Appearance
        pg.wait_for_selector("#theme-h", timeout=8000)
        pg.wait_for_timeout(800)
        theme_ok(pg, f"settings, saved {saved} on a {device} device", saved, fails)
        picked = pg.evaluate("() => document.querySelector('[role=radiogroup][aria-labelledby=theme-h] [aria-checked=true]')?.textContent")
        pg.get_by_role("radio", name="System").focus()
        pg.keyboard.press("Space")
        pg.wait_for_timeout(300)
        now_theme = pg.evaluate("() => document.documentElement.dataset.theme")
        pg.emulate_media(color_scheme=saved)
        pg.wait_for_timeout(300)
        live = pg.evaluate("() => document.documentElement.dataset.theme")
        stored = pg.evaluate("() => localStorage.getItem('kb-theme')")
        pg.evaluate(AXE)
        low = pg.evaluate(AXE_RUN)
        print(f"theme setting: saved {saved}, device {device}: picked {picked!r}; System -> {now_theme}; device to {saved} -> {live}; stored {stored!r}; contrast {len(low)}")
        if picked != saved.capitalize() or now_theme != device or live != saved or stored is not None or low:
            fails.append(f"theme setting (saved {saved}, device {device}): picked {picked!r}, System -> {now_theme}, device switch -> {live}, stored {stored!r}, contrast {low[:2]}")
        ctx.close()


def interact(browser, dist: pathlib.Path, now: dt.datetime, session: str, fails: list[str]) -> None:
    def page(reduced: bool = False):
        ctx = context(browser, now, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                      reduced_motion="reduce" if reduced else "no-preference")
        ctx.add_init_script(session)
        ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("main > *")
        early = sorted(set(pg.evaluate(LOGO_MOTION)))
        pg.wait_for_timeout(1500)
        return ctx, pg, early

    ctx, pg, early = page()
    # The logo's motion: plays once as the header first shows, is over within a second and a half, and never again:
    # not on a tab change, and not when the header is drawn anew after New run.
    later = pg.evaluate(LOGO_MOTION)
    pg.click("nav.tabbar a[href='/positions']")
    pg.wait_for_timeout(120)
    on_tab = pg.evaluate(LOGO_MOTION)
    pg.wait_for_timeout(700)
    pg.evaluate("history.pushState({}, '', '/start'); dispatchEvent(new PopStateEvent('popstate'))")
    # F1 (#1911): the start page is the profile picker: four cards, kaibo default chosen; Next opens its sheet, which
    # (the mock has a run in progress) warns that a main run sells what the run holds.
    pg.wait_for_selector(".pf-cards [role=radio]")
    if pg.locator(".pf-cards [role=radio]").count() != 4:
        fails.append("the start page does not show the four profile cards")
    pg.get_by_role("button", name="Next", exact=True).click()
    pg.wait_for_selector("[role=dialog] .pf-foot")
    foot = pg.inner_text("[role=dialog] .pf-foot")  # this mock has no booked close: "sells everything it holds" (#1971)
    if not any(w in foot for w in ("sells all", "ends your current run", "sells everything it holds and ends that run")):
        fails.append("a main run started with a run in progress does not say what it sells")
    on_start = pg.evaluate(LOGO_MOTION)
    pg.evaluate("history.pushState({}, '', '/'); dispatchEvent(new PopStateEvent('popstate'))")
    pg.wait_for_selector("nav.tabbar")
    pg.wait_for_timeout(120)
    on_back = pg.evaluate(LOGO_MOTION)
    print("logo motion: at first paint", early, "| after 1.5 s", later, "| tab change", on_tab, "| New run", on_start, "| back", on_back)
    if early != ["kb-logo-draw", "kb-logo-pop", "kb-logo-pulse"]:
        fails.append(f"the logo's load motion did not play at first paint: {early}")
    intro = [sorted(set(m) - IDLE_MOTION) for m in (later, on_tab, on_start, on_back)]
    if any(intro):
        fails.append(f"the logo's load motion played again: after 1.5 s {intro[0]}, tab change {intro[1]}, New run {intro[2]}, back {intro[3]}")
    if set(later) != IDLE_MOTION or set(on_back) != IDLE_MOTION:
        fails.append(f"the logo's idle motion (the hop and the arm) is not running after the intro: after 1.5 s {later}, back {on_back}")
    still = pg.evaluate("document.querySelectorAll('.logo-moving, .logo clipPath, .logo-pulse').length")
    if still:
        fails.append(f"the logo keeps {still} motion parts after it has finished")
    pg.wait_for_timeout(600)
    # The name is written once, in src/brand/brand.ts; the built app must show that name and no other.
    name = brand_name()
    brand = pg.evaluate(BRAND_JS)
    # Playwright never lets a favicon.ico request through, so that one file is read from the build instead.
    ico = dist / str(brand["ico"]).split("?")[0].lstrip("/")
    brand["icons"][brand["ico"]] = ico.is_file() and ico.read_bytes()[:4] == b"\x00\x00\x01\x00"
    print("name:", brand)
    if (brand["title"], brand["label"], brand["word"]) != (f"{name} · paper", f"{name} home", name):
        fails.append(f"the name: tab title {brand['title']!r}, header link {brand['label']!r}, word {brand['word']!r}")
    if not brand["symbol"] or brand["logos"] != 1:
        fails.append(f"the header logo: symbol drawn={brand['symbol']}, logos={brand['logos']}")
    # "standalone" since the app became installable (src/brand/assets.ts; scripts/pwa_check.mjs requires it)
    if brand["manifest"] != [name, name, "standalone"] or brand["homeLabel"] != name:
        fails.append(f"the manifest or home-screen label: {brand['manifest']}, {brand['homeLabel']!r}")
    if len(brand["icons"]) < 6 or not all(brand["icons"].values()):
        fails.append(f"an icon is missing or does not load at its size: {brand['icons']}")
    header = pg.evaluate("Math.round(document.querySelector('header.top').getBoundingClientRect().height)")
    tabs = pg.evaluate("[...document.querySelectorAll('nav.tabbar a')].map(a => [a.textContent.trim(), "
                       "Math.round(a.getBoundingClientRect().height)])")
    print("header", header, "px; tabs", tabs)
    # #1915 (Product, 22 Dec 2026): two rows below 1100 px: the logo, PAPER and the run switcher, then the status strip
    if header != HEADER_PHONE:
        fails.append(f"top bar is {header} px on a phone (want {HEADER_PHONE}: one row and the status strip)")
    hdr = pg.evaluate(HEADER_JS)
    print("header parts:", hdr)
    if not 19.5 <= hdr["logo"] <= 20.5 or hdr["pill"] != 18 or hdr["chip"] != 36 or hdr["chipTap"] < 44 or hdr["homeTap"] < 44:
        fails.append(f"header parts on a phone (logo 20, Paper 18, chip 36 drawn and 44 to tap, home link 44): {hdr}")
    # the approved prototype (22 Dec 2026): PAPER in line with the logo, vertically centred, 8 px after it
    if abs(hdr["tagMid"]) > 2 or not 7 <= hdr["tagGap"] <= 9 or hdr["tagFont"] < 12:
        fails.append(f"PAPER is in line with the logo: centred on it within 2 px, 8 px after it, text 12 px or more: {hdr}")
    if hdr["rows"] != 2 or abs(hdr["hug"]) > 0.5:
        fails.append(f"header: one row and the status strip, and the logo's box must hug its letters: {hdr}")
    if [t[0] for t in tabs] != ["Home", "Portfolio", "Rules", "Safety", "More"] or any(t[1] < 48 for t in tabs):
        fails.append(f"tab bar: {tabs}")
    links = set(pg.evaluate("[...document.querySelectorAll('nav.tabbar a')].map(a => a.getAttribute('href'))"))
    pg.click("nav.tabbar a[href='/more']")
    pg.wait_for_selector(".more-pages")
    links |= set(pg.evaluate("[...document.querySelectorAll('.more-pages a')].map(a => a.getAttribute('href'))"))
    for tab, first in (("/positions", ".row"), ("/rule/rules", "a[href='/rule']")):
        pg.click(f"nav.tabbar a[href='{tab}']")
        with contextlib.suppress(Exception):  # not there: reported below as not reachable
            pg.wait_for_selector(f"main {first} >> visible=true", timeout=8000)
        links |= set(pg.evaluate("[...document.querySelectorAll('main a')].filter(a => a.offsetParent).map(a => a.getAttribute('href'))"))
    missing = [r for r in REACH if r not in links]
    print("reachable on a phone:", sorted(r for r in REACH if r in links))
    if missing:
        fails.append(f"not reachable on a phone: {missing}")
    pg.click("nav.tabbar a[href='/']")
    pg.wait_for_timeout(800)
    btn = pg.locator(".status-row.exp, .status-row.info, .exp-btn").first
    if btn.count():
        btn.click()
        pg.wait_for_selector("[role=dialog]")
        pg.wait_for_timeout(400)
        inside = pg.evaluate("!!document.activeElement.closest('[role=dialog]')")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        gone = pg.locator("[role=dialog]").count() == 0
        back = pg.evaluate("!!document.activeElement && document.activeElement.matches('.status-row, .exp-btn')")
        print("sheet: focus inside", inside, "closed on Escape", gone, "focus returned", back)
        if not (inside and gone and back):
            fails.append(f"sheet: focus inside={inside} closed={gone} focus back={back}")
    else:
        fails.append("no experiment row on Home to open the sheet")
    ctx.close()
    # Landing from the emailed sign-in link (/?from=signin, then signed in): Home is plain and the marker leaves the address.
    ctx = context(browser, now, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    ctx.add_init_script(session)
    ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
    pg = ctx.new_page()
    pg.goto(audit.APP + "/?from=signin", wait_until="load")
    pg.wait_for_selector("nav.tabbar")
    pg.wait_for_timeout(300)
    landed = pg.evaluate("[document.body.dataset.glow, getComputedStyle(document.body, '::before').content, location.search]")
    print("sign-in landing:", landed)
    if landed[0] != "home" or landed[1] != "none" or "from=" in landed[2]:
        fails.append(f"Home after a sign-in still has the glow or the marker: {landed}")
    ctx.close()
    ctx, pg, early = page(reduced=True)
    running = pg.evaluate("document.getAnimations().filter(a => a.playState === 'running').length")
    paths = pg.evaluate("document.querySelectorAll('header.top .logo path').length")
    print("reduced motion: running animations", running, "| logo motion at first paint", early, "| logo paths", paths)
    if running or early or paths != 10:
        fails.append(f"reduced motion: {running} animations run, the logo moved {early}, or its mark is not whole ({paths} paths)")
    ctx.close()
    # 1280 and 1440 px: the header is one 80 px row, the wordmark 40 px, with the mock's halt chip in it (#673).
    for w, h in DESKTOP:
        ctx = context(browser, now, viewport={"width": w, "height": h})
        ctx.add_init_script(session)
        ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("main > *")
        pg.wait_for_timeout(1200)
        wide = pg.evaluate("[Math.round(document.querySelector('header.top').getBoundingClientRect().height), "
                           "Math.round(document.querySelector('header.top .logo').getBoundingClientRect().height), "
                           "!!document.querySelector('header.top .ts-chip.red')]")
        print(f"{w} px: header", wide[0], "px, wordmark", wide[1], "px, halt chip", wide[2])
        if wide != [80, 40, True]:
            fails.append(f"at {w} px the header is {wide[0]} px and the wordmark {wide[1]} px, halt chip {wide[2]} (want 80, 40 and the chip)")
        ctx.close()
    # #1347 (page_map_v6.md section 3): at 820 and 1024 px the header is one row and the status strip under it (#1915), Results is in More ▾, and the menu opens, takes focus and closes on Escape with focus back on its button.
    for w in (820, 1024):
        ctx = context(browser, now, viewport={"width": w, "height": 1000})
        ctx.add_init_script(session)
        ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("main > *")
        pg.wait_for_timeout(800)
        tab = pg.evaluate("""(() => { const hd = document.querySelector('header.top'); const kids = [...hd.children].filter((e) => e.getBoundingClientRect().height > 0);
          const tops = new Set(kids.map((e) => Math.round(e.getBoundingClientRect().top / 8)));
          return [Math.round(hd.getBoundingClientRect().height), tops.size, hd.scrollWidth <= hd.clientWidth + 1,
            !!document.querySelector('header.top .nav-more button[aria-haspopup=menu]')]; })()""")
        pg.click("header.top .nav-more button")
        opened = pg.evaluate("[document.activeElement?.getAttribute('role'), [...document.querySelectorAll('.navmenu-pop [role=menuitem]')].map((e) => e.textContent.trim())]")
        pg.keyboard.press("Escape")
        back = pg.evaluate("document.activeElement?.closest('.nav-more') !== null && !document.querySelector('.navmenu-pop')")
        print(f"{w} px: header", tab[0], "px,", tab[1], "row(s), fits", tab[2], "| More menu", opened, "escape returns focus", back)
        if tab[0] != HEADER_TABLET or tab[1] != 2 or not tab[2] or not tab[3] or opened[0] != "menuitem" or opened[1] != ["Results"] or not back:
            fails.append(f"at {w} px the header is {tab[0]} px in {tab[1]} rows (want {HEADER_TABLET} px: one row and the status strip), fits {tab[2]}; More menu {opened}, focus back {back}")
        ctx.close()
    # 360x640, the smallest phone (25 Nov 2026, the 37.5 and 50 px logos): the header is one row and the status strip with nothing past
    # its edge, the halt chip in it, and sign-in's card, its button included, fits the screen with no scroll.
    for path, signed in (("/", True), ("/", False)):
        ctx = context(browser, now, viewport={"width": 360, "height": 640}, is_mobile=True, has_touch=True)
        if signed:
            ctx.add_init_script(session)
        ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + path, wait_until="load")
        pg.wait_for_selector("main > *, .center")
        pg.wait_for_timeout(1200)
        if signed:
            hdr = pg.evaluate(HEADER_JS)
            top = pg.evaluate("(() => { const t = document.querySelector('header.top'); const r = t.getBoundingClientRect(); "
                              "return [Math.round(r.height), t.scrollWidth > t.clientWidth, Math.max(...[...t.children].map((e) => e.getBoundingClientRect().right)), "
                              "!!t.querySelector('.ts-chip.red'), (() => { const l = t.querySelector('.ts-chip .trading-tl'); return !!l && l.scrollWidth <= l.clientWidth; })(), "
                              # 27 Nov 2026: the compact line ("Sell only · After"), whole, never the reason cut off
                              # #887: a piece kept only for the accessible name (1 px, clipped) counts as not shown
                              # 22 Dec 2026: while the red line under the header says the halt, the strip says only "Market open" (.trading-mk)
                              "(() => { const c = t.querySelector('.ts-chip'); const d = (s) => { const e = c.querySelector(s); "
                              "return e.getBoundingClientRect().width <= 1 ? 'none' : getComputedStyle(e).display; }; "
                              "return c.scrollWidth <= c.clientWidth && d('.trading-reason') === 'none' && (d('.trading-mk') !== 'none' || (d('.trading-tl') !== 'none' && d('.trading-st') !== 'none')); })()]; })()")
            print("360 px: header", top, hdr)
            if hdr["rows"] != 2 or top[0] != HEADER_PHONE or top[1] or top[2] > 344 or not top[3] or not top[4] or not top[5] or not 19.5 <= hdr["logo"] <= 20.5:
                fails.append(f"at 360 px the header must be one row and the status strip, {HEADER_PHONE} px, inside 360 - 16 px, with the 20 px logo and the halt chip, its compact line whole: {top}, {hdr}")
        else:
            fit = pg.evaluate("(() => { const b = document.querySelector('.center form button').getBoundingClientRect(); "
                              "return [Math.round(document.documentElement.scrollHeight), innerHeight, Math.round(b.bottom * 10) / 10, "
                              "Math.round(document.querySelector('.center .logo').getBoundingClientRect().height * 10) / 10]; })()")
            print("360x640 sign-in: page height, screen, button bottom, logo", fit)
            if fit[0] > fit[1] or fit[2] > fit[1] or fit[3] != 50:
                fails.append(f"at 360x640 sign-in must fit with no scroll and a 50 px logo: {fit}")
        ctx.close()


class OwnerNotesMock(mock_data.Mock):
    """#724: the engine last beat ten minutes ago (offline in market hours) from a named Mac, and its copy is behind."""

    def heartbeat(self):
        rows = super().heartbeat()
        for r in rows:
            if r["process"] == "engine":
                r["ts"] = mock_data.iso(self.now - dt.timedelta(minutes=10))
                r["detail"] = {**r["detail"], "replication": {"backlog_alarm": True, "pending": 412}}
        return rows


class HonestMock(mock_data.Mock):
    """Third audit (W-2, W-3, W-4, W-6): the book of 27 Nov 2026 as production had it. Six stocks of a rule that sells by
    its list (`stop_state: none_by_design`, no stop order), 13% of the pot invested after nine sessions, a calendar with
    a date for one of the six, and an engine that blocks buys (a daily-data check) while `state` says "trading"."""
    HELD = [("ABBV", 5, 286.16, 291.55), ("APA", 26, 45.54, 46.055), ("BBY", 23, 100.32, 104.13), ("BIIB", 11, 251.48, 263.68),
            ("PFE", 59, 28.07, 28.48), ("TMO", 4, 692.95, 682.21)]
    CLOSES = [95000, 95000, 94997.26, 94812.37, 94725.87, 94839.12, 95222.38, 95168.21, 95208.75]
    SPY = [-0.013967, -0.012294, -0.009749, -0.026762, -0.037854, 0.035943, -0.005552, -0.001052, 0.014427]

    def __init__(self, scenario: str, now: dt.datetime):
        super().__init__(scenario, now)
        self.days = self.days[-len(self.CLOSES):]
        self.run = {**self.run, "amount_usd": "95000", "peak_equity": "95303.71", "started_on": str(self.days[0])}
        self.daily = [{"session": str(d), "pnl": "0", "pnl_venue": "0", "pnl_shadow": "0", "spy_ret": r, "cash_ret": 0.0001, "trades": 0}
                      for d, r in zip(self.days, self.SPY, strict=True)]

    def heartbeat(self):
        last = str(self.days[-1])
        detail = {"state": "trading", "minute": 190, "host": "kai-macbook.local", "lease": "ok", "account_clean": True, "entries_today": 0, "halted": False,
                  "code_sha": "06b4ad8", "next_open": mock_data.iso(self.now + dt.timedelta(hours=18)), "scan": None,
                  # the engine's own report (#446): buys are blocked, whatever `state` says
                  "trading_state": "reducing_only", "entry_block": "data_check",
                  "entry_block_why": f"data check benchmark_bar_missing SPY: no daily bar for {last}",
                  "experiments": [{"strategy": "trend_momentum", "label": "Experiment: failed the ten-year test", "evidence": "failed_gate_b",
                                   "experiment": True, "real_money": False, "level": "balanced", "max_exposure_pct": 100, "retire_drawdown_pct": 27}],
                  "multi_day": {"book": "open", "note": "", "exits": {"trend_momentum": "target_list"}, "rules": {"trend_momentum": {
                      "retired": False, "note": None, "exit": "target_list", "last_decision": last, "waiting": None,
                      "standing": {"state": "due", "decided": last, "fill_session": str(self.today), "sent_on": None}}}}}
        return [{"process": "engine", "ts": mock_data.iso(self.now - dt.timedelta(seconds=6)), "detail": detail},
                {"process": "watchdog", "ts": mock_data.iso(self.now - dt.timedelta(seconds=20)), "detail": {"state": "watching", "engine_heartbeat_age_s": 6}}]

    def overview(self, run_id):
        return {"run": self.run, "daily": self.daily, "heartbeat": self.heartbeat(), "pending_commands": [], "ledger": None,
                "today": {"trades": 0, "pnl": 0}, "segments": [{"level": "balanced", "from_session": str(self.days[0])}], "halts_today": []}

    def rpc(self, fn: str, a: dict):
        last = str(self.days[-1])
        if fn == "kb_book":
            return {"run_id": 1, "session": last,
                    "mtm": {"ts": mock_data.iso(self.now - dt.timedelta(hours=20)), "at_close": True, "cash": 82848.94, "invested": 12359.81, "equity": 95208.75,
                            "equity_reported": 95208.75, "start_equity": 95168.21, "prev_close_equity": 95168.21, "open_equity": None, "dividends_to_date": 0},
                    "positions": [{"rule": "trend_momentum", "symbol": s, "qty": q, "avg_cost": c, "last": m, "mark": m, "opened_session": str(self.days[2]),
                                   "dividends": 0, "stop": None, "stop_state": "none_by_design", "exit": "target_list"} for s, q, c, m in self.HELD],
                    "exposure": {"gross": 0.1298, "overnight": 0.1298, "cap": None, "by_rule": [{"rule": "trend_momentum", "value": 12359.81, "share": 0.1298}]},
                    "reconciled": {"ok": True, "ts": mock_data.iso(self.now - dt.timedelta(hours=20)), "positions": {}, "cash_diff": 0}}
        if fn == "kb_equity_series":
            return [{"session": str(d), "close_equity": e, "marked": True, "gross": 0.13 if i > 1 else 0} for i, (d, e) in enumerate(zip(self.days, self.CLOSES, strict=True))]
        if fn == "kb_upcoming_earnings":  # asked for 90 days: the calendar has a date for two of the six stocks held
            # #1332 a (web8, 14 Dec): Home shows the card only when a held stock reports inside 30 days, so ABBV reports
            # in 12 days; PFE's date is past the window and the other four have none (W-6: named, never cleared)
            return {"as_of": mock_data.iso(self.now), "today": str(self.today), "source": "alphavantage", "fetched_at": mock_data.iso(self.now - dt.timedelta(hours=7)),
                    "items": [{"symbol": "ABBV", "report_date": str(self.today + dt.timedelta(days=12)), "days_until": 12, "report_time": "pre-market",
                               "estimate": "2.35", "currency": "USD"},
                              {"symbol": "PFE", "report_date": str(self.today + dt.timedelta(days=65)), "days_until": 65, "report_time": "pre-market",
                               "estimate": "0.61", "currency": "USD"}]}
        if fn == "kb_trades":
            return {"total": 0, "rows": []}
        return super().rpc(fn, a)


# #1328 (UI-10), src/components/DailyNote.tsx noteWords: the page shows the engine's template note with the rule's plain
# name for a code at the start of a sentence, "Pot" for "Book: equity" and every dollar amount with two decimals. The
# same three rewrites here, so the sheet is checked against the whole note as the page must show it.
NOTE_RULES = {"trend_momentum": "Trend momentum"}


def note_words(text: str) -> str:
    text = re.sub(r"(^|\.\s+)([a-z][a-z0-9]*(?:_[a-z0-9]+)+):\s", lambda m: f"{m[1]}{NOTE_RULES[m[2]]}: ", text)
    text = re.sub(r"\bBook: equity\b", "Pot", text)
    return re.sub(r"\$(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?",
                  lambda m: f"${m[1]}{'.00' if not m[2] else m[2] + '0' if len(m[2]) == 2 else m[2]}", text)


HONEST_JS = r"""() => { const t = document.querySelector('header.top'), c = t.querySelector('.ts-chip');
  const d = (s) => { const e = c.querySelector(s); return e ? (e.getBoundingClientRect().width <= 1 ? 'none' : getComputedStyle(e).display) : null; };
  const box = (s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return { text: e.innerText.replace(/\s+/g, ' ').trim(), lines: Math.round(r.height / parseFloat(cs.lineHeight)), inside: r.width > 0 && r.left >= -1 && r.right <= innerWidth + 1,
      hidden: cs.display === 'none' || cs.visibility === 'hidden' || !!e.closest('details:not([open])') }; };
  const shown = [...c.querySelectorAll('.trading-line > *')].filter((e) => getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().width > 1 && !e.matches('.sr-only, .trading-dot')).map((e) => e.textContent).join('');
  return { rows: Math.round(t.getBoundingClientRect().height), headerWide: t.scrollWidth > t.clientWidth, chipWhole: c.scrollWidth <= c.clientWidth,
    chipRight: Math.round(c.getBoundingClientRect().right), tone: [...c.classList].filter((x) => ['ok', 'calm', 'warn', 'red'].includes(x))[0] || null,
    compact: shown, reason: d('.trading-reason'), name: (() => { const x = c.cloneNode(true); x.querySelectorAll('[aria-hidden="true"]').forEach((n) => n.remove()); return x.textContent.replace(/\s+/g, ' ').trim(); })(), tip: c.getAttribute('title'),
    caption: box('.chart-caption'), same: box('.home-same'), next: box('.home-next'), nextFull: (document.querySelector('.home-next .next-full')?.textContent || '').trim(),
    nextShort: (() => { const e = document.querySelector('.home-next .next-short'); if (!e) return null; const r = e.getBoundingClientRect(), p = e.parentElement.getBoundingClientRect();
      return { text: e.innerText.trim(), whole: r.width > 1 && r.left >= p.left - 1 && r.right <= p.right + 1, lines: e.getClientRects().length }; })(), earnings: [...document.querySelectorAll('.er p.er-empty')].map((e) => e.innerText.trim()), erRows: [...document.querySelectorAll('.er .er-row')].map((e) => e.innerText.replace(/\s+/g, ' ').trim()),
    erInside: (() => { const e = document.querySelector('.er'); if (!e) return null; const r = e.getBoundingClientRect(); return r.right <= innerWidth + 1 && e.scrollWidth <= e.clientWidth + 1; })(),
    overflow: document.documentElement.scrollWidth > innerWidth + 1, w: innerWidth }; }"""


def honest_texts(browser, dist: pathlib.Path, now: dt.datetime, session: str, fails: list[str]) -> None:
    """Third audit, W-2, W-3, W-4 and W-6 on phones, the smallest (360 px) included. See the module's notes."""
    for w, h in [(360, 640)] + PHONES:
        ctx = context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(session)
        ctx.route("**/*", serve(HonestMock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("main > *")
        with contextlib.suppress(Exception):  # the earnings card is in a lazy chunk: measured below, missing or not
            pg.wait_for_selector(".er", timeout=6000)
        pg.wait_for_timeout(1500)
        m = pg.evaluate(HONEST_JS)
        print(f"honest texts {w}: {json.dumps(m, ensure_ascii=False)}")
        bad = []
        # W-3: the compact line of #823, whole in the status strip, saying the block and never "Buying"
        want = "Selling only · Open" if w > 420 else "Sell only · Open"
        if m["rows"] != HEADER_PHONE or m["headerWide"] or not m["chipWhole"] or m["chipRight"] > w - 8 or m["reason"] != "none" or m["compact"] != want or m["tone"] != "warn":
            bad.append(f"the top bar's line must read {want!r}, whole, amber, in the strip under the top bar: {m['compact']!r}, tone {m['tone']}, rows {m['rows']}, whole {m['chipWhole']}")
        # the strip also dates the figures: "· as of 18:40" at its end (approved prototype, 22 Dec 2026)
        if not re.fullmatch(r"Trading: Selling only — daily prices failed a check \(needs you\)( · as of \d\d:\d\d( [AP]M)?)?", m["name"]) or "The check that failed: SPY's daily price for the last session has not arrived." not in (m["tip"] or ""):
            bad.append(f"the chip's name and tooltip must say the block in plain words: {m['name']!r} / {m['tip']!r}")
        if re.search(r"_|Buying|nothing blocks|no new entries", f"{m['name']} {m['tip']} {m['compact']} {(m['next'] or {}).get('text', '')}"):
            bad.append(f"an engine code or the old all-clear is on the page: {m['name']!r} / {m['tip']!r} / {m['next']}")
        nx = m["next"]
        # the whole sentence for a screen reader and, on the screen, one whole line that still says that buys are on hold (W11-3)
        short = m["nextShort"]
        if not short or not short["whole"] or short["lines"] != 1 or not re.fullmatch(r"Next: any orders today, \d\d:\d\d( ET)?; buys on hold", short["text"]):
            bad.append(f"the 'Next' line's short words: {short}")
        if not nx or nx["hidden"] or not nx["inside"] or not re.fullmatch(r"Next: any orders go out today at 15:50 ET( \(\d\d:\d\d your time\))?; buys on hold, daily prices failed a check", m["nextFull"]):
            bad.append(f"the 'Next' line: {nx}")
        # W-4: next to the comparison (the chart's legend), without opening Details, on one line
        # (#1331, web4: the dotted line is now the same amount in SPY, so the line no longer says SPY is fully invested)
        cap = m["caption"]
        if not cap or cap["hidden"] or not cap["inside"] or cap["lines"] != 1 or cap["text"] != "13% invested, 87% cash":
            bad.append(f"the invested and cash line under the legend: {cap}")
        # #882: the same-amount figure in the hero, on a phone, without opening Details
        same = m["same"]
        if not same or same["hidden"] or not same["inside"] or not re.fullmatch(r"(Ahead of|Behind) the same amount in SPY by \$[\d,]+\.\d\d", same["text"]):
            bad.append(f"the same-amount line in the hero: {same}")
        # W-6: what the calendar knows (ABBV inside 30 days; PFE later, so not listed as soon), and which holdings it has
        # no data for. With a row in the list the card does not add the "no report in the next 30 days" line (clearText).
        rows = m["erRows"] or []
        if len(rows) != 1 or not rows[0].startswith("ABBV") or "in 12 days" not in rows[0] or "PFE" in " ".join(rows) \
                or m["earnings"] != ["Report dates not listed in the calendar for 4 of your 6 holdings: APA, BBY, BIIB, TMO. A report may be near."] \
                or not m["erInside"]:
            bad.append(f"the earnings card: {rows}, {m['earnings']}, inside {m['erInside']}")
        if m["overflow"]:
            bad.append("Home is wider than the screen")
        # W-2: the page that said "Every holding has a safety stop at the broker"
        pg.goto(audit.APP + "/how", wait_until="load")
        pg.wait_for_selector("main h1")
        pg.wait_for_timeout(900)
        # the clean Help (22 Dec 2026): the seven steps are rows, each with its whole text in a sheet
        text = pg.evaluate("document.querySelector('main').innerText.replace(/\\s+/g, ' ')")
        six = pg.get_by_role("button", name=re.compile(r"^6\. This rule keeps no stop order at the broker"))
        said = ""
        if six.count():
            six.first.click()
            pg.wait_for_selector("[role=dialog]")
            pg.wait_for_timeout(400)
            said = pg.evaluate("document.querySelector('[role=dialog]').innerText.replace(/\\s+/g, ' ')")
        if "keeps no stop order at the broker for the 6 stocks it holds now" not in said or pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
            bad.append(f"How kaibo decides, step 6: {said[:160]!r}, or Help is wider than the screen")
        if re.search(r"Every holding has|safety stop|stop order waiting at the broker", f"{text} {said}"):
            bad.append("How kaibo decides still claims a stop order for every holding")
        fails.extend(f"honest texts at {w} px: {b}" for b in bad)
        ctx.close()


class DbDownMock(mock_data.Mock):
    """#724 N9: kb_overview cannot reach the database (PostgREST's 503, PGRST002)."""
    FAIL = {"kb_overview"}


def serve_failing(mock, dist: pathlib.Path, now: dt.datetime):
    inner = serve(mock, dist, now)
    fail = getattr(mock, "FAIL", set())

    def handler(route):
        url = route.request.url
        if url.startswith(audit.SUPA) and "/rest/v1/rpc/" in url and url.split("/rest/v1/rpc/")[1].split("?")[0] in fail:
            return route.fulfill(status=503, content_type="application/json",
                                 body=json.dumps({"code": "PGRST002", "message": "Could not query the database for the schema cache. Retrying.", "details": None, "hint": None}))
        return inner(route)
    return handler


NOTE_TEXTS = {
    "N6 last seen": "last seen on kai-macbook.local",
    "N7 lag": "kaibo's record is ahead of this screen",
    "N10 since": "Since you last looked",
    "N12 price source": "Live prices are from one exchange (IEX)",
}


def owner_notes(browser, dist: pathlib.Path, now: dt.datetime, session: str, fails: list[str]) -> None:
    at = int((now - dt.timedelta(hours=8)).timestamp() * 1000)
    look = f"localStorage.setItem('kb.lastLook.1', JSON.stringify({{ at: {at} }}));"
    for w, h in PHONES:
        ctx = context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(session)
        ctx.add_init_script(look)
        ctx.route("**/*", serve(OwnerNotesMock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("main > *")
        pg.wait_for_timeout(1500)
        pg.click("details.home-details summary")
        pg.wait_for_timeout(300)
        seen = {k: pg.evaluate("(t) => { const r = [...document.querySelectorAll('main *')].find((e) => e.children.length === 0 && e.innerText && e.innerText.includes(t)) "
                               "|| [...document.querySelectorAll('main p, main span, main a, main b, main h2')].find((e) => e.innerText && e.innerText.includes(t)); "
                               "if (!r) return null; const b = r.getBoundingClientRect(); return b.width > 0 && b.height > 0 && b.right <= innerWidth + 1; }", t)
                for k, t in NOTE_TEXTS.items()}
        rows = pg.evaluate("[...document.querySelectorAll('.since-row')].map((a) => [a.innerText.trim(), Math.round(a.getBoundingClientRect().height), a.getAttribute('href')])")
        over = pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
        print(f"owner notes {w}: {seen} | since rows {rows} | overflow {over}")
        missing = [k for k, v in seen.items() if not v]
        if missing or over:
            fails.append(f"#724 at {w} px: not visible on Home: {missing}, overflow={over}")
        if not rows or any(r[1] < 44 for r in rows):
            fails.append(f"#724 at {w} px: 'Since you last looked' rows missing or under 44 px: {rows}")
        elif rows[0][2] and rows[0][2].startswith("/activity"):
            pg.click(".since-row >> nth=0")
            pg.wait_for_timeout(1200)
            if not pg.locator("[role=dialog]").count() and "/activity" not in pg.url:
                fails.append(f"#724 at {w} px: the first 'Since you last looked' row did not open Activity")
        pg.goto(audit.APP + "/safety", wait_until="load")
        pg.wait_for_selector("main > *")
        pg.wait_for_timeout(1200)
        # the engine is offline here, so the trading line carries no halt: the chips are in "Recent halts"
        pg.click("button.lc-row:has-text('Technical details')")
        pg.wait_for_timeout(400)
        chip = pg.locator(".halt-chip:visible").first
        if not chip.count():
            fails.append(f"#724 at {w} px: no halt chip on Engine")
        else:
            tap = round(chip.bounding_box()["height"])
            chip.click()
            pg.wait_for_selector("[role=dialog]")
            pg.wait_for_timeout(400)
            said = pg.evaluate("document.querySelector('[role=dialog]').innerText")
            wide = pg.evaluate("(() => { const d = document.querySelector('[role=dialog]'); return d.scrollWidth > d.clientWidth + 1 || d.getBoundingClientRect().right > innerWidth + 1; })()")
            print(f"halt chip {w}: tap {tap} px, sheet wide={wide}: {said[:90]!r}")
            if tap < 44 or "In the engine's words" not in said or wide:
                fails.append(f"#724 at {w} px: halt chip tap {tap} px, sheet {said[:60]!r}, wide={wide}")
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(400)
        lag = pg.evaluate("document.body.innerText.includes(\"kaibo's record is ahead of this screen\")")
        pg.locator("main .safety-state button").first.click()  # the status card: its sheet names the machine (22 Dec 2026)
        pg.wait_for_selector("[role=dialog] .last-seen", timeout=5000)
        engine_seen = lag and pg.evaluate("document.querySelector('[role=dialog]').innerText.includes('Last seen on kai-macbook.local')")
        if not engine_seen:
            fails.append(f"#724 at {w} px: Engine does not say last seen on and the lag")
        pg.goto(audit.APP + "/more", wait_until="load")
        pg.wait_for_selector(".more-pages")
        pg.click(".more-pages a[href='/how']")
        pg.wait_for_url("**/how")
        pg.wait_for_timeout(1000)
        # the pages left before stay in the document, hidden (P7-4): the heading that shows, not the first one
        how = pg.evaluate("[[...document.querySelectorAll('main h1')].filter((e) => e.offsetParent).map((e) => e.innerText).join(), document.documentElement.scrollWidth > innerWidth + 1]")
        print(f"how {w}: {how}")
        if how != ["Help", False]:  # N7-7: the page "How kaibo decides" is named Help
            fails.append(f"#724 at {w} px: Help (how kaibo decides): {how}")
        ctx.close()
        ctx = context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(session)
        ctx.route("**/*", serve_failing(DbDownMock("running", now), dist, now))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        try:
            pg.wait_for_selector("[data-state=db-unreachable]", timeout=8000)
            down = pg.evaluate("(() => { const e = document.querySelector('[data-state=db-unreachable]'); const b = e.getBoundingClientRect(); return [e.innerText.split('\\n')[0], b.right <= innerWidth + 1, document.documentElement.scrollWidth > innerWidth + 1]; })()")
        except Exception:
            down = None
        print(f"db down {w}: {down}")
        if not down or not down[0].startswith("Can't reach kaibo's database") or not down[1] or down[2]:
            fails.append(f"#724 at {w} px: the database-unreachable state: {down}")
        ctx.close()


# Fourth audit M-1 / M-2 (#1279): the connection lost AFTER the page loaded, at phone widths. Home loads with every answer,
# then the database stops answering (kb_overview: PostgREST's 503) and the clock moves on 3 minutes, so the heartbeat
# the page holds is past its 90 s limit; then the device goes offline. The strip that dates the figures must be on
# screen (M-1: it was display:none at <= 760 px), and the header must say the connection is lost, never that the
# engine is off or needs the owner (M-2).
LOST_HEADER = "(() => { const e = document.querySelector('header.top .engine-chip'); return e ? e.innerText.replace(/\\s+/g, ' ').trim() : ''; })()"
STRIP_JS = ("(sel) => { const e = document.querySelector(sel); if (!e) return null; const b = e.getBoundingClientRect(); "
            "return [e.innerText.split('\\n')[0].slice(0, 60), b.height > 0 && b.width > 0, b.right <= innerWidth + 1]; }")


def switched(ok, failing, down: dict):
    """The mock, or the failing one while down["on"]. One argument only: Playwright hands a handler that takes two the
    request as well, which a lambda with defaults took as `down` (TypeError: 'Request' object is not subscriptable)."""
    def handler(route):
        return (failing if down["on"] else ok)(route)
    return handler


def connection_lost(browser, dist: pathlib.Path, now: dt.datetime, session: str, fails: list[str]) -> None:
    widths = [(360, 640), *PHONES]
    for w, h in widths:
        ctx = context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(session)
        mock = mock_data.Mock("running", now)
        down = {"on": False}
        ok, failing = serve(mock, dist, now), serve_failing(DbDownMock("running", now), dist, now)
        ctx.route("**/*", switched(ok, failing, down))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/", wait_until="load")
        pg.wait_for_selector("main > *")
        pg.wait_for_timeout(1500)
        before = pg.evaluate(LOST_HEADER)
        down["on"] = True
        ctx.clock.set_fixed_time(now + dt.timedelta(minutes=3))
        with contextlib.suppress(Exception):
            pg.wait_for_selector(".riskstrip.db-down", state="attached", timeout=40_000)
        pg.wait_for_timeout(800)
        strip, head = pg.evaluate(STRIP_JS, ".riskstrip.db-down"), pg.evaluate(LOST_HEADER)
        print(f"connection lost {w}: header before {before!r} after {head!r} | db strip {strip}")
        if not strip or not strip[1] or not strip[2] or not strip[0].startswith("Can't reach kaibo's database"):
            fails.append(f"M-1 at {w} px: the database-unreachable strip after load is not on screen: {strip}")
        if re.search(r"Not running|\bOff\b|needs you", head) or not re.search(r"Offline|Connection lost", head):
            fails.append(f"M-2 at {w} px: with the database out of reach the header reads {head!r}")
        ctx.set_offline(True)
        pg.evaluate("window.dispatchEvent(new Event('offline'))")
        pg.wait_for_timeout(800)
        off, head = pg.evaluate(STRIP_JS, ".riskstrip.offline-strip"), pg.evaluate(LOST_HEADER)
        print(f"device offline {w}: header {head!r} | offline strip {off}")
        if not off or not off[1] or not off[2] or not off[0].startswith("This device is offline"):
            fails.append(f"M-1 at {w} px: the offline strip is not on screen: {off}")
        if re.search(r"Not running|\bOff\b|needs you", head):
            fails.append(f"M-2 at {w} px: with the device offline the header reads {head!r}")
        ctx.close()


# Rows whose parts overlap or stick out: the name and the number of a row must sit side by side, inside the row.
MISALIGN = r"""() => {
  const out = [];
  for (const row of document.querySelectorAll('.row, .hold-row, .lc-row, .kv')) {
    const r = row.getBoundingClientRect();
    if (!r.width) continue;
    // screen-reader-only text is a 1 px box by design: it never overlaps anything a person sees
    const kids = [...row.children].filter((k) => k.getBoundingClientRect().width > 0 && !k.matches('.sr-only'));
    for (const k of kids) { const b = k.getBoundingClientRect(); if (b.right > r.right + 1 || b.left < r.left - 1) out.push(`${row.className}: ${k.className || k.tagName} sticks out`); }
    if (row.matches('.row, .hold-row, .lc-row')) for (let i = 1; i < kids.length; i++) {
      const x = kids[i - 1].getBoundingClientRect(), y = kids[i].getBoundingClientRect();
      if (y.top < x.bottom - 1 && y.left < x.right - 1) out.push(`${row.className}: ${kids[i - 1].className} and ${kids[i].className} overlap (${(row.textContent || '').trim().slice(0, 30)})`);
    }
  }
  return [...new Set(out)].slice(0, 6);
}"""


# The daily note's card on Home (#311), measured: its text's lines, whether it is cut, whether anything in it is wider
# than its box (a word with nowhere to break is clipped, not wrapped), where the button sits and how tall it is.
NOTE_JS = """() => { const c = document.querySelector('.note-card'); if (!c) return null;
  const b = c.querySelector('.note-btn'), t = c.querySelector('.note-text'), r = b.getBoundingClientRect();
  const wide = (e) => e.scrollWidth > e.clientWidth + 1;
  return { lines: Math.round(t.getBoundingClientRect().height / parseFloat(getComputedStyle(t).lineHeight)), cut: t.scrollHeight > t.clientHeight + 1,
    over: wide(c) || wide(b) || wide(t) || wide(c.querySelector('.note-head')), left: Math.round(r.left), right: Math.round(r.right),
    tap: Math.round(r.height), w: innerWidth, head: c.querySelector('.note-head b').textContent }; }"""
# The note's sheet: nothing in it wider than the sheet or past the screen's edge, and the whole paragraph in it.
NOTE_SHEET_JS = """() => { const d = document.querySelector('[role=dialog]'), body = d.querySelector('.sheet-body'), r = d.getBoundingClientRect();
  const out = [...body.querySelectorAll('*')].filter((e) => { const x = e.getBoundingClientRect(); return x.right > innerWidth + 1 || x.left < -1; }).length;
  return { over: d.scrollWidth > d.clientWidth + 1 || body.scrollWidth > body.clientWidth + 1, out, right: Math.round(r.right), w: innerWidth,
    full: (d.querySelector('.note-full')?.textContent || '').length, text: d.textContent }; }"""


def note_bad(note: dict | None) -> bool:
    """The card is missing, wider than its box, off the screen, under 44 px to tap, or its text runs past three lines."""
    return (not note or note["over"] or note["lines"] > 3 or note["left"] < 0 or note["right"] > note["w"] or note["tap"] < 44)


def stress_notes(browser, dist: pathlib.Path, metrics: str, fails: list[str]) -> None:
    """The daily note at its worst (stress_mock.StressMock.notes), after the close, at 375, 390 and 430 px: a long note,
    a long template fallback with its reason, and a note with a link and a ticker list that have nowhere to break.
    Each: the card stays three lines, inside the screen and 44 px to tap; its sheet shows the whole paragraph and the
    reason, and nothing in it is wider than the screen. And once, with the market open: no card (Home's rule)."""
    import stress_mock
    notes = stress_mock.StressMock.notes(stress_mock.StressMock("running", CLOSED).today)
    for w, h in PHONES:
        for name, n in notes.items():
            ctx = context(browser, CLOSED, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            ctx.add_init_script(audit.INIT)
            ctx.add_init_script(signed_in(CLOSED))
            ctx.route("**/*", serve(stress_mock.StressMock("running", CLOSED, note=n), dist, CLOSED))
            pg = ctx.new_page()
            # by way of Activity, as a person arrives: it loads the engine's events, where the note's reason is
            pg.goto(audit.APP + "/activity", wait_until="load")
            pg.wait_for_selector("main > *")
            pg.wait_for_timeout(1200)
            pg.click("nav.tabbar a[href='/']")
            pg.wait_for_selector("main :is(.pot, .note-card, section) >> visible=true")
            pg.wait_for_timeout(1500)
            check(pg, f"stress-note-{name}", w, metrics, fails)
            note = pg.evaluate(NOTE_JS)
            print(f"stress note {name} {w}: {note}")
            if note_bad(note) or not note["cut"]:
                fails.append(f"stress-note-{name}@{w}: the daily note card is missing, overflows, is off the screen, under 44 px or not cut to three lines: {note}")
                ctx.close()
                continue
            pg.click(".note-btn")
            pg.wait_for_selector("[role=dialog]")
            pg.wait_for_timeout(500)
            sheet = pg.evaluate(NOTE_SHEET_JS)
            text = sheet.pop("text")
            why = n.get("why")
            said = why is None or why[:60] in text
            print(f"stress note sheet {name} {w}: {sheet}, reason shown {said}")
            shown = note_words(n["text"])  # #1328: the page reads the template's codes and amounts in plain words
            if sheet["over"] or sheet["out"] or sheet["right"] > sheet["w"] or sheet["full"] != len(shown) or shown not in text or not said:
                fails.append(f"stress-note-sheet-{name}@{w}: the sheet overflows, or does not show the whole note ({len(shown)} characters) and its reason: {sheet}, reason shown {said}")
            ctx.close()
    ctx = context(browser, OPEN, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    ctx.add_init_script(signed_in(OPEN))
    ctx.route("**/*", serve(stress_mock.StressMock("running", OPEN), dist, OPEN))
    pg = ctx.new_page()
    pg.goto(audit.APP + "/", wait_until="load")
    pg.wait_for_selector("main > *")
    pg.wait_for_timeout(1500)
    shown = pg.evaluate("!!document.querySelector('.note-card')")
    print(f"stress note, market open 390: card shown {shown}")
    if shown:
        fails.append("stress-note@390: the daily note shows during market hours (it belongs after the close, until the next open)")
    ctx.close()


# The live state on a page: the freshness line (its text, and that it fits its box and the screen), how many rows carry
# a change today, and the longest figure in a row's end column.
# A logo far below the screen is not asked for until the person scrolls near it (StockBadge: loading="lazy"), so its
# waiting tile is right (#2158); it is not counted as something that loops. On the screen, or once loaded, it is.
LIVE_JS = """() => { const unasked = (e) => { const i = e.matches('.badge.wait') && e.querySelector('img[loading=lazy]');
    return !!i && !i.complete && e.getBoundingClientRect().top > innerHeight; };
  const f = document.querySelector('.fresh'); const r = f ? f.getBoundingClientRect() : null;
  const ends = [...document.querySelectorAll('.hold-end, .row-end, .sp-end')];
  const wide = ends.filter((e) => e.scrollWidth > e.clientWidth + 1 || [...e.children].some((k) => k.getBoundingClientRect().left < e.parentElement.getBoundingClientRect().left)).length;
  return { line: f ? f.textContent : null, live: !!f && f.classList.contains('live'), lines: f ? Math.round(r.height / parseFloat(getComputedStyle(f).lineHeight)) : 0,
    over: !!f && (f.scrollWidth > f.clientWidth + 1 || r.right > innerWidth || r.left < 0), size: f ? getComputedStyle(f).fontSize : null,
    days: [...document.querySelectorAll('.hold-end .day, .row-end .day, .sp-end .sp-chg')].filter((e) => e.offsetParent).length, wide,
    longest: ends.flatMap((e) => [...e.children].map((k) => k.textContent.trim())).sort((a, b) => b.length - a.length)[0] || '',
    hero: (document.querySelector('.hero') || {}).textContent || null,
    heroOver: !!document.querySelector('.hero') && document.querySelector('.hero').scrollWidth > document.querySelector('.hero').clientWidth + 1,
    moving: document.getAnimations().filter((a) => a.effect && a.effect.getComputedTiming().iterations === Infinity
      && a.effect.target && a.effect.target.closest('.home-hero, .hold-rows, .rows, .lc, .pos-head') && !unasked(a.effect.target)).length }; }"""


def stress_live(browser, dist: pathlib.Path, metrics: str, fails: list[str]) -> None:
    """The live state (stakeholder, 19 Nov 2026), with the market open (OPEN) and the crowded book held at the broker:
    Home, Positions and the position sheet at 375, 390 and 430 px. /api/marks is answered by the stress mock, with
    prices far from the close for the biggest holdings. Each: no overflow, no tap target under 44 px, no row whose
    parts overlap, no freshness line while the prices are live (#604), a change today on every row, and nothing that
    loops. Once per width also the fallback (the function not answering): the pot shows, and no row says today."""
    import stress_mock
    for w, h in PHONES:
        for name, path, live in [("home", "/", True), ("positions", "/positions", True), ("home-fallback", "/", False)]:
            ctx = context(browser, OPEN, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            ctx.add_init_script(audit.INIT)
            ctx.add_init_script(signed_in(OPEN))
            ctx.route("**/*", serve(stress_mock.StressMock("running", OPEN, live=live), dist, OPEN))
            pg = ctx.new_page()
            pg.goto(audit.APP + path, wait_until="load")
            pg.wait_for_selector("main > *")
            pg.wait_for_timeout(1800)
            check(pg, f"stress-live-{name}", w, metrics, fails)
            bad = pg.evaluate(MISALIGN)
            st = pg.evaluate(LIVE_JS)
            print(f"stress live {name} {w}: {st}, misaligned {bad}")
            if bad:
                fails.append(f"stress-live-{name}@{w}: {bad}")
            # #604 and the stakeholder (23 Nov 2026): no line counting seconds; a figure that is live says nothing, and a
            # late one says so in one quiet line (components/Fresh.tsx). So the line is checked only when it is there.
            if (st["line"] and (st["lines"] != 1 or st["over"] or st["size"] != "13px")) or st["wide"] or st["heroOver"] or st["moving"]:
                fails.append(f"stress-live-{name}@{w}: the freshness line or a row's figures do not fit, or something loops: {st}")
            want = 3 if name == "home" else 27 if name == "positions" else 0
            if live and (st["line"] or st["days"] != want or len(st["longest"]) < 12):
                fails.append(f"stress-live-{name}@{w}: live, yet a freshness line shows, or a row has no change today, or no long figure was measured: {st}")
            if not live and (st["days"] or not st["hero"]):
                fails.append(f"stress-live-{name}@{w}: the fallback shows no pot, or a row says today: {st}")
            if name == "positions":
                pg.locator("[aria-label^='Open now'] .lc-row >> visible=true").first.click()
                pg.wait_for_selector("[role=dialog]")
                pg.wait_for_timeout(500)
                pg.click("[role=dialog] summary:has-text('More about the holding')")  # a closed fold renders nothing (#1796)
                pg.wait_for_timeout(300)
                sheet = pg.evaluate("(() => { const d = document.querySelector('[role=dialog] .sheet, [role=dialog]'); const r = d.getBoundingClientRect(); "
                                    "return { over: d.scrollWidth > d.clientWidth + 1, right: Math.round(r.right), w: innerWidth, "
                                    "now: d.textContent.includes('Price now'), today: /Today[^A-Za-z]*%/.test(d.textContent), live: d.textContent.includes('Prices are live') }; })()")
                bad = pg.evaluate(MISALIGN)
                print(f"stress live sheet {w}: {sheet}, misaligned {bad}")
                if sheet["over"] or sheet["right"] > sheet["w"] or bad or not (sheet["now"] and sheet["today"] and sheet["live"]):
                    fails.append(f"stress-live-sheet@{w}: {sheet} {bad}")
            ctx.close()


# R21-APP-1: names with a long word pushed the stock sheet's Close off a narrow screen
LONG_NAMES = ["REGN", "ICE", "VZ", "NXPI", "UNH", "SHW", "FIS", "CRL"]


def stress_names(browser, dist: pathlib.Path, fails: list[str]) -> None:
    """Every button in the stock sheet's title bar is on the screen, and no word of the name is broken, on the narrowest phones."""
    import stress_mock

    for w, h in [TINY, SMALLEST, *PHONES, (412, 915)]:
        mock = stress_mock.StressMock("running", CLOSED)
        for row, s in zip(mock.book_rows, LONG_NAMES, strict=False):
            row["symbol"] = s
        ctx = context(browser, CLOSED, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
        ctx.add_init_script(signed_in(CLOSED))
        ctx.route("**/*", serve(mock, dist, CLOSED))
        pg = ctx.new_page()
        pg.goto(audit.APP + "/positions", wait_until="load")
        pg.wait_for_selector(".lc-row")
        for s in LONG_NAMES:
            pg.locator("main button", has_text=re.compile(rf"\b{s}\b")).first.click()
            pg.wait_for_selector(".sheet-stock")
            pg.wait_for_timeout(500)
            got = pg.evaluate("""() => { const head = document.querySelector('.sheet-head'), name = head.querySelector('.sheet-stock > span:last-child').firstChild, r = document.createRange();
              const lines = (x) => { r.setStart(name, x.index); r.setEnd(name, x.index + x[0].length); return r.getClientRects().length; };
              return { off: [...head.querySelectorAll('button')].filter((b) => { const x = b.getBoundingClientRect(); return x.left < 0 || x.right > innerWidth; }).map((b) => b.getAttribute('aria-label')),
                broken: [...name.data.matchAll(/[^\\s-]+/g)].filter((x) => lines(x) > 1).map((x) => x[0]) }; }""")
            if got["off"] or got["broken"]:
                fails.append(f"stress-names {s}@{w}: off the screen {got['off']}, broken {got['broken']}")
            pg.keyboard.press("Escape")
            pg.wait_for_selector(".sheet", state="detached")
        print(f"stress names {w}: {len(LONG_NAMES)} sheets")
        ctx.close()


def stress(browser, dist: pathlib.Path, metrics: str, fails: list[str]) -> None:
    """--stress: the first real holdings, crowded (scripts/stress_mock.py): Home's top holdings, Positions, the position
    sheet and the book card with 28 multi-day positions, at 375, 390 and 430 px. Fails on overflow, a tap target under
    44 px, a row whose parts overlap or stick out, a position with 0 shares shown as held, or text contrast.
    After the close (CLOSED): the plan is tonight's, the unfilled order is today's and Home shows the daily note."""
    import stress_mock
    now, session = CLOSED, signed_in(CLOSED)
    for w, h in PHONES:
        for name, path in [("home", "/"), ("positions", "/positions"), ("engine", "/safety")]:
            ctx = context(browser, now, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True)
            ctx.add_init_script(audit.INIT)
            ctx.add_init_script(session)
            ctx.route("**/*", serve(stress_mock.StressMock("running", now), dist, now))
            pg = ctx.new_page()
            pg.goto(audit.APP + path, wait_until="load")
            pg.wait_for_selector("main > *")
            pg.wait_for_timeout(1500)
            check(pg, f"stress-{name}", w, metrics, fails)
            bad = pg.evaluate(MISALIGN)
            rows = pg.evaluate("document.querySelectorAll('.hold-row, .lc-row').length")
            zero = pg.evaluate("[...document.querySelectorAll('[aria-label^=\\'Open now\\'] .lc-row, .hold-row')].some(r => /\\bORCL\\b/.test(r.textContent))")
            print(f"stress {name} {w}: {rows} rows, misaligned {bad}, 0-share ORCL shown {zero}")
            if bad:
                fails.append(f"stress-{name}@{w}: {bad}")
            if zero:
                fails.append(f"stress-{name}@{w}: a position with 0 shares left is shown as held")
            if name == "positions":
                # 3 orders tonight; one held row (SUPERLONG, still at the broker) is tagged; NFLX is filled, TSLA not held yet
                # (22 Dec 2026, the clean look: both are rows of the page's cards)
                plan = pg.evaluate("[document.querySelectorAll('main .nc-state').length, [...document.querySelectorAll('main .sp-row-tag')].map(t => t.closest('.lc-row').querySelector('b').textContent + ': ' + t.textContent).join(), "
                                   "[...document.querySelectorAll('main .nc-state')].map(e => e.closest('.lc')).some(e => e.scrollWidth > e.clientWidth + 1)]")
                print(f"stress plan {w}: {plan[0]} orders, tags [{plan[1]}], overflow {plan[2]}")
                if plan[0] != 3 or plan[1] != "SUPERLONG: Selling tonight" or plan[2]:
                    fails.append(f"stress-positions@{w}: the next close's plan is missing or overflows: {plan}")
                pg.locator("[aria-label^='Open now'] .lc-row >> visible=true").first.click()
                pg.wait_for_selector("[role=dialog]")
                pg.wait_for_timeout(500)
                sheet = pg.evaluate("(() => { const d = document.querySelector('[role=dialog] .sheet, [role=dialog]'); const r = d.getBoundingClientRect(); "
                                    "return { over: d.scrollWidth > d.clientWidth + 1, right: Math.round(r.right), w: innerWidth }; })()")
                bad = pg.evaluate(MISALIGN)
                print(f"stress sheet {w}: {sheet}, misaligned {bad}")
                if sheet["over"] or sheet["right"] > sheet["w"] or bad:
                    fails.append(f"stress-sheet@{w}: {sheet} {bad}")
            if name == "home":
                # the daily note (#311): one small card, its text cut to three lines, the full text in a sheet
                note = pg.evaluate(NOTE_JS)
                print(f"stress note {w}: {note}")
                if note_bad(note):
                    fails.append(f"stress-note@{w}: the daily note card is missing, overflows, is off the screen, under 44 px or not cut to three lines: {note}")
            if name == "engine":
                # the shadow pre-open review (#310): one row labelled watching only; its reasons open in a sheet that fits.
                # #1370 (word list, 14 Dec) renamed it "News check" and "observer" to "watching only".
                pg.get_by_role("button", name=re.compile("News check")).click()
                pg.wait_for_selector("[role=dialog]")
                pg.wait_for_timeout(500)
                sheet = pg.evaluate("(() => { const d = document.querySelector('[role=dialog]'); const r = d.getBoundingClientRect(); "
                                    "return { over: d.scrollWidth > d.clientWidth + 1, right: Math.round(r.right), w: innerWidth, observer: d.textContent.includes('watching only · no effect on trades') }; })()")
                print(f"stress shadow sheet {w}: {sheet}")
                if sheet["over"] or sheet["right"] > sheet["w"] or not sheet["observer"]:
                    fails.append(f"stress-shadow@{w}: {sheet}")
            if name == "positions":
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(400)
                pg.click("main nav a[href='/positions?show=closed']")  # page map v6: a segment is a link
                pg.wait_for_timeout(1200)
                sold = pg.evaluate("document.querySelectorAll('[aria-label=\\'Sold from the pot\\'] .lc-row').length")
                bad = pg.evaluate(MISALIGN)
                print(f"stress sold {w}: {sold} sold rows, misaligned {bad}")
                if sold != 4 or bad:
                    fails.append(f"stress-sold@{w}: {sold} sold rows, {bad}")
                check(pg, "stress-sold", w, metrics, fails)
            ctx.close()
    stress_names(browser, dist, fails)
    stress_notes(browser, dist, metrics, fails)
    stress_live(browser, dist, metrics, fails)


def main(a) -> int:
    dist = pathlib.Path(a.dist).resolve()
    metrics = (TOOLS / "metrics.js").read_text()
    now = OPEN  # never the wall clock: see OPEN and CLOSED above
    want = set(a.routes.split(",")) if a.routes else None
    routes = [r for r in audit.ROUTES if want is None or r[0] in want]
    sizes = [s for s in [TINY, SMALLEST] + PHONES + DESKTOP if not a.widths or str(s[0]) in a.widths.split(",")]
    themes = a.themes.split(",")
    session = signed_in(now)
    fails: list[str] = []
    rows: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for theme, w, h in [(t, w, h) for t in themes for w, h in sizes]:
            for name, path, act in routes:
                if (w, h) == SMALLEST and name not in SMALLEST_ROUTES:
                    continue
                phone = w <= 430
                # #720: the theme is System by default, so the device's scheme picks it: each page in each theme
                ctx = context(browser, now, viewport={"width": w, "height": h}, is_mobile=phone, has_touch=phone,
                              color_scheme=theme)
                ctx.add_init_script(audit.INIT)
                ctx.add_init_script(THEME_WATCH)
                if act != "signed-out":
                    ctx.add_init_script(session)
                ctx.route("**/*", serve(mock_data.Mock("running", now), dist, now))
                page = ctx.new_page()
                threw = watch_errors(page, [])
                page.goto(audit.APP + path, wait_until="load")
                try:
                    page.wait_for_selector("main > *, .center", timeout=8000)
                except Exception:
                    fails.append(f"{name}@{w}: no content")
                page.wait_for_timeout(1500)
                if act == "lists":
                    # UI-14 (web5): Strategy and My lists are retired behind one row; without the switch the page is measured as it is
                    lists = page.locator("[data-testid='saved-list']")
                    if lists.count():
                        lists.first.click()
                        page.wait_for_timeout(1500)
                shown = name if theme == "dark" else f"{name}-light"
                alive(page, f"{shown}@{w}", threw, fails)
                for e in threw:  # reported above with the page's name; not again at the end
                    PAGE_ERRORS.remove(e)
                theme_ok(page, f"{shown}@{w}", theme, fails)
                if (w, h) == TINY:
                    wide = page.evaluate(TINY_JS)
                    print(f"{shown:13} {w:5}  overflow={'YES' if wide['over'] else 'no':3}  page={wide['page']}  {wide['who']}", flush=True)
                    if wide["over"]:
                        fails.append(f"{shown}@{w}: page wider than the screen ({wide['page']} px): {wide['who']}")
                    ctx.close()
                    continue
                rows.append({**check(page, shown, w, metrics, fails), "theme": theme})
                ctx.close()
        if a.interact:
            interact(browser, dist, now, session, fails)
            theme_choice(browser, dist, now, session, fails)
            owner_notes(browser, dist, now, session, fails)
            connection_lost(browser, dist, now, session, fails)
            honest_texts(browser, dist, now, session, fails)
        if a.stress:
            stress(browser, dist, metrics, fails)
        browser.close()
    # an error thrown in any other step (the interactions, the stress pages), each once
    for e in dict.fromkeys(PAGE_ERRORS):
        fails.append(f"a page threw: {e}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rows, indent=1))
    print("\n".join("FAIL " + f for f in fails) or f"PASS: no overflow at 320 (every page), no overflow and no tap target under 44 px at 360 (Home, Positions, Activity)/375/390/430, no page threw or showed under {MIN_WORDS} words")
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", required=True)
    ap.add_argument("--routes")
    ap.add_argument("--widths")
    ap.add_argument("--json")
    ap.add_argument("--themes", default="dark,light", help="the themes every page is measured in (#720), comma-separated")
    ap.add_argument("--interact", action="store_true")
    ap.add_argument("--stress", action="store_true", help="also a crowded multi-day book (scripts/stress_mock.py)")
    sys.exit(main(ap.parse_args()))
