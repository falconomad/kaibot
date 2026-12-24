// packages/shared/src/tokens.ts (the phone app's colours) is generated from this app's token CSS. A colour changed here
// without regenerating it turned main's ci red (22 Dec 2026), because only the shared package's own check saw it.
import { describe, expect, it } from "vitest";
import tokens from "./tokens.css?raw";
import v4 from "./v4tokens.css?raw";
import hues from "./components/hues.css?raw";
import tones from "./components/tiles.css?raw";
import potbar from "./components/potring.css?raw";

// read through globs: the web build type-checks this file, and must not need a folder outside apps/web
const gen = import.meta.glob<{ buildTokens: (...css: string[]) => string }>("../../../packages/shared/src/tokensgen.ts", { eager: true });
const out = import.meta.glob<string>("../../../packages/shared/src/tokens.ts", { query: "?raw", import: "default", eager: true });

describe("the phone app's copy of the tokens", () => {
  it("is up to date (if not: npm run tokens in apps/mobile, and commit packages/shared/src/tokens.ts)", () => {
    expect(Object.values(out)[0] === Object.values(gen)[0].buildTokens(tokens, v4, hues, tones, potbar)).toBe(true);
  });
});
