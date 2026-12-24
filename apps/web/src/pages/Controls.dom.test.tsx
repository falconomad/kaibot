// @vitest-environment jsdom
// W4-09 (#1189): one intent has one idempotency key: a second click or a retry of the same command sends the same key
// (kb_command queues it once). The level itself moved to the Rule page (#1340, pages/Rule.dom.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, unmount } from "../a11y/dom";
import { emptyOverview, paperRun } from "./testkit";
import { Controls } from "./Controls";
import { intentKeys } from "../lib/intentkey";

const sent = vi.hoisted(() => ({ calls: [] as { kind: string; payload: unknown; idem: string }[], fail: 0, hold: null as Promise<void> | null }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, api: { command: async (kind: string, payload: unknown, idem: string) => {
    sent.calls.push({ kind, payload, idem });
    if (sent.hold) await sent.hold;
    if (sent.fail > 0) { sent.fail--; throw new Error("network down"); }
    return { queued: true };
  } } };
});

const run = paperRun({ level: "balanced" });
const button = (name: string) => [...document.querySelectorAll("button")].find((b) => b.textContent === name)!;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

beforeEach(() => { localStorage.clear(); sent.calls = []; sent.fail = 0; sent.hold = null; });
afterEach(async () => { await unmount(); });

describe("Controls: level change and command keys", () => {
  it("#1340: the level drop-down has left Settings and the controls; Safety's row leads to the Rule page's sheet", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    expect(document.querySelector("select")).toBeNull();
  });

  it("pause: one intent one key; the next pause after an answer is a new intent", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    await act(async () => { button("Pause buying").click(); });
    await settle();
    // S7-25: while the pause waits for the engine the button takes it back (a resume); then a pause again
    await act(async () => { button("Keep buying (take back the pause)").click(); });
    await settle();
    // W8-2: the words just changed: a tap is taken again after a moment
    const at = Date.now(); vi.spyOn(Date, "now").mockReturnValue(at + 1_500);
    await act(async () => { button("Pause buying").click(); });
    vi.restoreAllMocks();
    await settle();
    expect(sent.calls.map((c) => c.kind)).toEqual(["pause", "resume", "pause"]);
    expect(sent.calls[0].idem).not.toBe(sent.calls[2].idem);
  });
});

describe("W6-1 (#1575): a queued resume can be taken back", () => {
  it("paused with a resume waiting: the button says Stay paused and sends a pause", async () => {
    const paused = paperRun({ level: "balanced", status: "paused" });
    const ov = { ...emptyOverview(paused), pending_commands: [{ kind: "resume", ts: "2026-12-12T02:00:00Z", payload: {} }] };
    await mount(<Controls run={paused} overview={ov} />);
    expect(button("Resume buying")).toBeUndefined();
    await act(async () => { button("Stay paused (take back the resume)").click(); });
    await settle();
    expect(sent.calls.map((c) => c.kind)).toEqual(["pause"]);
    expect(document.querySelector(".pause-line")?.textContent).toContain("until then you can take it back");
  });
});

describe("S7-25 (#1658): Pause buying shows the tap at once", () => {
  it("Sending… until answered; then the receipt from the answer, and a button of its own takes it back", async () => {
    let release = () => {};
    sent.hold = new Promise<void>((r) => { release = r; });
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    await act(async () => { button("Pause buying").click(); });
    await settle();
    const b = button("Sending…");
    expect(b).toBeTruthy();
    expect(b.disabled).toBe(true);
    expect(b.getAttribute("aria-busy")).toBe("true");
    await act(async () => { release(); });
    await settle();
    // the overview does not list the command yet: the page's own answer stands for it
    expect(document.querySelector(".pause-line")?.textContent).toMatch(/^Pause sent .* · waiting for the engine to apply it · until then you can take it back/);
    expect(button("Keep buying (take back the pause)")).toBeTruthy();
  });
});

describe("intentKeys", () => {
  it("same intent, same key until done; payload is part of the intent", () => {
    let n = 0;
    const k = intentKeys(() => `k${++n}`);
    expect(k.key("set_level", { level: "aggressive" })).toBe("k1");
    expect(k.key("set_level", { level: "aggressive" })).toBe("k1");
    expect(k.key("set_level", { level: "conservative" })).toBe("k2");
    k.done("set_level", { level: "aggressive" });
    expect(k.key("set_level", { level: "aggressive" })).toBe("k3");
  });
});
