import { expect, it, vi } from "vitest";
import { tryCode } from "./mfa";

const wrong = Object.assign(new Error("Invalid TOTP code entered"), { code: "mfa_verification_failed" });
const busy = Object.assign(new Error("Request rate limit reached"), { code: "over_request_rate_limit" });

it("R27-APP-1: the code of any confirmed app gets in", async () => {
  const challengeAndVerify = vi.fn(async (o: { factorId: string; code: string }) => ({ error: o.factorId === "new" ? null : wrong }));
  expect(await tryCode({ challengeAndVerify }, ["old", "new", "third"], "123 456")).toEqual({ error: null });
  expect(challengeAndVerify.mock.calls.map(([o]) => o)).toEqual([{ factorId: "old", code: "123456" }, { factorId: "new", code: "123456" }]);
  expect((await tryCode({ challengeAndVerify }, ["old"], "123456")).error).toBe(wrong);
});

it("anything but a wrong code stops at once and is said as it is", async () => {
  const challengeAndVerify = vi.fn(async () => ({ error: busy }));
  expect((await tryCode({ challengeAndVerify }, ["old", "new"], "123456")).error).toBe(busy);
  expect(challengeAndVerify).toHaveBeenCalledTimes(1);
});
