// @vitest-environment jsdom
// P7-2 (#1633; owner's decision 17 Dec 2026): the shell opens on the last visit's figures, always with their time and
// an updating mark, then the live answers replace them. Stored figures never drive a safety state: the halt bar, the
// risk strip and the meters wait for live answers, and every page but Home (Safety's Pause and Sell everything) waits.
import { Route } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { client, mount, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import { Live, loadLow } from "./pages/Home";
import { emptyOverview, paperRun } from "./pages/testkit";
import type { Snapshot } from "./lib/snapshot";
await loadLow(); // Home's second file, as on a page that has settled

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const AT = new Date("2026-12-16T21:50:00").getTime();
// a run that a limit ended: live, the shell shows a red halt bar for it
const run = paperRun({ id: 7, amount_usd: 95000, status: "halted", end_reason: "drawdown 12%" });
const daily = [{ session: "2026-12-15", pnl: 0, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0, trades: 0 },
  { session: "2026-12-16", pnl: 1234.5, pnl_venue: 0, pnl_shadow: 0, spy_ret: 0, trades: 1 }];
const snap: Snapshot = { v: 1, uid: "owner", at: AT, runs: [run], runId: 7, overview: { ...emptyOverview(run), daily }, book: null, series: null };
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const hm = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(AT);

afterEach(async () => { await unmount(); });

const open = (path: string) => mount(<Shell snapshot={snap} />, { path, route: "/", children: <>
  <Route index element={<Live />} />
  <Route path="safety" element={<div>SAFETY PAGE: Pause buying, Sell everything</div>} />
</> });

describe("the last visit's figures at start", () => {
  it("Home shows them at once with their time and an updating mark, and no safety state from them", async () => {
    await open("/");
    expect(page()).toContain("$96,234.50");
    expect(page()).toContain(`as of ${hm} · updating`);
    expect(document.querySelector(".haltbar")).toBeNull();
    expect(page()).not.toContain("Run ended by a limit");
  });

  it("the live answers replace them: the time mark goes, and the safety state is drawn from live data", async () => {
    await open("/");
    await act(async () => {
      client.setQueryData(["runs"], [run]);
      client.setQueryData(["overview", 7], { ...emptyOverview(run), daily });
    });
    await settle(20);
    // the book and the line are still the stored ones: they stay, under their time, until the live ones are here
    expect(page()).toContain("updating");
    await act(async () => { client.setQueryData(["book", 7], null); client.setQueryData(["equity_series", 7], []); });
    await settle(20);
    expect(page()).not.toContain("updating");
    expect(page()).toContain("Run ended by a limit");
  });

  it("Safety (Pause, Sell everything) never opens on stored figures: it waits for the live answers", async () => {
    await open("/safety");
    expect(page()).not.toContain("SAFETY PAGE");
    await act(async () => {
      client.setQueryData(["runs"], [run]);
      client.setQueryData(["overview", 7], { ...emptyOverview(run), daily });
    });
    await settle(20);
    expect(page()).toContain("SAFETY PAGE");
  });

  it("offline, Home says offline and the time; another page says it needs a connection", async () => {
    const was = Object.getOwnPropertyDescriptor(navigator, "onLine");
    Object.defineProperty(navigator, "onLine", { configurable: true, get: () => false });
    try {
      await open("/");
      expect(page()).toContain(`offline · as of ${hm}`);
      await open("/safety");
      expect(page()).toContain(`Offline · as of ${hm}`);
      expect(page()).not.toContain("SAFETY PAGE");
    } finally { if (was) Object.defineProperty(navigator, "onLine", was); else delete (navigator as { onLine?: boolean }).onLine; }
  });

  it("without a snapshot nothing changes: a skeleton until the first answer", async () => {
    await mount(<Shell />, { path: "/", route: "/", children: <Route index element={<Live />} /> });
    expect(page()).not.toContain("as of");
    expect(document.querySelector(".psk[role=status]")).not.toBeNull(); // D7-10: the page's skeleton (its bars after 300 ms)
  });
});
