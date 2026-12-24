// D7-10 (#1669, docs/design/motion_loading_v5.md section 2): a skeleton in the shape of the page that is loading, chosen
// by address, so a cold start at /safety shows Safety's shape and the real page replaces it without anything moving.
// Drawn from the measured recipes in that spec (first screen only, plus one row; phone numbers, desktop in its columns).
// Left out on purpose: whatever depends on data (halt, decision and experiment notices, "Holding 4 of 5").
// The page's name stands there at once (lib/pagetitle.ts); the bars after 300 ms (SKELETON_DELAY_MS), so a page that is
// ready sooner shows none. On a cold start they come at once: the page's own bars (boot/frame.ts) stood there already.
// Small on purpose: bars from a list of boxes, no page code. One role="status" per page; every bar aria-hidden.
import { Suspense, lazy, useEffect, useState } from "react";
import "./skeleton.css";

export const SKELETON_DELAY_MS = 300;

export type SkeletonPage = "home" | "portfolio" | "closed" | "activity" | "rules" | "lists" | "rule" | "safety" | "more"
  | "results" | "settings" | "position" | "page";

/** The page a path shows, for its skeleton (page map v6: Portfolio is /positions, Rules is /rule/…). */
export function skeletonFor(pathname: string, search = ""): SkeletonPage {
  const p = pathname.replace(/\/+$/, "") || "/";
  if (p === "/") return "home";
  if (/^\/positions\/[^/]+$/.test(p)) return "position";
  if (p === "/positions") return /(?:^|[?&])(show|view|seg|tab)=closed\b/.test(search) ? "closed" : "portfolio";
  if (p === "/activity") return "activity";
  if (p === "/rule/rules") return "rules";
  if (p === "/rule/lists") return "lists";
  if (p === "/rule" || p.startsWith("/rule/rules/")) return "rule";
  if (p === "/safety") return "safety";
  if (p === "/more") return "more";
  if (p === "/results") return "results";
  if (p === "/settings") return "settings";
  return "page";
}

const NAMES: Record<SkeletonPage, string> = {
  home: "Home", portfolio: "Portfolio", closed: "Closed", activity: "Activity", rules: "Rules", lists: "Lists", rule: "Rule",
  safety: "Safety", more: "More", results: "Results", settings: "Settings", position: "the position", page: "the page",
};

// The shapes (and their stylesheet) are a chunk of their own, fetched when a skeleton mounts: nothing is drawn for the
// first 300 ms anyway, so the first load carries only this wrapper (first-load CSS budget).
export const loadShapes = () => import("./PageShapes");
const Shape = lazy(() => loadShapes().then((m) => ({ default: m.Shape })));

/** The start's own bars (boot/frame.ts) until the page's shape is here: never an empty page between the two. */
const BARS = <div className="boot-sk">{[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="sk" />)}</div>;

/** The page's skeleton, shown only once SKELETON_DELAY_MS have passed (`delay={0}` to draw it at once, e.g. in a test). */
export function PageSkeleton({ page, delay = SKELETON_DELAY_MS, title = null }: { page: SkeletonPage; delay?: number; /** the page's name, when its address says it */ title?: string | null }) {
  const [shown, setShown] = useState(delay <= 0);
  useEffect(() => {
    void loadShapes(); // fetched at once, drawn after the delay
    if (delay <= 0) return;
    const t = setTimeout(() => setShown(true), delay);
    return () => clearTimeout(t);
  }, [delay]);
  return (
    <div className="psk" role="status" aria-busy="true" aria-label={`Loading ${NAMES[page]}`} data-page={page}>
      {title && <div className="page-title" aria-hidden="true">{title}</div>}
      {shown && <div className={title ? "psk-titled" : undefined} aria-hidden="true"><Suspense fallback={BARS}><Shape page={page} /></Suspense></div>}
    </div>
  );
}

