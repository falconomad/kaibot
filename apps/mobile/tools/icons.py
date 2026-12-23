#!/usr/bin/env python3
"""DEV ONLY: the phone app's icon and start picture from Design's files (apps/web/src/brand/logo), as the web's
scripts/gen_icons.py draws its own. A new logo: run `python3 tools/icons.py` in apps/mobile and commit assets/."""
import base64
import pathlib

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
LOGO = APP.parent / "web" / "src" / "brand" / "logo"
GROUND = "#14171C"  # icons.json's background
# file, source, size, the source's share of the width, the colour behind it
DRAW = [
    ("icon.png", "icon-dark.svg", 1024, 1, GROUND),
    # Android may crop to the middle 61 per cent: the mark keeps inside it, the ground runs to the edge (app.json)
    ("icon-android.png", "icon-dark.svg", 1024, 0.72, GROUND),
    ("start-dark.png", "symbol-on-dark.svg", 512, 1, None),
    ("start-light.png", "symbol-on-light.svg", 512, 1, None),
]
with sync_playwright() as pw:
    page = pw.chromium.launch().new_page()
    for name, source, size, share, ground in DRAW:
        src = "data:image/svg+xml;base64," + base64.b64encode((LOGO / source).read_bytes()).decode()
        page.set_viewport_size({"width": size, "height": size})
        page.set_content(f'<body style="margin:0;height:100vh;display:grid;place-items:center;'
                         f'background:{ground or "transparent"}">'
                         f'<img src="{src}" style="width:{share * 100}vw;height:{share * 100}vh;object-fit:contain">')
        page.wait_for_timeout(100)
        page.screenshot(path=str(APP / "assets" / name), omit_background=ground is None)
        print(name)
