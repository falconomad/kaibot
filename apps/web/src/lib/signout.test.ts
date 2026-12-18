// W6-31 (#1599) kept through S7-26 (#1659): every Sign out also turns off this device's notifications, then signs out.
import { describe, expect, it, vi } from "vitest";

const calls: string[] = [];
vi.mock("./pushcheck", () => ({ pushSignOut: vi.fn(async () => { calls.push("push"); }) }));
vi.mock("./api", () => ({ supa: { auth: { signOut: vi.fn(async () => { calls.push("signout"); }) } } }));

import { signOutHere } from "./signout";

describe("signOutHere", () => {
  it("turns off this device's notifications first, then signs out", async () => {
    calls.length = 0;
    await signOutHere();
    expect(calls).toEqual(["push", "signout"]);
  });
  it("still signs out when turning off notifications fails", async () => {
    const m = await import("./pushcheck");
    vi.mocked(m.pushSignOut).mockRejectedValueOnce(new Error("no service worker"));
    calls.length = 0;
    await signOutHere();
    expect(calls).toEqual(["signout"]);
  });
});
