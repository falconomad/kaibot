// Audit loop, round 48 (test taken over from its review): after a side run opened over a tab, "More" shows its own page again.
import { at, go, groups, mockMade, open, tab } from "../testkit/realapp";
import { router } from "expo-router";
void mockMade;
test("More after a side run is Settings or More, not the side run", async () => {
  await open(); await tab(/^More/); await go(() => router.navigate("/settings" as never)); await tab(/^Home/);
  await go(() => router.push("/side/2" as never)); expect(at()).toMatch(/^\/side\/2/);
  await tab(/^Home/); await tab(/^More/); expect(at()).not.toMatch(/^\/side/); expect(at()).toMatch(/^\/(settings|more)/);
  expect(groups()).toBe(1);
}, 60_000);
