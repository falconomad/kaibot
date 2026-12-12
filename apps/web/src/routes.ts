// Every screen that is not the first one (sign-in, Home) is its own chunk, fetched when its route is first shown.
// The loaders live here so main.tsx can build the lazy components and the nav can warm a chunk on hover or focus.
export const ROUTE_LOADERS = {
  "/positions": () => import("./pages/Positions"),
  "/positions/:id": () => import("./pages/TradeDetail"),
  "/activity": () => import("./pages/Tape"),
  "/more": () => import("./pages/More"),
  "/results": () => import("./pages/Results"),
  "/health": () => import("./pages/Health"),
  "/rule": () => import("./pages/Rule"),
  "/rule/retired": () => import("./pages/Strategy"),
  "/rule/retired/fine-tune": () => import("./pages/FineTune"),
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
