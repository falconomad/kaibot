// D7-1 shared tile (#1660, docs/design/motion_loading_v5.md section 1): the company tile and the ticker move between a
// holding row and its position page (320 ms, navtransitions.css `.kb-tile`). Only those two are named, and only while
// the navigation runs:
//   - a press on a holding row that opens a position names that one row (shareTile, by the row's key: Home may list a
//     symbol twice), and the position page of that symbol names its header; the browser pairs the two names;
//   - the names stay through the visit to that page, so Back pairs the header with the same row again, and are released
//     (releaseTile) a moment after the page is left: a long list never carries names;
//   - a position opened any other way (Activity, a link, a deep link) has no pressed row, so no names: the plain slide.
// The hidden kept page is display:none and is not captured, so a name exists once on the shown page.
import { useSyncExternalStore, type CSSProperties } from "react";
import type { QueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { STALE } from "./poll";

type Shared = { symbol: string; key: string } | null;
let shared: Shared = null;
let timer: ReturnType<typeof setTimeout> | null = null;
const subs = new Set<() => void>();
const set = (next: Shared) => { shared = next; for (const f of subs) f(); };

/** How long the names outlive the page they were for: the tile's transition (--d-slow, 320 ms) and a margin. */
export const RELEASE_MS = 400;

/** A view-transition-name from a ticker ("BRK.B" -> "BRK_B"): letters, digits, "-" and "_" only. */
const ident = (s: string) => s.replace(/[^A-Za-z0-9_-]/g, "_");
export const tileName = (symbol: string) => `kb-tile-${ident(symbol)}`;
export const symName = (symbol: string) => `kb-sym-${ident(symbol)}`;

/** A row was pressed and opens its position: that row and the position page of `symbol` carry the names. */
export function shareTile(symbol: string, key: string) {
  if (timer) { clearTimeout(timer); timer = null; }
  set({ symbol, key });
}
/** The position page of `symbol` was left: the names go once the transition has run. */
export function releaseTile(symbol: string, ms = RELEASE_MS) {
  if (shared?.symbol !== symbol) return;
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => { timer = null; if (shared?.symbol === symbol) set(null); }, ms);
}
/** Tests only. */
export const resetSharedTile = () => { if (timer) clearTimeout(timer); timer = null; shared = null; };

const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
const read = () => shared;

/** The style that names an element for the shared move, or undefined. `key`: the row's key (a row is named only when it
 *  was the one pressed); without it, the position page (named for its symbol). */
export function useSharedName(symbol: string, part: "tile" | "sym", key?: string): CSSProperties | undefined {
  const s = useSyncExternalStore(subscribe, read, () => null);
  if (!s || s.symbol !== symbol || (key !== undefined && s.key !== key)) return undefined;
  return { viewTransitionName: part === "tile" ? tileName(symbol) : symName(symbol), viewTransitionClass: "kb-tile" } as CSSProperties;
}

/** One trade's query (the position page's, pages/TradeDetail.tsx). A closed trade no longer changes: kept for minutes
 *  instead of refetching on every focus. */
export const tradeQuery = (id: string | undefined) => ({ queryKey: ["trade", id], queryFn: () => api.trade(Number(id)),
  staleTime: (q: { state: { data?: { trade: { exit_ts: string | null } } | null } }) => (q.state.data?.trade.exit_ts ? STALE.daily : STALE.default) });

/** How long a pressed row waits for its position's data before it navigates anyway: the design's 300 ms before anything
 *  shows a skeleton (motion_loading_v5.md section 2), during which the previous page stays. With the data there, the new
 *  page's header is drawn in the transition's picture, so the tile has somewhere to go. */
export const WAIT_MS = 300;
/** Fetch the position's data (or find it in the cache), then navigate; never later than WAIT_MS after the press. */
export function openWhenReady(client: QueryClient, id: string, go: () => void, wait = WAIT_MS): Promise<void> {
  const q = tradeQuery(id);
  const ready = client.getQueryData(q.queryKey) !== undefined ? Promise.resolve() : client.prefetchQuery(q as never).catch(() => undefined);
  return Promise.race([ready, new Promise<void>((r) => setTimeout(r, wait))]).then(go);
}
