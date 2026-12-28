// R46-PHONE: Home from a page over the tabs goes back to the tab group there is, and puts no second one on top.
import { go, groups, open, tab } from "../testkit/realapp";
import { router } from "expo-router";

test("Home from a page over the tabs: one tab group", async () => {
  await open(); await go(() => router.push("/side/2" as never));
  expect(await tab(/^Home/)).toBe("/");
  expect(groups()).toBe(1);
}, 20_000);
