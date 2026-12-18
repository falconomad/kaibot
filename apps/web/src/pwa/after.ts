// P7-5 (#1636): the service worker is registered only once the first screen has its data, so neither its install nor
// its later downloads compete with the first screen's code and data. In the first load (main.tsx), so kept tiny.
import type { QueryClient } from "@tanstack/react-query";

/** `cb` once, when the shell's overview first answers, or after `fallbackMs` (signed out, a refusal, a slow start). */
export function afterFirstData(qc: QueryClient, cb: () => void, fallbackMs = 6_000): void {
  let done = false;
  const go = () => { if (done) return; done = true; unsub(); clearTimeout(t); cb(); };
  const unsub = qc.getQueryCache().subscribe((e) => {
    if (e.type === "updated" && e.action.type === "success" && e.query.queryKey[0] === "overview") go();
  });
  const t = setTimeout(go, fallbackMs);
}
