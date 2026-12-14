// The cache keys of the kb_* answers, as the web's pages use them (Shell.tsx, useBook.ts, Live.tsx). One list, so a
// screen on either app that asks for the same answer shares it, and an invalidation after a command reaches every
// screen. The web adopts this module when its lanes settle (M33 issue "move the pure modules").
export const qk = {
  me: () => ["me"] as const,
  runs: () => ["runs"] as const,
  overview: (run: number | undefined) => ["overview", run] as const,
  book: (run: number | undefined) => ["book", run] as const,
  equitySeries: (run: number | undefined) => ["equity_series", run] as const,
  health: () => ["health"] as const,
};
