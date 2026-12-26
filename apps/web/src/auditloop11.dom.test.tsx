// @vitest-environment jsdom
// Audit loop, round 11 (the phones': apps/mobile/src/__tests__/auditloop11.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { PART_SAID, partWeek } from "./auditloop11.testkit";
import { parseBook } from "./lib/book";
import { Tape } from "./pages/Activity";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

// ---------------------------------------------------------------- R11-APP-1
const RUN = paperRun({ id: 7, amount_usd: 10_000, started_on: "2026-11-16" });
async function pages(step: "sent" | "closed" | "next", older = false) {
  const w = partWeek(step, older); at(w.now);
  const overview = { ...emptyOverview(RUN), heartbeat: [{ process: "engine", ts: w.now, detail: { state: "managing", trading_state: "active", entry_block: null } }] } as unknown as Overview;
  const o = { ctx: ctxFor(RUN, { overview }), seeds: [{ key: ["health"], data: { now: w.now, events: w.events, heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["md-plan", 7], data: w.plan },
    { key: ["book", 7], data: parseBook(w.book, 7) }, { key: ["trades", 7, 0], data: { total: 0, rows: [] } }, { key: ["tape", 7], data: { pages: [w.tape], pageParams: [undefined] } }, { key: ["md-sold", 7, 50], data: [] }] };
  await mount(<Positions />, o); await settle(); const list = page();
  await mount(<Tape />, o); await settle(); const activity = page(), row = [...document.querySelectorAll("button")].find((b) => /decided|Plan for/i.test(b.textContent ?? ""));
  if (row) { await act(async () => row.click()); await settle(); }
  return { list, activity, sheet: page() };
}
it.each(PART_SAID)("R11-APP-1: an order filled in part is never called filled: %s, older database: %s", async (step, older, rows) => {
  const p = await pages(step, older);
  expect(p.list).toContain("At the close of Wed 16 Dec");
  for (const [symbol, line, tag] of rows) expect(p.list).toMatch(new RegExp(`${symbol}\\s?${line}\\s?${tag}`));
  expect(p.activity).not.toContain("all filled");
  if (step === "closed") { expect(p.activity).toContain("1 sold, 2 bought · 2 filled in part"); expect(p.activity).not.toContain("not filled at the close"); }
  const said = step === "sent" ? ["1 of 2 sold so far", "2 of 5 bought so far"] : ["1 of 2 sold", "2 of 5 bought"];
  for (const s of said) expect(p.sheet).toContain(s);
  expect(p.sheet).toContain("its orders went out at the close of Wed 16 Dec");
});
it("R11-APP-1: the day after, the last plan names the part; an older database cannot tell and says no more than it knows", async () => {
  expect((await pages("next")).activity).toContain("Last plan (Wed 16 Dec): 2 of 2 buys filled, 1 in part");
  expect((await pages("next", true)).activity).toMatch(/Last plan \(Wed 16 Dec\): 2 of 2 buys filled(?!,)/);
});
