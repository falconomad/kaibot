// @vitest-environment jsdom
// Safety's controls keep one place: when the engine's health lands (or fails) while Sell everything is being sent, its
// question, its command and its error stay. Before, the page drew them in another place and they started again.
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { activate, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { Health } from "./Safety";
import { ctxFor, emptyOverview, paperRun } from "./testkit";

const net = vi.hoisted(() => ({ health: [] as { yes: (v: unknown) => void; no: (e: Error) => void }[], sent: [] as unknown[][], fail: null as null | ((e: Error) => void) }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  return { ...kit, api: { ...kit.api, health: () => new Promise((yes, no) => { net.health.push({ yes, no }); }),
    command: (...a: unknown[]) => { net.sent.push(a); return new Promise((_, no) => { net.fail = no; }); } } };
});
beforeEach(() => { reducedMotionOn(); net.health = []; net.sent = []; net.fail = null; });
// a command always ends (lib/writes.ts, 20 s): the next test starts with none on its way
afterEach(async () => { await act(async () => { net.fail?.(new Error("the test is over")); }); await unmount(); localStorage.clear(); });

const run = paperRun();
const button = (t: string) => [...document.querySelectorAll("button")].find((b) => (b.querySelector(".lc-words b") ?? b).textContent === t)!;
/** the question's own button that sells */
const sell = () => [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button.danger')][0];
const H = { now: new Date().toISOString(), heartbeat: [], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } };

it.each(["lands", "fails"])("the health answer %s while the sale is being sent", async (how) => {
  await mount(<Health />, { ctx: ctxFor(run, { overview: emptyOverview(run) }) });
  await activate(button("Sell everything and end the run…"));
  await activate(sell());
  expect(net.sent).toHaveLength(1);
  await act(async () => { for (const h of net.health) { if (how === "lands") h.yes(H); else h.no(new Error("no health")); } });
  await settle(50);
  if (how === "lands") expect(document.body.textContent).toContain("Safety checks");
  expect(q('[role="dialog"]')).not.toBeNull();
  await act(async () => { net.fail!(new Error("boom")); });
  await settle(20);
  expect(document.body.textContent).toContain("No answer to the command (boom): it may have arrived.");
  await activate(sell());
  expect(net.sent[1]).toEqual(net.sent[0]);
});
