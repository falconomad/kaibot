"""Draw the logos that hold the tile rule (scripts/logo_colors.py, src/lib/logotile.ts) to one answer (dev-only, Pillow):
every case the rule tells apart, saved as a real PNG, WebP or JPEG, read back, and written with its answer to
scripts/logo_fixtures.json. No company's logo is in it. Look at the answers before committing a change to them.

    cd apps/web && python3 scripts/logo_fixtures.py
"""
from __future__ import annotations

import base64
import io
import json
import pathlib
import random
import zlib

from logo_colors import pixels, tile
from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).with_name("logo_fixtures.json")
S, WHITE, NONE = 384, (255, 255, 255, 255), (0, 0, 0, 0)


def canvas(bg=NONE, size=(S, S)):
    im = Image.new("RGBA", size, bg)
    return im, ImageDraw.Draw(im)


def mark(d, ink, cx=S // 2, cy=S // 2, r=S // 5):
    """A made-up mark: a bar and a triangle."""
    d.rectangle((cx - r, cy - r, cx - r // 3, cy + r), fill=ink)
    d.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r)], fill=ink)


def solid(c, ink=WHITE):
    im, d = canvas(c)
    mark(d, ink)
    return im


def rounded(c, margin=0, r=90, ink=WHITE):
    im, d = canvas()
    d.rounded_rectangle((margin, margin, S - 1 - margin, S - 1 - margin), r, fill=c)
    mark(d, ink, r=(S - 2 * margin) // 5)
    return im


def badge(c, ink=WHITE):
    im, d = canvas()
    d.ellipse((0, 0, S - 1, S - 1), fill=c)
    mark(d, ink)
    return im


def cutout(c):
    im = badge(c)
    mark(ImageDraw.Draw(im), NONE)
    return im


def noisy(c, by):
    im, rnd = solid(c), random.Random(7)
    im.putdata([(*(min(255, max(0, v + rnd.randint(-by, by))) for v in p[:3]), 255) for p in im.get_flattened_data()])
    return im


def gradient(a, b, shape=None):
    im, d = canvas()
    for y in range(S):
        d.line((0, y, S, y), fill=tuple(a[k] + (b[k] - a[k]) * y // (S - 1) for k in range(3)) + (255,))
    mark(d, WHITE)
    if shape:
        im.putalpha(shape.getchannel("A"))
    return im


def photo():
    """Like a photograph: soft patches of many colours, up to every edge."""
    rnd = random.Random(3)
    im = Image.new("RGB", (6, 6))
    im.putdata([tuple(rnd.randint(0, 255) for _ in range(3)) for _ in range(36)])
    return im.resize((S, S), Image.Resampling.BICUBIC).convert("RGBA")


def ink(c):
    im, d = canvas()
    mark(d, c, r=S // 3)
    return im


def boxed_on_white():
    im, d = canvas(WHITE)
    d.rounded_rectangle((0, 0, S - 1, S - 1), 150, fill=(200, 16, 46, 255))
    mark(d, WHITE)
    return im


def two_tone():
    im, d = canvas()
    d.ellipse((0, 72, 239, 311), fill=(235, 0, 27, 255))
    d.ellipse((144, 72, 383, 311), fill=(247, 158, 27, 255))
    return im


def wide(c):
    im, d = canvas(c, (S, S // 3))
    mark(d, WHITE, S // 2, S // 6, S // 10)
    return im


BLUE, RED, INK, YELLOW = (0, 82, 204, 255), (200, 16, 46, 255), (20, 23, 26, 255), (255, 242, 0, 255)
CASES = {
    "solid square": ("PNG", solid(BLUE)),
    "solid square, webp": ("WEBP", solid(BLUE)),
    "bright yellow square": ("PNG", solid(YELLOW, INK)),
    "wide logo on a solid colour": ("PNG", wide(RED)),
    "rounded square, see-through corners": ("PNG", rounded(BLUE)),
    "rounded square with a see-through margin": ("PNG", rounded(RED, margin=32)),
    "rounded square, webp": ("WEBP", rounded(BLUE)),
    "round badge": ("PNG", badge(RED)),
    "black badge": ("PNG", badge(INK)),
    "white rounded square": ("PNG", rounded(WHITE, ink=RED)),
    "badge with see-through letters": ("PNG", cutout(BLUE)),
    "plain filled circle": ("PNG", badge(BLUE, BLUE)),
    "white background": ("PNG", solid(WHITE, RED)),
    "near-white background": ("PNG", solid((250, 250, 248, 255), BLUE)),
    "red block with white corners": ("PNG", boxed_on_white()),
    "dark ink, see-through": ("PNG", ink(INK)),
    "light ink, see-through": ("PNG", ink(WHITE)),
    "two colours, see-through": ("PNG", two_tone()),
    "noisy jpeg": ("JPEG", noisy((0, 122, 94, 255), 60)),
    "white jpeg": ("JPEG", noisy(WHITE, 24)),
    "slight gradient": ("PNG", gradient((20, 90, 200), (10, 70, 160))),
    "slight gradient in a badge": ("PNG", gradient((20, 90, 200), (10, 70, 160), badge(BLUE))),
    "strong gradient": ("PNG", gradient((255, 120, 0), (120, 0, 200))),
    "photo": ("JPEG", photo()),
}


def main() -> None:
    out = []
    for name, (fmt, im) in CASES.items():
        buf = io.BytesIO()
        k = 8 if fmt == "JPEG" else 2  # noise does not compress: those stay small
        im = im.resize((im.width // k, im.height // k), Image.Resampling.LANCZOS)
        if fmt == "JPEG":
            im = im.convert("RGB")
        im.save(buf, fmt, **({"quality": 80} if fmt == "JPEG" else {}))
        px, w, h = pixels(buf.getvalue())
        out.append({"name": name, "type": fmt.lower(), "w": w, "h": h, "tile": tile(px, w, h),
                    "file": base64.b64encode(buf.getvalue()).decode(),
                    "rgba_zlib": base64.b64encode(zlib.compress(px, 9)).decode()})
        print(f"{name:42} {out[-1]['tile']}")
    OUT.write_text("[\n" + ",\n".join(json.dumps(c) for c in out) + "\n]\n")


if __name__ == "__main__":
    main()
