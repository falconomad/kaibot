// The seven destinations of page map v5 exist as routes, and the phone tabs are Home · Positions · Activity · Safety · More.
import { existsSync, readFileSync } from "fs";
import { join } from "path";

const app = join(__dirname, "../../app");
test("seven destinations and Help", () => {
  for (const f of ["(tabs)/index", "(tabs)/positions", "(tabs)/activity", "(tabs)/safety", "results", "rule", "settings", "help", "sign-in"])
    expect(existsSync(join(app, `${f}.tsx`))).toBe(true);
});
test("the tabs, in order", () => {
  const src = readFileSync(join(app, "(tabs)/_layout.tsx"), "utf8");
  const names = [...src.matchAll(/Tabs\.Screen name="([^"]+)"/g)].map((m) => m[1]);
  expect(names).toEqual(["index", "positions", "activity", "safety", "more"]);
});
test("no live broker URL, no secret key anywhere in the app", () => {
  const files = ["src/env.ts", "src/supabase.ts", ".env.example", "app.json"].map((f) => readFileSync(join(__dirname, "../..", f), "utf8")).join("\n");
  expect(files).not.toMatch(/api\.alpaca\.markets|service_role|sb_secret_/);
});
