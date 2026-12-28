// R46-PHONE: a new rule left by the Home tab: Rules opens that rule again, with its draft and its step.
import { at, go, open, tab } from "../testkit/realapp";
import { router } from "expo-router";

test("a new rule left by Home: Rules opens that rule again", async () => {
  await open(); await go(() => router.push("/profiles/custom?d=mine&s=size" as never));
  expect(await tab(/^Home/)).toBe("/"); expect(at()).toBe("/");
  expect(await tab(/^Rules/)).toContain("d=mine");
}, 20_000);
