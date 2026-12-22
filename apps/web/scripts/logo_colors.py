"""Pick the colour under each company logo (dev-only; `npm run logo-colors`; monthly: workflow logo-colors.yml).

Stakeholder, 17 Nov 2026; owner, 22 Dec 2026: "pick the colour and fill the circle accordingly". `tile()` below is the
rule, the same as src/lib/logotile.ts step for step (read it there); scripts/logo_fixtures.json holds both to it.

Reads src/data/symbols.json, downloads each stock's logo and writes src/data/logo_colors.json: for each symbol
{"bg", "pad", "sampled", "from"}. `from` is the address of the image that was read, which is the one the apps show:
AllInvestView's https://cdn.tickerlogos.com/{domain}, else our Finnhub logo, else Financial Modeling Prep's, each only
when /api/logo would pass it on (a raster image of at most 256 kB). The apps use a colour for that very image only.
The domain is symbols.json's; for the other stocks it comes from --domains, a {symbol: domain} file made by
`node scripts/logo_domains.mjs --out FILE` with /api/logo-domain's own pick, else from the last run's `from`.

Licence: the logos are their companies' trademarks, shown by the apps under the hosts' terms (credit in the app shell).
Here each image is read once, in memory, to pick one colour; no image is written or committed, only the colours are.
One request at a time with a pause between them (--pause, 0.5 s).

A source that says it has no logo is passed over. When a host does not answer, the stock keeps what it had: a bad day
of a host never changes a colour. `sampled: false`: no colour, the apps show the soft white tile; `unreadable`: our own
logo cannot be read and is skipped.

    cd apps/web && npm run logo-colors        (needs Pillow and network access to the logo hosts)
"""
from __future__ import annotations

import argparse
import io
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

WEB = pathlib.Path(__file__).resolve().parents[1]
SYMBOLS = WEB / "src" / "data" / "symbols.json"
OUT = WEB / "src" / "data" / "logo_colors.json"
CDN = "https://cdn.tickerlogos.com/"
SOFT_WHITE, DARK_TILE, PAD, SIDE = "#F4F5F7", "#1B1E23", 12, 96
NEAR, FAR, WHITE = 28, 48, 230
MAX_BYTES = 256 * 1024  # as api/logo.ts
RASTER = re.compile(r"image/(png|jpeg|webp|gif)\b", re.I)
TICKER = re.compile(r"[A-Z]{1,5}([.][A-Z])?")


def hexc(rgb) -> str:
    return "#" + "".join(f"{c:02X}" for c in rgb)


