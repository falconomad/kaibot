// The colour under a company's logo on the phone (owner, 22 Dec 2026): the logo's own background fills the tile. A phone
// cannot read an image's pixels, so the colour is data for the very image shown: from logo_colors.json for the S&P 500,
// else from the dashboard's own /api/logo?..&tile=1 (the same rule, once per logo, then kept on the phone). Until it is
// known, or when there is none: the soft white tile.
import { useEffect, useState } from "react";
import { ownLogoUrl } from "@kaibot/shared/logos";
import { PAD, SOFT_WHITE, type Tile } from "@kaibot/shared/logotile";
import { TILES } from "@kaibot/shared/tile";

const KEY = "kb.logo-fills.v1", NEUTRAL: Tile = { bg: SOFT_WHITE, pad: PAD };
let kept: Record<string, Tile> | null = null;
const asked = new Map<string, Promise<void>>();   // once per logo while the app runs

const isTile = (t: unknown): t is Tile => {
  const x = t as Partial<Tile> | null;
  return !!x && /^#[0-9A-F]{6}$/.test(x.bg ?? "") && typeof x.pad === "number" && x.pad >= -PAD && x.pad <= PAD;
};
function fills(): Record<string, Tile> {
  if (!kept) try { const v = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, Tile>; kept = v && typeof v === "object" ? v : {}; } catch { kept = {}; }
  return kept;
}
/** Asks the dashboard's own address for a path of it: the tile's one way out (ui/CompanyTile.tsx). */
type Own = (path: string) => Promise<Response>;
function ask(src: string, own: Own): Promise<void> {
  const was = asked.get(src);
  if (was) return was;
  const p = own(`${ownLogoUrl(src)}&tile=1`)
    .then(async (r) => {
      const t: unknown = r.ok ? await r.json() : null;
      if (!isTile(t)) return;
      fills()[src] = { bg: t.bg, pad: t.pad };
      try { localStorage.setItem(KEY, JSON.stringify(fills())); } catch { /* kept while the app runs */ }
    })
    .catch(() => { asked.delete(src); });         // offline: asked again by the next tile
  asked.set(src, p);
  return p;
}

/** The tile under the image `src` of `symbol` (undefined: no image, nothing is asked). */
export function useLogoFill(symbol: string, src: string | undefined, fromOwn: Own): Tile {
  const [, again] = useState(0);
  const own = TILES[symbol], known = own?.sampled && own.bg && own.from === src ? { bg: own.bg, pad: own.pad } : src ? fills()[src] : undefined;
  const need = !!src && !known;
  useEffect(() => {
    if (!need || !src) return;
    let live = true;
    void ask(src, fromOwn).then(() => { if (live) again((n) => n + 1); });
    return () => { live = false; };
  }, [need, src, fromOwn]);
  return isTile(known) ? known : NEUTRAL;
}
