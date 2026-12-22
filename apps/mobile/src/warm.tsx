import { router, usePathname } from "expo-router";
import { useEffect, useRef } from "react";

/** The four other tabs are built while the owner reads the first one, one after another, so the first tap on a tab finds its
 *  page ready. */
const WARM = ["/positions", "/rule/rules", "/safety", "/more"] as const, FIRST = 1500, EACH = 450;
/** A tab the owner has been to is left alone: building it again would open it without its address's own part (Closed
 *  would turn into Open under her thumb). */
export function Warm({ ready }: { ready: boolean }) {
  const path = usePathname(), been = useRef(new Set<string>());
  useEffect(() => { been.current.add(path); }, [path]);
  useEffect(() => {
    if (!ready) return;
    const ids = WARM.map((to, i) => setTimeout(() => { if (!been.current.has(to)) router.prefetch(to); }, FIRST + i * EACH));
    return () => ids.forEach(clearTimeout);
  }, [ready]);
  return null;
}
