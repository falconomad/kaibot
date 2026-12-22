// The app's tokens are the web's: the committed file is what the generator makes from the web's CSS today.
import { readFileSync } from "fs";
import { join } from "path";
import { buildTokens } from "@kaibot/shared/tokensgen";
import { dark, light, radius, space, type } from "@kaibot/shared/tokens";

const root = join(__dirname, "../../../..");
const css = (f: string) => readFileSync(join(root, "apps/web/src", f), "utf8");

test("packages/shared/src/tokens.ts matches apps/web's token CSS (run `npm run tokens` after a CSS change)", () => {
  expect(readFileSync(join(root, "packages/shared/src/tokens.ts"), "utf8")).toBe(buildTokens(css("tokens.css"), css("v4tokens.css"),
    css("components/hues.css"), css("components/tones.css"), css("components/potring.css")));
});

test("dark and light carry the same colour names, and the role names resolve", () => {
  expect(Object.keys(light).sort()).toEqual(Object.keys(dark).sort());
  for (const k of ["bg", "text", "text2", "text3", "accent", "up", "down", "amber", "surface", "sPot", "sSpy"] as const) {
    expect(dark[k]).toMatch(/^#|^rgba/);
    expect(light[k]).toMatch(/^#|^rgba/);
  }
  expect(dark.bg).toBe(dark.paper);
  expect(light.bg).not.toBe(dark.bg);
});

test("the scale is the web's: type 44 / 28 / 20 / 17 / 15 / 13 on phones, spacing in 4s, corners", () => {
  expect(type).toMatchObject({ hero: 44, heroWide: 60, xl: 28, lg: 20, md: 17, sm: 15, cap: 13 });
  expect(space[4]).toBe(16);
  expect(radius.card).toBe(24);
});
