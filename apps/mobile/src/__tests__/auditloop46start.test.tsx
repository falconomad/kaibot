// R46-PHONE: back from the start page, More opens More.
import { at, go, open, tab } from "../testkit/realapp";
import { router } from "expo-router";

test("back from the start page: More opens More", async () => {
  await open(); await go(() => router.push("/start")); expect(at()).toBe("/start");
  await go(() => router.back()); expect(at()).toBe("/");
  expect(await tab(/^More/)).toBe("/more");
}, 20_000);
