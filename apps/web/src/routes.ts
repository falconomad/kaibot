// Every screen that is not the first one (sign-in, Home) is its own chunk, fetched when its route is first shown.
// The loaders live here so main.tsx can build the lazy components and the nav can warm a chunk on hover or focus.
export const ROUTE_LOADERS = {
  "/positions": () => import("./pages/Positions"),
  "/positions/:id": () => import("./pages/TradeDetail"),
  "/activity": () => import("./pages/Tape"),
  "/more": () => import("./pages/More"),
  "/results": () => import("./pages/Results"),
  "/safety": () => import("./pages/Health"),
  "/rule": () => import("./pages/Rule"),
  "/rule/retired": () => import("./pages/Strategy"),
  "/rule/retired/fine-tune": () => import("./pages/FineTune"),
  // Stock lists and themes in the Rule area (owner, 14 Dec 2026)
  "/rule/lists": () => import("./pages/StockLists"),
  // Decision 25, the rule-card builder (#1341 #1342): R3 library, R4/R6 one rule, R7/R8 behind their own addresses
  "/rule/rules": () => import("./pages/Rules"),
  "/rule/rules/:id": () => import("./pages/RuleResult"),
  "/rule/rules/:id/later": () => import("./pages/RuleLater"),
  "/settings": () => import("./pages/Settings"),
  "/start": () => import("./pages/Onboarding"),
  "/how": () => import("./pages/HowItDecides"),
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

/** Page map v5 (#1322): where the Results and Rule names lead. Lanes web4 (#1321, `/results`) and web5 (#1338, `/rule`)
 *  build those pages; until their routes are on main the names lead to the pages they replace, and the old addresses
 *  keep working. When a target lands: point it here, add its loader, and redirect the old address in main.tsx. */
export const DEST = { results: "/results", rule: "/rule" } as const;
