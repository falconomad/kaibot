// S7-7 (#1647): a tap on the tab that is already open takes its page back to the top, as in iOS apps (a tab's place is
// otherwise kept, components/KeptPages.tsx). In the first load (the shell), so it is kept tiny.
import { useEffect } from "react";
import { reducedMotion } from "../lib/a11y";

/** A tap on the tab bar's open tab, on its own first page: back to the top. */
export function useTabTapTop() {
  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.('.tabbar a[aria-current="page"]') as HTMLAnchorElement | null;
      // the link's own handler (react-router) prevents the browser's navigation, so that is not a reason to stop here
      if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      let path: string;
      try { path = new URL(a.href, window.location.href).pathname; } catch { return; }
      if (path !== window.location.pathname || window.scrollY <= 0) return;
      window.scrollTo?.({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);
}