def rgb_of(h: str) -> list[int]:
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def lum(rgb) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def tile(d: bytes, w: int, h: int) -> dict | None:
    """RGBA pixels (at most SIDE a side) -> {"bg", "pad"[, "fg"]}; None for an empty image. See src/lib/logotile.ts."""
    def alpha(i):
        return d[i * 4 + 3]

    def off(i, c):
        return max(abs(d[i * 4 + k] - c[k]) for k in range(3))

    def mean(px):
        return [(2 * sum(d[i * 4 + k] for i in px) + len(px)) // (2 * len(px)) for k in range(3)]

    x0, x1, y0, y1, ink = [w] * h, [-1] * h, [h] * w, [-1] * w, []
    for y in range(h):
        for x in range(w):
            a = alpha(y * w + x)
            if a > 200:
                ink.append(y * w + x)
            if a > 240:
                x0[y], x1[y], y0[x], y1[x] = min(x0[y], x), x, min(y0[x], y), y
    if not ink:
        return None
    shape = [(x, y) for y in range(h) for x in range(w) if x0[y] <= x <= x1[y] and y0[x] <= y <= y1[x]]
    holes = sum(alpha(y * w + x) < 128 for x, y in shape)
    ring = [y * w + x for x, y in shape
            if alpha(y * w + x) > 240 and min(x - x0[y], x1[y] - x, y - y0[x], y1[x] - y) < 3]
    left, top, right, bottom = min(x0), min(y0), max(x1), max(y1)
    full = len(shape) * 100 >= 97 * w * h
    if ring:
        bins: dict[int, list[int]] = {}
        for i in ring:
            bins.setdefault((d[i * 4] >> 5) * 64 + (d[i * 4 + 1] >> 5) * 8 + (d[i * 4 + 2] >> 5), []).append(i)
        best = min(bins.items(), key=lambda b: (-len(b[1]), b[0]))[1]
        c, near = mean(best), []
        for _ in range(3):  # moves to the middle of a slight gradient
            near = [i for i in ring if off(i, c) <= NEAR]
            c = mean(near) if near else c
        even = len(near) * 100 >= 80 * len(ring)
        bw, bh = right - left + 1, bottom - top + 1

        def badge():
            seen = [y * w + x for x, y in shape if alpha(y * w + x) > 240]
            return (len(shape) * 100 >= 72 * bw * bh and max(bw, bh) * 100 >= 60 * max(w, h)
                    and sum(off(i, c) <= NEAR for i in seen) * 2 >= len(shape)
                    and sum(off(i, c) > FAR for i in seen) * 200 >= 3 * len(shape))

        if even and holes * 100 <= len(shape) and (full or badge()):
            gap = 0 if full else min(left, top, w - 1 - right, h - 1 - bottom)
            zoom = min(PAD, 100 * gap // (max(w, h) - 2 * gap))
            return {"bg": hexc(c), "pad": (PAD if min(c) >= WHITE else 0) - zoom}
        corners = [0, w - 1, (h - 1) * w, h * w - 1]
        if full and all(alpha(i) > 240 and min(d[i * 4:i * 4 + 3]) >= WHITE for i in corners):
            return {"bg": hexc(mean(corners)), "pad": PAD}
    c = mean(ink)
    light = contrast(c, rgb_of(SOFT_WHITE)) >= contrast(c, rgb_of(DARK_TILE))
    return {"bg": SOFT_WHITE if light else DARK_TILE, "fg": hexc(c), "pad": PAD}


def pixels(image: bytes) -> tuple[bytes, int, int]:
    from PIL import Image  # dev-only dependency

    im = Image.open(io.BytesIO(image)).convert("RGBA")
    im.thumbnail((SIDE, SIDE))
    return im.tobytes(), *im.size


def colours(image: bytes) -> dict:
    t = tile(*pixels(image))
    if t is None:
        raise ValueError("empty image")
    return t


class NoLogo(Exception):
    """The host answered: there is no logo the apps would show at this address."""


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "logo-colors (build script)",
                                               "Accept": "image/png,image/webp,image/jpeg,image/gif;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            if not RASTER.match(r.headers.get("content-type", "")):
                raise NoLogo("not a raster image")
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code in (403, 404, 410):  # as api/logo.ts
            raise NoLogo(f"HTTP {e.code}") from e
        raise
    if not data or len(data) > MAX_BYTES:
        raise NoLogo("empty or too big")
    return data


def sources(sym: str, meta: dict, domain: str | None) -> list[str]:
    """The addresses the apps try, in their order (src/components/StockBadge.tsx logoSources)."""
    ticker = TICKER.fullmatch(sym)
    fmp = f"https://financialmodelingprep.com/image-stock/{sym}.png"
    return [u for u in (CDN + domain if ticker and domain else None, meta.get("logo"), fmp if ticker else None) if u]


def sample(sym: str, meta: dict, domain: str | None, old: dict | None, get=fetch,
           pause: float = 0.0) -> tuple[dict, str]:
    """One stock's entry, and why it has no new colour ("" when it has)."""
    unreadable, why = False, "no logo at any source"
    for url in sources(sym, meta, domain):
        for attempt in (1, 2):
            time.sleep(pause * attempt)
            try:
                t = colours(get(url))
                return {"bg": t["bg"], "pad": t["pad"], "sampled": True, "from": url}, ""
            except NoLogo:
                break
            except (OSError, ValueError) as e:
                # Pillow's "cannot identify image" is an OSError too: that one was answered, and is unreadable
                answered = isinstance(e, ValueError) or type(e).__name__ == "UnidentifiedImageError"
                if answered:
                    unreadable = unreadable or url == meta.get("logo")
                    why = "unreadable image"
                    break
                if attempt == 2:  # the host is down: which image the apps show is not known today
                    return old or {"bg": None, "pad": PAD, "sampled": False}, f"no answer ({type(e).__name__}); kept"
    return {"bg": None, "pad": PAD, "sampled": False, **({"unreadable": True} if unreadable else {})}, why


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domains", type=pathlib.Path, help="{symbol: domain} for the stocks without one in symbols.json")
    ap.add_argument("--pause", type=float, default=0.5, help="seconds between two requests")
    a = ap.parse_args(argv)
    meta = json.loads(SYMBOLS.read_text())
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    looked_up = json.loads(a.domains.read_text()) if a.domains else {}
    out = {}
    for sym, m in sorted(meta.items()):
        was = str(old.get(sym, {}).get("from") or "")
        domain = m.get("domain") or looked_up.get(sym) or (was.removeprefix(CDN) if was.startswith(CDN) else None)
        out[sym], why = sample(sym, m, domain, old.get(sym), pause=a.pause)
        if why:
            print(f"{sym}: {why}", file=sys.stderr)
    OUT.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    done = [t for t in out.values() if t["sampled"]]
    own = [t for t in done if t["bg"] not in (SOFT_WHITE, DARK_TILE)]
    white = sum(min(rgb_of(t["bg"])) >= WHITE for t in own)
    print(f"{len(done)} of {len(out)} logos read: {len(own)} on their own colour ({white} of them white), "
          f"{len(done) - len(own)} on a neutral tile")
    return 0


if __name__ == "__main__":
    sys.exit(main())
