// @vitest-environment jsdom
// M38 colour v6: Safety's checks turn over (a button with aria-expanded), a failing one says its problem on the front and
// keeps Details one tap away, and "Stop orders" says what the book says, never "4 of 4 have one" for a rule without stops.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, unmount } from "../a11y/dom";
import { stopsCheck } from "../lib/safetychecks";
import { UNKNOWN_STOPS, type StopFacts } from "../lib/stopfacts";
import { Health } from "./Safety";
import { ctxFor, emptyOverview, paperRun } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));
beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

const run = paperRun();
const byDesign: StopFacts = { ...UNKNOWN_STOPS, known: true, n: 4, byDesign: ["GM", "KO", "JPM", "CAT"], cadence: "weekly", endPct: 21 };
const show = async (detail: Record<string, unknown> = {}, stops: StopFacts = byDesign) => {
  const now = new Date().toISOString();
  const heartbeat = [{ process: "engine", ts: now, detail: { state: "managing", account_clean: true, ...detail } as never }, { process: "watchdog", ts: now, detail: { state: "watching" } }];
  await mount(<Health />, { ctx: ctxFor(run, { overview: { ...emptyOverview(run), heartbeat }, stops }),
    seeds: [{ key: ["health"], data: { now, heartbeat, halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }] });
};
const tile = (name: string) => all<HTMLLIElement>(".ck").find((l) => l.querySelector(".ck-flip")!.textContent!.trim().startsWith(name))!;
const flip = (name: string) => tile(name).querySelector<HTMLButtonElement>(".ck-flip")!;

describe("Safety's check tiles", () => {
  it("a passed check turns over to its line and its sheet, and back", async () => {
    await show();
    const b = flip("Paper account");
    expect(tile("Paper account").dataset.state).toBe("ok");
    expect(b.textContent).toBe("Paper account Clean OK");
    expect(b.getAttribute("aria-expanded")).toBe("false");
    expect(tile("Paper account").querySelector(".ck-more")).toBeNull();
    await activate(b);
    expect(b.getAttribute("aria-expanded")).toBe("true");
    await activate(tile("Paper account").querySelector<HTMLButtonElement>(".ck-more")!);
    expect(q('[role="dialog"]')!.textContent).toContain("The paper account holds only what kaibo placed.");
    await activate(b);
    expect(b.getAttribute("aria-expanded")).toBe("false");
  });
  it("a failing check says its problem on the front, with Details there at once", async () => {
    await show({ account_clean: false });
    const t = tile("Paper account");
    expect(t.className).toContain("ck-problem");
    expect(t.querySelector(".ck-face")!.textContent).toContain("Has positions or orders kaibo didn't place");
    expect(t.querySelector(".ck-more")).not.toBeNull();
  });
  it("Stop orders: not in use for a rule without stops; the count only from the book", async () => {
    await show();
    expect(flip("Stop orders").textContent).toBe("Stop orders This rule uses no stops: it sells by its list Not in use");
    expect(document.body.textContent).not.toContain("4 of 4");
    expect(stopsCheck(UNKNOWN_STOPS)).toBeNull();
    expect(stopsCheck({ ...byDesign, byDesign: [], resting: ["A", "B", "C", "D"] })).toEqual({ state: "ok", line: "4 of 4 stocks have one" });
    expect(stopsCheck({ ...byDesign, byDesign: [], resting: ["A", "B", "C"], missing: ["D"] })).toEqual({ state: "problem", line: "1 of 4 stocks should have one and has none" });
  });
  it("the controls come before the checks, with the same two commands", async () => {
    await show();
    const c = q('section[aria-labelledby="ctl-h"]')!;
    expect(c.textContent).toContain("Pause buying");
    expect(c.textContent).toContain("Sell everything and end the run…");
    expect(c.compareDocumentPosition(q(".ck-grid")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
