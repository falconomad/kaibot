// Themes as stock lists (owner, 14 Dec 2026: "our themes and custom list section ... were really good").
// A theme is a named group of stocks from the config (`themes`, with data/themes.json as the fallback). In the Rule
// area a theme is never a setting of its own: picking one or more themes saves a snapshot of their stocks as one of
// the owner's lists ("Theme: Semiconductors"), after the ticker check, and a rule picks from that list
// (0073: universe {kind: "list", list_id}). After that it is an ordinary list and can be edited like any other.
import type { Themes } from "./config";
import { MAX_NAME, MAX_TICKERS } from "./tickers";

export const THEME_PREFIX = "Theme: ";

/** The stocks of the chosen themes, in the order the themes were picked, each once. */
export function themeUnion(themes: Themes, keys: string[]): string[] {
  const out: string[] = [];
  for (const k of keys) for (const s of themes[k]?.symbols ?? []) {
    const u = String(s).toUpperCase();
    if (!out.includes(u)) out.push(u);
  }
  return out;
}

/** "Theme: Semiconductors", "Theme: Semiconductors + Big Tech", or, past the server's name limit,
 *  "Theme: Semiconductors + 3 more". Never longer than MAX_NAME. */
export function themeListName(labels: string[]): string {
  if (!labels.length) return "";
  const all = THEME_PREFIX + labels.join(" + ");
  if (all.length <= MAX_NAME) return all;
  for (let n = labels.length - 1; n >= 1; n--) {
    const s = `${THEME_PREFIX}${labels.slice(0, n).join(" + ")} + ${labels.length - n} more`;
    if (s.length <= MAX_NAME) return s;
  }
  return (THEME_PREFIX + labels[0]).slice(0, MAX_NAME);
}

/** A name no saved list has yet: saving a theme never overwrites a list the owner may have edited. */
export function freeName(name: string, taken: string[]): string {
  const have = new Set(taken.map((t) => t.trim().toLowerCase()));
  if (!have.has(name.toLowerCase())) return name;
  for (let i = 2; i < 100; i++) {
    const tail = ` (${i})`;
    const s = name.slice(0, MAX_NAME - tail.length) + tail;
    if (!have.has(s.toLowerCase())) return s;
  }
  return name;
}

/** Why the chosen themes cannot be saved as a list yet, or null. */
export function themeBlocker(keys: string[], symbols: string[]): string | null {
  if (!keys.length) return "Pick a theme first.";
  if (symbols.length > MAX_TICKERS) return `These themes hold ${symbols.length} stocks; a list holds at most ${MAX_TICKERS}. Remove a theme.`;
  return null;
}
