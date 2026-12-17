"""iOS launch images that look like the app's first frame (D7-8, issue #1667).

Ported from Design's tool (docs/design/launch_v5/gen/launch_images.py, launch_v5.md; owner approved 17 Dec 2026) so the
images are made where the icons are. One change: the page's 3.5 % grain (--glow-noise) is left out of the picture. It is
invisible at that strength but made each file 0.3 to 0.9 MB; without it a file is 40 to 110 kB, within the spec's 30 to
150 kB. Run it again after any change to the header, the tab bar or the page colours:

    cd apps/web && VITE_SUPABASE_URL=http://localhost:54321 VITE_SUPABASE_PUBLISHABLE_KEY=mock \
        npx vite build --outDir /tmp/kb-launch
    python3 scripts/launch_images.py --web . --dist /tmp/kb-launch --all --out public/launch
    # then paste the printed <link> tags into index.html (src/launch.test.ts checks they agree with the files)

A design tool. It renders a production build of apps/web with the repo's mock (apps/web/scripts/mobile_check.py,
imported read-only) at each iPhone's screen size, hides everything that is data or text (the page, the header's chip
and menu, the tab bar's icons and labels), and keeps what the app draws first: the page colour and its glow, the header
with the wordmark in its exact place, and the empty tab bar. Above it, the status bar's band in the colour iOS gives it
("black" style today). So the jump from the launch image to the app's first frame is the content appearing, nothing
moving.

    cd apps/web && VITE_SUPABASE_URL=http://localhost:54321 VITE_SUPABASE_PUBLISHABLE_KEY=mock npm run build
    python3 docs/design/launch_v5/gen/launch_images.py --web apps/web --dist apps/web/dist            # proofs only
    python3 docs/design/launch_v5/gen/launch_images.py --web apps/web --dist apps/web/dist --all --out <dir>
        # every size in both themes at the device's pixel ratio, named launch-<w>x<h>-<theme>.png, plus links.html
        # with the <link rel="apple-touch-startup-image"> tags for index.html
"""
from __future__ import annotations

import argparse
import pathlib
import sys

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent

# Portrait screen sizes in CSS px, the device pixel ratio, and the status bar's height in CSS px. Apple's list of
# screen sizes (Human Interface Guidelines, "Layout", device screen sizes) is the source to check against before
# shipping; the status bar heights are the safe-area top insets as commonly measured (UNVERIFIED on a device here).
SIZES = [
    (440, 956, 3, 62, "16 Pro Max, 17 Pro Max"),
    (430, 932, 3, 59, "14 Pro Max, 15 Plus and Pro Max, 16 Plus"),
    (420, 912, 3, 62, "Air"),
    (402, 874, 3, 62, "16 Pro, 17, 17 Pro"),
    (393, 852, 3, 59, "14 Pro, 15, 15 Pro, 16"),
    (428, 926, 3, 47, "12 and 13 Pro Max, 14 Plus"),
    (390, 844, 3, 47, "12, 13, 14, 16e"),
    (375, 812, 3, 50, "X, XS, 11 Pro, 12 and 13 mini"),
    (414, 896, 2, 48, "XR, 11"),
    (375, 667, 2, 20, "SE 2nd and 3rd generation"),
]
PROOF = [(390, 844, 1, 47, "proof")]

# What the launch image keeps of the first frame.
HIDE = """
main, .haltbar-wrap, .body > :not(main), header.top > :not(.brand-lockup), .tabbar > *, .skip {
  visibility: hidden !important; }
*, *::before, *::after { animation: none !important; transition: none !important; }
body::before { background: var(--glow) !important; }
"""
STATUS = {"dark": "#000000", "light": "#000000"}   # "black" status bar style: black in both themes (index.html today)


def media(w: int, h: int, dpr: int, theme: str) -> str:
    return (f"(device-width: {w}px) and (device-height: {h}px) and (-webkit-device-pixel-ratio: {dpr}) "
            f"and (orientation: portrait) and (prefers-color-scheme: {theme})")


def shoot(b, mc, dist: pathlib.Path, w: int, h: int, dpr: int, status: int, theme: str, out: pathlib.Path) -> None:
    now = mc.OPEN
    ctx = mc.context(b, now, viewport={"width": w, "height": h - status}, is_mobile=True, has_touch=True,
                     device_scale_factor=dpr, color_scheme=theme, reduced_motion="reduce")
    ctx.add_init_script(mc.audit.INIT)
    ctx.add_init_script(mc.signed_in(now))
    ctx.route("**/*", mc.serve(mc.mock_data.Mock("running", now), dist, now))
    pg = ctx.new_page()
    pg.goto(mc.audit.APP + "/", wait_until="load")
    pg.wait_for_selector("header.top .brand", timeout=10000)
    pg.wait_for_timeout(800)
    pg.add_style_tag(content=HIDE)
    pg.wait_for_timeout(100)
    pg.screenshot(path=str(out.with_suffix(".app.png")))
    ctx.close()
    from PIL import Image
    app = Image.open(out.with_suffix(".app.png")).convert("RGB")
    img = Image.new("RGB", (w * dpr, h * dpr), STATUS[theme])
    img.paste(app, (0, status * dpr))
    img.save(out, optimize=True)
    out.with_suffix(".app.png").unlink()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", type=pathlib.Path, required=True)
    ap.add_argument("--dist", type=pathlib.Path, required=True)
    ap.add_argument("--all", action="store_true", help="every size at its pixel ratio (for Frontend), not the proofs")
    ap.add_argument("--out", type=pathlib.Path, default=OUT / "proof")
    a = ap.parse_args()
    sys.path.insert(0, str((a.web / "scripts").resolve()))
    import mobile_check as mc
    a.out.mkdir(parents=True, exist_ok=True)
    links = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for w, h, dpr, status, who in (SIZES if a.all else PROOF):
            for theme in ("dark", "light"):
                name = f"launch-{w}x{h}-{theme}.png"
                shoot(b, mc, a.dist, w, h, dpr, status, theme, a.out / name)
                links.append(f'<link rel="apple-touch-startup-image" media="{media(w, h, dpr, theme)}" '
                             f'href="/launch/{name}" />  <!-- iPhone {who} -->')
                print(name, flush=True)
        b.close()
    if a.all:
        print("\n".join(links))  # for index.html; not written into public/, which is served as it is
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
