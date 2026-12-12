// @vitest-environment jsdom
// Audit 4, M-4 (#1231): a cold start with no connection showed "Couldn't check who owns this dashboard" with a Sign out
// button one thumb away. Offline it now says "You seem to be offline. Nothing in the engine changed." with Try again
// only, and tries again by itself on the `online` event.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { doing, mount, reducedMotionOn, unmount } from "./a11y/dom";
import { auditNode, lines } from "./a11y/axe";
import { NotOwner } from "./pages/SignIn";
import { DB_DOWN } from "./lib/ownernotes";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

/** What a person reads, heading and paragraph as separate lines (textContent runs them together). */
const text = () => [...document.querySelectorAll("h1, p")].map((e) => e.textContent).join(" ").replace(/\s+/g, " ").trim();
const buttons = () => [...document.querySelectorAll("button")].map((b) => b.textContent);
const online = (on: boolean) => Object.defineProperty(window.navigator, "onLine", { value: on, configurable: true });

beforeEach(() => { reducedMotionOn(); online(true); });
afterEach(async () => { await unmount(); online(true); });

describe("the ownership check without a connection", () => {
  it("device offline: 'You seem to be offline', Try again only, and it tries again when the connection is back", async () => {
    online(false);
    const retry = vi.fn();
    await mount(<NotOwner failed error={new TypeError("Failed to fetch")} retry={retry} />);
    expect(text()).toContain("You seem to be offline. Nothing in the engine changed.");
    expect(text()).not.toContain("who owns");
    expect(buttons()).toEqual(["Try again"]);
    expect(document.querySelector("[data-state=offline]")).not.toBeNull();
    online(true);
    await doing(() => { window.dispatchEvent(new Event("online")); });
    expect(retry).toHaveBeenCalled();
    expect(lines(await auditNode(document.body))).toEqual([]);
  });

  it("a failed fetch while the device still says online (a dead spot) is offline too", async () => {
    await mount(<NotOwner failed error={{ message: "TypeError: Load failed" }} retry={() => {}} />);
    expect(text()).toContain("You seem to be offline.");
    expect(buttons()).toEqual(["Try again"]);
  });

  it("the query waiting for a connection (paused at a cold start) is offline, not a skeleton", async () => {
    await mount(<NotOwner failed paused retry={() => {}} />);
    expect(text()).toContain("You seem to be offline.");
    expect(buttons()).toEqual(["Try again"]);
  });

  it("the database out of reach (a 503 / PGRST002) says so, with Try again only", async () => {
    await mount(<NotOwner failed error={{ code: "PGRST002", message: "Could not query the database for the schema cache." }} retry={() => {}} />);
    expect(text()).toContain(`${DB_DOWN}.`);
    expect(text()).toContain("Nothing in the engine changed.");
    expect(buttons()).toEqual(["Try again"]);
  });

  it("any other failure keeps the old words, with Sign out; not the owner keeps Sign out only", async () => {
    await mount(<NotOwner failed error={{ code: "42501", message: "permission denied" }} retry={() => {}} />);
    expect(text()).toContain("Couldn't check who owns this dashboard");
    expect(buttons()).toEqual(["Try again", "Sign out"]);
    await unmount();
    await mount(<NotOwner failed={false} retry={() => {}} />);
    expect(text()).toContain("Not your dashboard");
    expect(buttons()).toEqual(["Sign out"]);
  });
});
