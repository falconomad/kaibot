// The check of T8-6 (scripts/server_check.mjs) passes on the code as it is and fails on each way a route broke or could.
import { spawnSync } from "node:child_process";
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, expect, it } from "vitest";

const WEB = process.cwd(), FUNCS = join(WEB, "../../supabase/functions");
let dir;
beforeAll(() => { dir = mkdtempSync(join(tmpdir(), "kb-sc-")); for (const d of ["api", "src/lib", "src/data", "src/brand"]) cpSync(join(WEB, d), join(dir, "web", d), { recursive: true }); cpSync(FUNCS, join(dir, "functions"), { recursive: true }); });
afterAll(() => rmSync(dir, { recursive: true, force: true }));
const run = () => { const r = spawnSync(process.execPath, [join(WEB, "scripts/server_check.mjs"), "--web", join(dir, "web"), "--functions", join(dir, "functions")], { encoding: "utf8", env: { PATH: process.env.PATH } }); return { code: r.status, out: r.stdout + r.stderr }; };
const broken = (file, from, to) => {
  const p = join(dir, file), was = readFileSync(p, "utf8");
  expect(was, file).toContain(from);
  writeFileSync(p, was.replace(from, to));
  try { return run(); } finally { writeFileSync(p, was); }
};

it("passes on the code as it is", () => { const r = run(); expect(r.out).toContain("checks passed"); expect(r.code).toBe(0); }, 60_000);
it.each([
  ["22 Dec: an import without .js", "web/api/logo.ts", '"./_png.js"', '"./_png"', "api/logo.ts does not load in Node"],
  ["a module that reads import.meta.env at load", "web/src/lib/logotile.ts", "export ", "export const MODE = import.meta.env.MODE;\nexport ", "api/logo.ts does not load in Node"],
  ["a handler that throws", "web/api/marks.ts", "return handle(request, process.env);", "return handle(request, undefined as never);", "FAIL  api/marks GET as the owner"],
  ["a method no longer exported", "web/api/summary.ts", "export async function GET", "async function GET", "no GET exported"],
  ["a type error in the alarm sender", "functions/notify-send/index.ts", "const EXPO = ", "const COUNT: number = 'x';\nconst EXPO = ", "FAIL  functions/notify-send: types"],
  ["an alarm sender that does not load", "functions/notify-send/index.ts", '"./webpush.ts"', '"./webpushes.ts"', "functions/notify-send does not load"],
])("fails on %s", (_, file, from, to, says) => { const r = broken(file, from, to); expect(r.out).toContain(says); expect(r.code).toBe(1); }, 60_000);
