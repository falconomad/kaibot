// Every address of the web app exists in the phone app (page map v6), and nothing here can reach a live broker.
import { existsSync, readFileSync } from "fs";
import { join } from "path";
import { TAB_PAGES } from "@kaibot/shared/navmap";

const app = join(__dirname, "../../app");
const has = (f: string) => existsSync(join(app, `${f}.tsx`)) || existsSync(join(app, `${f}/index.tsx`));
test("the pages a tab or a segment opens are in the tabs, under the web's own addresses", () => {
  for (const p of TAB_PAGES) expect([p, has(`(tabs)${p === "/" ? "/index" : p}`)]).toEqual([p, true]);
});
test("every tab page is declared in its layout, or it would be blank", () => {
  const src = readFileSync(join(app, "(tabs)/_layout.tsx"), "utf8"), names = [...src.slice(src.indexOf("const PAGES")).split("\n")[0].matchAll(/"([^"]+)"/g)].map((m) => `/${m[1].replace(/\/?index$/, "")}`);
  expect(names.sort()).toEqual([...TAB_PAGES].sort());
});
test("the pages that open over them, and the ones before there is a run or a session", () => {
  for (const p of ["positions/[id]", "rule/rules/new", "rule/rules/[id]", "rule/rules/[id]/experiment", "profiles/custom", "profiles/custom/[id]", "profiles/custom/[id]/edit", "side/[id]", "start", "sign-in", "register", "open"]) expect([p, has(p)]).toEqual([p, true]);
});
test("no live broker URL, no secret key anywhere in the app", () => {
  const files = ["src/env.ts", "src/supabase.ts", "src/webapi.ts", ".env.example", "app.json"].map((f) => readFileSync(join(__dirname, "../..", f), "utf8")).join("\n");
  expect(files).not.toMatch(/api\.alpaca\.markets|service_role|sb_secret_/);
});
