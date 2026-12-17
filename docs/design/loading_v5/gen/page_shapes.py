"""Measure each kept page and draw the skeleton that matches it (D7-10, issue #1669).

A design tool, not part of the app. It renders a production build of apps/web with the repo's own mock (the same mock
and clock as apps/web/scripts/mobile_check.py, imported read-only), reads where each page puts its cards, rows, lines,
pictures and buttons, and draws a skeleton from those boxes. The proof shows the page and its skeleton side by side,
so a skeleton that does not match its page is visible at a glance.

    cd apps/web && VITE_SUPABASE_URL=http://localhost:54321 VITE_SUPABASE_PUBLISHABLE_KEY=mock npm run build
    python3 docs/design/loading_v5/gen/page_shapes.py --web apps/web --dist apps/web/dist

Writes ../shapes.json (the measured blocks per page and width) and ../proof/<page>-<width>.png.
No production data, account or key is used: every request to the placeholder Supabase URL is answered by the mock.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent

# The kept pages after #1772 (components/KeptPages.tsx KEPT) plus the two detail pages a row opens.
PAGES = [
    ("home", "/"), ("portfolio", "/positions"), ("portfolio-closed", "/positions?show=closed"),
    ("activity", "/activity"), ("rules", "/rule/rules"), ("lists", "/rule/lists"), ("rule", "/rule"),
    ("safety", "/safety"), ("more", "/more"), ("results", "/results"), ("settings", "/settings"),
    ("position", "/positions/137"),
]
WIDTHS = [(390, 844), (1440, 900)]

# Reads the shown page inside <main>: surfaces (cards, rows with their own fill or edge), text lines, pictures
# (svg, img, canvas) and controls. Coordinates are relative to <main>'s top left, in CSS px, for the first screen
# plus one more (what a skeleton has to cover before the user can scroll).
SHAPE_JS = r"""
() => {
  const main = document.querySelector('main');
  if (!main) return null;
  const page = [...main.children].find((c) => c.offsetParent !== null && getComputedStyle(c).display !== 'none') || main;
  const m = main.getBoundingClientRect();
  const limit = innerHeight * 2;
  const bgOf = (el) => getComputedStyle(el).backgroundColor;
  const clear = (c) => c === 'rgba(0, 0, 0, 0)' || c === 'transparent';
  const pageBg = getComputedStyle(document.body).backgroundColor;
  const shown = (el) => { const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
    return cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0.02 && r.width > 0 && r.height > 0; };
  const box = (r) => ({ x: Math.round(r.left - m.left), y: Math.round(r.top - m.top), w: Math.round(r.width), h: Math.round(r.height) });
  const surfaces = [], lines = [], pics = [], controls = [];
  const surfaceOf = (el) => { const cs = getComputedStyle(el);
    const fill = !clear(cs.backgroundColor) && cs.backgroundColor !== pageBg;
    const edge = parseFloat(cs.borderTopWidth) > 0 && cs.borderTopStyle !== 'none' && parseFloat(cs.borderLeftWidth) > 0;
    return (fill || edge) ? { r: cs.borderTopLeftRadius } : null; };
  const walk = (el, depth) => {
    for (const c of el.children) {
      if (getComputedStyle(c).display === 'contents') { walk(c, depth); continue; }
      if (!shown(c) || c.closest('.sr-only')) continue;
      const r = c.getBoundingClientRect();
      if (r.top - m.top > limit) continue;
      const tag = c.localName;
      if (tag === 'svg' || tag === 'img' || tag === 'canvas' || c.classList.contains('badge') || c.getAttribute('role') === 'img') {
        if (r.width >= 12 && r.height >= 12) pics.push({ ...box(r), round: getComputedStyle(c).borderTopLeftRadius });
        continue;
      }
      if ((tag === 'button' || tag === 'a') && r.width >= 200 && r.height >= 48) {
        // a row that is a button or a link: a surface with its own content (tile, name, figures)
        surfaces.push({ ...box(r), round: getComputedStyle(c).borderTopLeftRadius, depth, row: !surfaceOf(c) || clear(bgOf(c)) });
        walk(c, depth + 1); continue;
      }
      if (tag === 'button' || tag === 'input' || tag === 'select' || tag === 'textarea' || c.getAttribute('role') === 'switch' || (tag === 'a' && getComputedStyle(c).display !== 'inline' && r.height >= 36 && r.width < 260)) {
        controls.push({ ...box(r), round: getComputedStyle(c).borderTopLeftRadius });
        continue;
      }
      const s = surfaceOf(c);
      if (s && r.width >= 120 && r.height >= 36) surfaces.push({ ...box(r), round: s.r, depth });
      // text lines: one bar per line box of each text node, cut to the text's x-height
      for (const n of c.childNodes) {
        if (n.nodeType !== 3 || !n.textContent.trim()) continue;
        const rg = document.createRange(); rg.selectNodeContents(n);
        const fs = parseFloat(getComputedStyle(c).fontSize);
        for (const lr of rg.getClientRects()) {
          if (lr.width < 2 || lr.top - m.top > limit) continue;
          const h = Math.max(8, Math.round(fs * 0.72));
          lines.push({ x: Math.round(lr.left - m.left), y: Math.round(lr.top - m.top + (lr.height - h) / 2), w: Math.round(lr.width), h, fs });
        }
      }
      walk(c, depth + 1);
    }
  };
  walk(page, 0);
  // merge text pieces that sit on the same line next to each other (a label and its value become one bar each, not ten)
  lines.sort((a, b) => a.y - b.y || a.x - b.x);
  const merged = [];
  for (const l of lines) { const p = merged[merged.length - 1];
    if (p && Math.abs(p.y - l.y) <= 2 && l.x - (p.x + p.w) <= 6 && Math.abs(p.h - l.h) <= 2) { p.w = l.x + l.w - p.x; continue; }
    merged.push({ ...l }); }
  return { width: innerWidth, height: innerHeight, main: { w: Math.round(m.width), h: Math.round(Math.min(page.scrollHeight, limit)) },
    surfaces, lines: merged, pics, controls };
}
"""

# Draws a skeleton from the measured boxes: the page colour, the surfaces as cards, every line, picture and control as a
# `--surface-2` bar with the design system's 8 px corners (pills stay pills, round pictures stay round).
DRAW_JS = r"""
(s) => {
  const css = getComputedStyle(document.documentElement);
  const v = (n) => css.getPropertyValue(n).trim();
  const host = document.createElement('div');
  host.id = 'kb-shape';
  host.style.cssText = `position:absolute;left:0;top:0;width:${s.main.w}px;height:${s.main.h}px;background:${v('--paper')};overflow:hidden`;
  const add = (b, style) => { const d = document.createElement('div');
    d.style.cssText = `position:absolute;left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px;${style}`; host.appendChild(d); };
  for (const c of s.surfaces) add(c, c.row ? `border-bottom:1px solid ${v('--rule')};box-sizing:border-box`
    : `background:${v('--surface')};border:1px solid ${v('--rule')};border-radius:${c.round};box-sizing:border-box`);
  const bar = v('--surface-2');
  for (const l of s.lines) add(l, `background:${bar};border-radius:8px`);
  for (const p of s.pics) add(p, `background:${bar};border-radius:${parseFloat(p.round) >= p.w / 2 - 1 ? '50%' : '8px'}`);
  for (const c of s.controls) add(c, `background:${bar};border-radius:${c.round === '0px' ? '8px' : c.round}`);
  const main = document.querySelector('main');
  main.style.position = 'relative';
  main.appendChild(host);
}
"""


def summary(s: dict) -> dict:
    """What a Frontend skeleton needs per page: the top-level surfaces in order, each with its height and how many lines,
    pictures and controls it holds, plus the lines that stand outside any surface (titles)."""
    tops = [c for c in s["surfaces"] if not any(
        o is not c and o["x"] <= c["x"] and o["y"] <= c["y"] and o["x"] + o["w"] >= c["x"] + c["w"] and o["y"] + o["h"] >= c["y"] + c["h"]
        for o in s["surfaces"])]
    tops.sort(key=lambda c: (c["y"], c["x"]))

    def inside(b, c):
        return c["x"] <= b["x"] + 1 and c["y"] <= b["y"] + 1 and b["x"] + b["w"] <= c["x"] + c["w"] + 1 and b["y"] + b["h"] <= c["y"] + c["h"] + 1

    blocks = []
    for c in tops:
        rows = [o for o in s["surfaces"] if o is not c and inside(o, c)]
        blocks.append({"y": c["y"], "x": c["x"], "w": c["w"], "h": c["h"], "radius": c["round"],
                       "rows": len(rows), "row_h": sorted({r["h"] for r in rows})[:3],
                       "lines": sum(inside(b, c) for b in s["lines"]), "pictures": sum(inside(b, c) for b in s["pics"]),
                       "controls": sum(inside(b, c) for b in s["controls"])})
    loose = [b for b in s["lines"] if not any(inside(b, c) for c in tops)]
    return {"blocks": blocks, "loose_lines": [{"y": b["y"], "w": b["w"], "h": b["h"], "fs": b["fs"]} for b in loose[:8]],
            "counts": {k: len(s[k]) for k in ("surfaces", "lines", "pics", "controls")}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", type=pathlib.Path, required=True, help="apps/web of a checkout")
    ap.add_argument("--dist", type=pathlib.Path, required=True, help="its production build, made with the mock URL")
    ap.add_argument("--pages", default="", help="comma list of page names (default: all)")
    a = ap.parse_args()
    sys.path.insert(0, str((a.web / "scripts").resolve()))
    import mobile_check as mc  # the repo's mock, clock and network stand-in, used as they are
    want = {p for p in a.pages.split(",") if p}
    (OUT / "proof").mkdir(parents=True, exist_ok=True)
    result: dict = {}
    now = mc.OPEN
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for w, h in WIDTHS:
            for name, path in PAGES:
                if want and name not in want:
                    continue
                phone = w <= 430
                ctx = mc.context(b, now, viewport={"width": w, "height": h}, is_mobile=phone, has_touch=phone,
                                 color_scheme="dark", reduced_motion="reduce")
                ctx.add_init_script(mc.audit.INIT)
                ctx.add_init_script(mc.signed_in(now))
                ctx.route("**/*", mc.serve(mc.mock_data.Mock("running", now), a.dist, now))
                pg = ctx.new_page()
                pg.goto(mc.audit.APP + path, wait_until="load")
                pg.wait_for_selector("main > *", timeout=10000)
                pg.wait_for_timeout(1500)
                s = pg.evaluate(SHAPE_JS)
                if not s:
                    print(name, w, "no main", flush=True)
                    ctx.close()
                    continue
                result.setdefault(name, {})[str(w)] = summary(s)
                clip_h = min(h, s["main"]["h"])
                top = pg.evaluate("() => document.querySelector('main').getBoundingClientRect().top + scrollY")
                pg.screenshot(path="/tmp/kb-shape-page.png", clip={"x": 0, "y": top, "width": w, "height": clip_h})
                pg.evaluate(DRAW_JS, s)
                pg.screenshot(path="/tmp/kb-shape-sk.png", clip={"x": 0, "y": top, "width": w, "height": clip_h})
                side_by_side(pathlib.Path("/tmp/kb-shape-page.png"), pathlib.Path("/tmp/kb-shape-sk.png"),
                             OUT / "proof" / f"{name}-{w}.png")
                print(name, w, result[name][str(w)]["counts"], flush=True)
                ctx.close()
        b.close()
    old = json.loads((OUT / "shapes.json").read_text()) if (OUT / "shapes.json").exists() and want else {}
    old.update(result)
    (OUT / "shapes.json").write_text(json.dumps(old, indent=1, sort_keys=True) + "\n")
    return 0


def side_by_side(left: pathlib.Path, right: pathlib.Path, out: pathlib.Path) -> None:
    from PIL import Image
    a, b = Image.open(left).convert("RGB"), Image.open(right).convert("RGB")
    gap = 16
    img = Image.new("RGB", (a.width + b.width + gap, max(a.height, b.height)), (40, 44, 52))
    img.paste(a, (0, 0))
    img.paste(b, (a.width + gap, 0))
    if img.width > 1800:   # the desktop proof at half size keeps the repo small
        img = img.resize((img.width // 2, img.height // 2))
    img.quantize(colors=64, method=Image.Quantize.MEDIANCUT).save(out, optimize=True)   # 64 colours: a proof, not a picture


if __name__ == "__main__":
    raise SystemExit(main())
