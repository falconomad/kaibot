// @vitest-environment jsdom
// #1319 (UI-01): with a run in progress, starting over sells every stock of that run and ends it (the engine's
// `new_run` waits for a flat book). The wizard opens on a step 0 that says what is held; the last button is red and
// names the count. With no run in progress the wizard is the four steps it was.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { Onboarding } from "./Onboarding";
import { paperRun } from "./testkit";
import { RAW_BOOK } from "./testkit-book";
import { parseBook } from "../lib/book";

const rec = vi.hoisted(() => ({ newRun: vi.fn(async (..._a: unknown[]) => ({ queued: true })) }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "newRun" ? rec.newRun : never) }) };
});

const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (label: string | RegExp) => all<HTMLButtonElement>("button").find((b) => (typeof label === "string" ? b.textContent === label : label.test(b.textContent ?? "")));
const click = async (label: string | RegExp) => {
  const b = button(label);
  if (!b) throw new Error(`no button "${label}" in: ${page().slice(0, 300)}`);
  await doing(() => { b.click(); });
  await settle();
};
const at = { path: "/start", route: "/start" };
const running = paperRun({ id: 1, label: "Paper 1", started_on: "2026-11-16" });

beforeEach(() => { reducedMotionOn(); rec.newRun.mockClear(); });
afterEach(async () => { await unmount(); });

async function throughSteps() {
  await click("Next"); await click("Next");
  const tick = q<HTMLInputElement>('input[type="checkbox"]')!;
  await doing(() => { tick.click(); });
  await click("Next");
}

describe("Start over with a run in progress", () => {
  it("step 0 names the count, the value, the start date and that it sells and ends the run; Keep my run is the primary", async () => {
    await mount(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [running] }, { key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await settle();
    const t = page();
    expect(t).toContain("You have a run in progress");
    expect(t).toContain("Paper 1: 4 stocks worth $3,051.70, pot $4,500.40, started Mon 16 Nov.");
    expect(t).toContain("Starting over sells all 4 stocks as soon as the market is open, and ends this run for good.");
    expect(t).not.toContain("How much paper money");
    expect(button("Keep my run")!.className).toBe("primary");
    expect(button("Sell all and start over")!.className).toBe("danger");
  });

  it("the steps can't be reached before what is held has loaded", async () => {
    await mount(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [running] }] });
    await settle();
    expect(page()).toContain("Loading what this run holds…");
    expect(button("Sell all and start over")!.disabled).toBe(true);
  });

  it("Sell all and start over leads to the steps; the last one repeats it, and its red button names the count", async () => {
    await mount(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [running] }, { key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await settle();
    await click("Sell all and start over");
    expect(page()).toContain("How much paper money should kaibo trade?");
    expect(q<HTMLInputElement>('input[aria-label="Amount in US dollars"]')!.value).toBe("$4,500"); // #1335 g: from the pot ($4,500.40)
    await throughSteps();
    expect(page()).toContain("This sells all 4 stocks of your current run (about $3,051.70) as soon as the market is open, and ends that run for good.");
    const last = button("Sell 4 stocks and start the new run")!;
    expect(last.className).toBe("destructive");
    expect(all("button.primary").length).toBe(0);
    await doing(() => { last.click(); });
    expect(rec.newRun).toHaveBeenCalledTimes(1);
  });
});

describe("Start a run with no run in progress", () => {
  it("opens on the amount, and the last step is the blue Start paper run, with no word about selling", async () => {
    await mount(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [paperRun({ status: "ended" })] }] });
    await settle();
    expect(page()).toContain("How much paper money should kaibo trade?");
    expect(page()).not.toContain("run in progress");
    await throughSteps();
    expect(button("Start paper run")!.className).toBe("primary");
    expect(page()).not.toMatch(/sells|Sell /);
  });
});

describe("W6-2 (#1576): a retried start is queued once", () => {
  it("a retry after a lost answer sends the same key; another amount is a new intent", async () => {
    rec.newRun.mockImplementationOnce(async () => { throw new Error("network down"); });
    await mount(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [paperRun({ status: "ended" })] }] });
    await settle();
    await throughSteps();
    await click("Start paper run");
    expect(page()).toContain("The new run was not confirmed: network down");
    await click("Start paper run");
    expect(rec.newRun).toHaveBeenCalledTimes(2);
    const [a, b] = rec.newRun.mock.calls;
    expect(a[2]).toBeTruthy();
    expect(b[2]).toBe(a[2]);
    expect(b.slice(0, 2)).toEqual([5000, "balanced"]);
  });

  it("a new run already waiting for the engine: the wizard says so and does not send a second", async () => {
    await mount(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [paperRun({ status: "ended" })] },
      { key: ["health"], data: { heartbeat: [], pending_commands: [{ kind: "new_run", ts: "2026-12-12T02:00:00Z" }] } }] });
    await settle();
    await throughSteps();
    expect(page()).toContain("A new run is already waiting for kaibo");
    expect(button("Start paper run")!.disabled).toBe(true);
  });
});
