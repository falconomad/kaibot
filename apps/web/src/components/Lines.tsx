// Home's quiet lines under the status rows, as ONE lazy chunk (pages/Home.tsx): the market notices (#378), the
// upcoming-earnings card (migration 0054), and News, the headline line (migration 0043), which stands at the top of Home
// under the pot (owner, 23 Dec 2026). One chunk on purpose: the first load
// names one file here, as it did for the notices alone, so adding the others costs the first load nothing
// (size-budget.json is nearly full).
import MarketNotices from "./Notices";
import Headlines from "./Headlines";
import UpcomingEarnings from "./UpcomingEarnings";
import { ErrorBoundary } from "./ErrorBoundary";
import type { Freshness } from "../lib/freshness";
import type { Viewer } from "../lib/headlines";

/** `viewer`: who is looking. Only the owner reaches Home today (main.tsx sends an invited member to their own page and
 *  every read here is owner-only in the database), and the page says the same rule again (#634): the market notices
 *  are for the owner alone, and anyone else would get the public (SEC) headlines only (lib/headlines.ts visibleTo).
 *  `earnings`: show the upcoming-earnings card (a paper run that is not over). */
export default function Lines({ viewer, earnings, held }: { viewer: Viewer; earnings: boolean;
  /** W-6: the symbols of the stocks held (the book Home has loaded), so the earnings card can say which of them the
   *  calendar has no date for; undefined while the book is not read */
  held?: readonly string[] | null }) {
  return (
    <>
      {/* #738: one boundary each, so a broken notice row does not take the headlines (or Home) with it */}
      {viewer === "owner" && <ErrorBoundary name="Market notices"><MarketNotices /></ErrorBoundary>}
      {/* #797: the held stocks' next earnings (Alpha Vantage, owner only: personal licence); display only */}
      {viewer === "owner" && earnings && <ErrorBoundary name="Upcoming earnings"><UpcomingEarnings held={held} /></ErrorBoundary>}
    </>
  );
}

/** The headline line, at the top of Home. `fresh`: how fresh the news feed is (lib/freshness.ts newsFreshness), said on
 *  the card when not live. */
export function News({ viewer, fresh }: { viewer: Viewer; fresh?: Freshness | null }) {
  return <ErrorBoundary name="Headlines"><Headlines viewer={viewer} fresh={fresh} /></ErrorBoundary>;
}
