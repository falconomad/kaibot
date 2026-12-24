// @vitest-environment jsdom
// W6-31 (#1599) kept through S7-26 (#1659): every Sign out also turns off this device's notifications, then signs out.
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
vi.mock("./pushcheck", () => ({ pushSignOut: vi.fn(async () => { calls.push("push"); }) }));
vi.mock("./api", () => ({ supa: { auth: { signOut: vi.fn(async () => { calls.push("signout"); }) } } }));

import { supa } from "./api";
import { SIGNING_OUT, SIGN_OUT_FAILED } from "./leaving";
import { signOutHere } from "./signout";

const root = document.documentElement.dataset, line = () => document.querySelector(".leaving")?.textContent;
beforeEach(() => { delete root.leaving; document.querySelector(".leaving")?.remove(); });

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
  it("the tap is answered at once: the page dims and a line says why, until the gate draws the sign-in page", async () => {
    calls.length = 0;
    const done = signOutHere();
    expect(root.leaving).toBe("1");
    await vi.waitFor(() => expect(line()).toBe(SIGNING_OUT));
    void signOutHere(); // a second tap does nothing
    await done;
    expect(root.leaving).toBe("1"); // the gate takes it away with the page (main.tsx)
    expect(calls).toEqual(["push", "signout"]);
  });
  it("no connection: the page comes back and it says that nobody was signed out", async () => {
    vi.mocked(supa.auth.signOut).mockResolvedValueOnce({ error: new Error("fetch failed") } as never);
    await signOutHere();
    expect(root.leaving).toBeUndefined();
    expect(line()).toBe(SIGN_OUT_FAILED);
  });
});
