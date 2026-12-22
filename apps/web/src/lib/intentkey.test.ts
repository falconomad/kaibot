// One key per intent, kept until the intent is answered; a start's key outlives its page, for half an hour.
import { describe, expect, it } from "vitest";
import { intentKeys, lastingKeys } from "./intentkey";

describe("intentKeys", () => {
  it("the same intent keeps its key until it is answered; another payload has its own", () => {
    let n = 0; const k = intentKeys(() => `k${++n}`);
    expect([k.key("pause"), k.key("pause"), k.key("new_run", { amount: 1 }), k.key("new_run", { amount: 2 })]).toEqual(["k1", "k1", "k2", "k3"]);
    k.done("pause");
    expect(k.key("pause")).toBe("k4");
  });
  it("a key that is kept for a time is made anew after it", () => {
    let n = 0, now = 0; const k = intentKeys(() => `k${++n}`, 1000, () => now);
    expect(k.key("new_run")).toBe("k1");
    now = 1000; expect(k.key("new_run")).toBe("k1");
    now = 1001; expect(k.key("new_run")).toBe("k2");
  });
  it("a start's keys belong to no page: asked again elsewhere, the same start has the same key", () => {
    expect(lastingKeys.key("side_start", { amount: 1 })).toBe(lastingKeys.key("side_start", { amount: 1 }));
  });
});
