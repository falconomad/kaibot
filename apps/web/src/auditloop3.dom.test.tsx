// @vitest-environment jsdom
// Audit loop, round 3 (the phones': apps/mobile/src/__tests__/auditloop3.test.tsx).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { InstallApp } from "./components/InstallApp";
import { vsSameText } from "./lib/marks";
import { comparison } from "./lib/results";
import { NotOwner } from "./pages/SignIn";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

it("R3-APP-9: Settings says what is shown without a connection", async () => {
  await mount(<InstallApp />, {});
  expect(page()).toContain("Opened without a connection, it shows the last visit's figures with their time, if they are less than a day old, and says that it is offline.");
  expect(page()).not.toMatch(/never shows old|live data only/);
});

it.each([[0], [0.4], [-0.99], [1], [-1], [25]])("R3-APP-4: Home and Results call the same gap level (%s)", (d) => {
  const level = /^Level with the same amount in SPY/;
  expect(level.test(vsSameText(d, "none"))).toBe(level.test(comparison(d, 0)!));
  if (level.test(comparison(d, 0)!)) expect([vsSameText(d, "none"), vsSameText(d, "close"), vsSameText(d, "none", false)]).toEqual(["Level with the same amount in SPY", "Level with the same amount in SPY at last close", "Level with the same amount in SPY"]);
});

it("R3-APP-5: the server is back while the device counts as online: asked again by itself, and only while the check failed", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const retry = vi.fn();
  await mount(<NotOwner failed error={new TypeError("Failed to fetch")} retry={() => retry()} />);
  expect(page()).toContain("This screen tries again when the connection is back.");
  vi.advanceTimersByTime(15_000); expect(retry).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(30_000); expect(retry).toHaveBeenCalledTimes(3);
  await unmount(); vi.advanceTimersByTime(60_000); expect(retry).toHaveBeenCalledTimes(3);
  await mount(<NotOwner failed={false} retry={() => retry()} />);
  vi.advanceTimersByTime(60_000); expect(retry).toHaveBeenCalledTimes(3);
});
