// R46-PHONE: just signed in, More opens More (the bar had kept the sign-in page as the last one under More).
import { at, go, open, signIn, tab } from "../testkit/realapp";

test("signed in just now: More opens More", async () => {
  await open(false); expect(at()).toBe("/sign-in");
  await go(signIn); await go(() => {}); expect(at()).toBe("/");
  expect(await tab(/^More/)).toBe("/more");
}, 20_000);
