// @vitest-environment jsdom
// W4-09 (#1189): the level select asks before it sends set_level, and one intent has one idempotency key: a second
// click or a retry of the same command sends the same key (kb_command queues it once).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, unmount } from "../a11y/dom";
import { emptyOverview, paperRun } from "./testkit";
import { Controls } from "./Controls";
import { intentKeys } from "../lib/intentkey";

const sent = vi.hoisted(() => ({ calls: [] as { kind: string; payload: unknown; idem: string }[], fail: 0 }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, api: { command: async (kind: string, payload: unknown, idem: string) => {
    sent.calls.push({ kind, payload, idem });
    if (sent.fail > 0) { sent.fail--; throw new Error("network down"); }
    return { queued: true };
  } } };
});

const run = paperRun({ level: "balanced" });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (name: string) => [...document.querySelectorAll("button")].find((b) => b.textContent === name)!;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

beforeEach(() => { sent.calls = []; sent.fail = 0; });
afterEach(async () => { await unmount(); });

describe("Controls: level change and command keys", () => {
  it("choosing a level sends nothing until confirmed; Cancel sends nothing at all", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    const select = document.querySelector("select")!;
    await act(async () => { select.value = "aggressive"; select.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(sent.calls).toEqual([]);
    expect(page()).toContain("Switch to Hunter from the next session? The book may then hold up to 100% of the pot");
    await act(async () => { button("Cancel").click(); });
    expect(sent.calls).toEqual([]);
    expect(page()).not.toContain("Switch to Hunter");
  });

  it("a double click and a retry after an error all carry one key (kb_command queues it once)", async () => {
    sent.fail = 2;
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    const select = document.querySelector("select")!;
    await act(async () => { select.value = "aggressive"; select.dispatchEvent(new Event("change", { bubbles: true })); });
    await act(async () => { button("Switch level").click(); button("Switch level").click(); });
    await settle();
    expect(page()).toContain("The command was not sent: network down.");
    await act(async () => { button("Switch level").click(); });
    await settle();
    expect(sent.calls.length).toBeGreaterThanOrEqual(2);
    expect(new Set(sent.calls.map((c) => JSON.stringify([c.kind, c.payload])))).toEqual(new Set([JSON.stringify(["set_level", { level: "aggressive" }])]));
    expect(new Set(sent.calls.map((c) => c.idem)).size).toBe(1);
    expect(page()).not.toContain("Switch to Hunter");
  });

  it("pause: one intent one key; the next pause after an answer is a new intent", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    await act(async () => { button("Pause entries").click(); });
    await settle();
    await act(async () => { button("Pause entries").click(); });
    await settle();
    expect(sent.calls).toHaveLength(2);
    expect(sent.calls[0].idem).not.toBe(sent.calls[1].idem);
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
