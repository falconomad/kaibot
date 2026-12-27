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

it("R28-APP-2: an app removed since is passed over; the others are still tried", async () => {
  const gone = Object.assign(new Error("Factor not found"), { code: "mfa_factor_not_found" });
  const answers: Record<string, Error | null> = { gone, right: null, wrong };
  const challengeAndVerify = vi.fn(async (o: { factorId: string; code: string }) => ({ error: answers[o.factorId] as never }));
  const tried = async (...ids: string[]) => (await tryCode({ challengeAndVerify }, ids, "123456")).error;
  expect(await tried("gone", "right")).toBeNull();
  expect(await tried("gone", "wrong")).toBe(wrong);
  expect(await tried("wrong", "gone")).toBe(wrong); // what is wrong is the code of the app that is left
  expect(await tried("gone", "gone")).toBe(gone);
  expect(await tried()).toBeNull();
});
