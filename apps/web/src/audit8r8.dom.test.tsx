// @vitest-environment jsdom
// Audit 8, round 8: the Portfolio table can be moved sideways; what is said when an answer was lost ("who is this?", an
// accepted difference, Safety's commands) is only what is known. The agreement: signup.dom.test.tsx; a paper experiment:
// pages/RuleExperiment.dom.test.tsx; the phones: apps/mobile/src/__tests__/auth.test.tsx and rules.test.tsx.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { all, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { SafetyFallback } from "./components/SafetyFallback";
import { queueErrorText } from "./lib/reconcile";
import { commandFailed } from "./lib/useControls";
import { NOT_SENT, refusedBy } from "./lib/writes";
import css from "./pages/positions.css?raw";

const net = vi.hoisted(() => ({ me: [] as unknown[], asked: 0, command: null as unknown }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api"), session = { user: { id: "u1", factors: [] }, access_token: "x.eyJhYWwiOiJhYWwxIn0.y" };
  return { ...kit, stopRealtime: () => {}, supa: { ...kit.supa, auth: { ...kit.supa.auth, getSession: async () => ({ data: { session }, error: null }) } },
    api: new Proxy({}, { get: (_t, k) => k === "claimOwner" ? async () => false : k === "command" ? async () => { throw net.command; }
      : k === "meAtSignIn" ? async () => { net.asked++; const a = net.me.length > 1 ? net.me.shift() : net.me[0]; if (a instanceof Error) throw a; return a; } : () => new Promise(() => {}) }) };
});
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (t: string) => all<HTMLButtonElement>("button").find((b) => b.textContent === t);
const err = (message: string, code = "") => Object.assign(new Error(message), { code });
const LOST = err("TypeError: Failed to fetch"), SLOW = err("canceling statement due to statement timeout", "57014"), CUT = err("terminating connection due to administrator command", "57P01");
const RAW = /fetch|canceling|terminating|TypeError|JWT|not authorised/;

beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

it("1: the holdings table is moved sideways, never up and down", () => {
  const rules = [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/\.pos-table-wrap \{([^}]*)\}/g)].map((m) => m[1]).join(" ");
  expect(rules.match(/overflow[^;]*/g)).toEqual(["overflow: auto hidden"]);
});

describe("3: a member, and only the question who they are failed", () => {
  it("says that the check failed; Try again asks again and opens their page", async () => {
    net.me = [err("boom", "XX000"), err("boom", "XX000"), { owner: false, member: true, helper: false, name: "Sam", can_invite: false }];
    document.body.innerHTML = '<div id="root"></div>';
    window.scrollTo = () => {};
    await act(async () => { await import("./main"); });
    await vi.waitFor(async () => { await settle(50); expect(page()).toMatch(/Couldn't check|Not your dashboard/); }, { timeout: 5000 });
    expect(page()).toContain("Couldn't check who owns this dashboard");
    expect(page()).not.toContain("Not your dashboard");
    const before = net.asked;
    await act(async () => { button("Try again")!.click(); });
    await vi.waitFor(async () => { await settle(50); expect(page()).toContain("Welcome, Sam"); }, { timeout: 5000 });
    expect(net.asked).toBe(before + 1);
  }, 15_000);
});

describe("4: a lost answer is not a no, and no raw text", () => {
  it("accepting a difference", () => {
    expect(queueErrorText(LOST)).toBe("No answer came, and it may have arrived: check what is shown here before you try again.");
    expect(queueErrorText(SLOW)).toBe("Nothing was accepted: the database took too long to answer. Try again in a moment.");
  });
  it("the database's own lost connection is not a refusal: the words and the command's key agree", () => {
    expect([LOST, CUT, err("x", "08006"), SLOW, err("not authorised", "42501"), err("no", "P0001")].map(refusedBy)).toEqual([false, false, false, true, true, true]);
  });
  it("Safety's commands: may have arrived, or surely not sent, in plain words", () => {
    for (const e of [LOST, CUT, err("")]) { expect(commandFailed(e)).toMatch(/it may have arrived\. Check the state shown/); expect(commandFailed(e)).not.toMatch(RAW); expect(commandFailed(e)).not.toMatch(/refused|Nothing was sent/); }
    for (const e of [SLOW, err("not authorised", "42501"), err("JWT expired", "PGRST301")]) { expect(commandFailed(e)).toMatch(/^The command was refused: .* Nothing was sent to the engine\.$/); expect(commandFailed(e)).not.toMatch(RAW); }
    expect(commandFailed(err("this key belongs to another command (pause): nothing new was queued", "P0001"))).toContain("this key belongs to another command");
  });
  it.each([["lost", LOST, /the command may have arrived/], ["cut", CUT, /the command may have arrived/], ["refused", SLOW, /was refused: nothing was sent to the engine/], ["offline", new Error(NOT_SENT), /Not sent: you are offline/]])("the stand-in without Safety's page, %s", async (_n, e, words) => {
    net.command = e;
    await mount(<SafetyFallback retry={() => {}} />, {});
    await act(async () => { button("Pause buying")!.click(); }); await settle(10);
    expect(page()).toMatch(words);
    expect(page()).not.toMatch(RAW);
  });
});
