// @vitest-environment jsdom
// Audit 8, round 10: presses without a connection are no attempts; five of them locked an invited person out for 15 minutes.
import { afterEach, expect, it } from "vitest";
import { ATTEMPT_LIMIT, takeAttempt } from "./attempts";

const net = (on: boolean) => { Object.defineProperty(navigator, "onLine", { configurable: true, get: () => on }); };
afterEach(() => { net(true); localStorage.clear(); });

it("only a press that can send something counts", () => {
  net(false);
  for (let i = 0; i < 10; i++) expect(takeAttempt()).toEqual({ ok: true });
  net(true);
  for (let i = 0; i < ATTEMPT_LIMIT; i++) expect(takeAttempt()).toEqual({ ok: true });
  expect(takeAttempt().ok).toBe(false);
  net(false);
  expect(takeAttempt().ok).toBe(false);
});
