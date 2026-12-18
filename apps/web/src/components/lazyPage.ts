// P7-3 (#1634): a page's chunk, loaded once. React.lazy suspends on the first render of every page, even when the chunk
// is already in memory (warmed at idle or on hover), and a new Suspense boundary then shows its skeleton for at least
// React's 300 ms. A page made here renders at once when its module is loaded; when it is not, it suspends, and since a
// navigation is a transition and the shell has one Suspense above the page area, the page on screen stays until the new
// one is ready (no skeleton). `preload` fetches the chunk and makes it ready; a failed import is retried on the next try.
import { createElement, use, type ComponentType } from "react";

export interface LazyPage<P extends object> {
  (props: P): ReturnType<typeof createElement>;
  /** Fetch the chunk now (idle warm-up, hover). Never throws. */
  preload: () => Promise<void>;
  /** True once the module is loaded: the page renders without suspending. */
  ready: () => boolean;
}

export function lazyPage<M, P extends object = Record<string, never>>(load: () => Promise<M>, pick: (m: M) => ComponentType<P>): LazyPage<P> {
  let comp: ComponentType<P> | null = null;
  let pending: Promise<void> | null = null;
  const start = () => (pending ??= load().then((m) => { comp = pick(m); }, (e: unknown) => { pending = null; throw e; }));
  const Page = Object.assign((props: P) => {
    if (!comp) use(start());
    return createElement(comp!, props);
  }, { preload: () => start().catch(() => undefined), ready: () => comp !== null }) as LazyPage<P>;
  return Page;
}
