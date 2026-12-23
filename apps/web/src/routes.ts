// Every screen that is not the first one (sign-in, Home) is its own chunk, fetched when its route is first shown.
// The loaders live here so main.tsx can build the lazy components and the nav can warm a chunk on hover or focus.
export const ROUTE_LOADERS = {
  "/positions": () => import("./pages/Positions"),
  "/positions/:id": () => import("./pages/TradeDetail"),
  "/activity": () => import("./pages/Activity"),
  "/more": () => import("./pages/More"),
  "/results": () => import("./pages/Results"),
  "/safety": () => import("./pages/Safety"),
  "/rule": () => import("./pages/Rule"),
  // Stock lists and themes in the Rule area (owner, 14 Dec 2026)
  "/rule/lists": () => import("./pages/StockLists"),
  // Decision 25, the rule-card builder (#1341 #1342): R3 library, R4/R6 one rule, R7/R8 behind their own addresses
  "/rule/rules": () => import("./pages/Rules"),
  "/rule/rules/:id": () => import("./pages/RuleScreen"),
  "/rule/rules/:id/later": () => import("./pages/RuleExperiment"),
  "/settings": () => import("./pages/Settings"),
  "/start": () => import("./pages/Onboarding"),
  "/how": () => import("./pages/HowItDecides"),
  // The single rule builder (owner, 23 Dec 2026): New rule, the twelve steps, a saved rule; one chunk with its own stylesheet
  "/profiles/custom": () => import("./profiles/builder"),
  // F5 (#1915): a side run (#1910), simulated each evening next to the main run
  "/side/:id": () => import("./profiles/SideRunPage"),
} as const;

export type LazyRoute = keyof typeof ROUTE_LOADERS;
export const isLazyRoute = (to: string): to is LazyRoute => Object.prototype.hasOwnProperty.call(ROUTE_LOADERS, to);

/** Start fetching a route's chunk before the click lands. Home ("/") is in the first load, so it is a no-op there.
 *  A failed warm-up is ignored: the real navigation retries the import and shows its own error. */
export function preloadRoute(to: string): boolean {
  if (!isLazyRoute(to)) return false;
  void ROUTE_LOADERS[to]().catch(() => undefined);
  return true;
}

/** Page map v6 (#1600, docs/design/page_map_v6.md): where the names lead. Rules opens the library (`/rule/rules`) with
 *  the current rule's card first; its Lists segment is `/rule/lists`; the current rule's own page is `/rule`. */
export const DEST = { results: "/results", rule: "/rule", rules: "/rule/rules", lists: "/rule/lists" } as const;
