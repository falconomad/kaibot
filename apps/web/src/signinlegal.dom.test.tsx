// @vitest-environment jsdom
// The sign-in page when the file of its two legal links can't be loaded (offline, a dropped request): the form stays.
import { afterEach, expect, it, vi } from "vitest";
import { mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { SignIn } from "./pages/SignIn";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
const asked = vi.hoisted(() => ({ times: 0 }));
vi.mock("./components/LegalLinks", () => { asked.times++; throw new Error("Failed to fetch dynamically imported module"); });
afterEach(async () => { await unmount(); });

it("keeps the sign-in form without them", async () => {
  reducedMotionOn();
  await mount(<ErrorBoundary name="App"><SignIn /></ErrorBoundary>);
  await vi.waitFor(async () => { await settle(); expect(asked.times).toBeGreaterThan(0); });
  await settle(); await settle();
  expect(q("#email")).toBeTruthy();
  expect(document.body.textContent).not.toContain("couldn't load");
});
