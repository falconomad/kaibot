// Audit 8, T8-6: runs the server code the way it runs for real, against a made-up upstream; no network, no key.
//   node scripts/server_check.mjs            (the `web` job of CI)
// 1. api/*.ts: Vercel runs each route as plain ES modules, not bundled. So every file is compiled alone, each route is
//    imported by Node, and its exported GET / POST is called: without a session or input (its own 4xx), and as the
//    owner with every upstream answering (200). Vitest cannot see a route that does not load: on 22 Dec 2026 two
//    routes were down in production with every test green.
// 2. supabase/functions/*/index.ts: type-checked (Deno's part is the few calls declared in DENO), then loaded with a
//    stand-in Deno and called: notify-send delivers one real encrypted push, rule-draft makes one draft.
// Not covered: Deno itself, and what only the deployed site shows (scripts/check_deployed_routes.py asks that).
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync, copyFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { deflateSync } from "node:zlib";
import ts from "typescript";

const here = dirname(fileURLToPath(import.meta.url));
const arg = (name, def) => { const i = process.argv.indexOf(name); return i > 0 ? resolve(process.argv[i + 1]) : def; };
const WEB = arg("--web", resolve(here, "..")), FUNCS = arg("--functions", resolve(here, "../../../supabase/functions"));
const bad = [], good = [];
const check = (ok, what) => (ok ? good : bad).push(what);

// ---------------------------------------------------------------- compile, one file at a time, nothing bundled
const out = mkdtempSync(join(tmpdir(), "kb-server-"));
writeFileSync(join(out, "package.json"), '{"type":"module"}');
function compile(from, to, ext = ".js") {
  for (const e of readdirSync(from, { withFileTypes: true })) {
    const a = join(from, e.name), b = join(to, e.name);
    if (e.isDirectory()) { compile(a, b, ext); continue; }
    if (/\.json$/.test(e.name)) { mkdirSync(to, { recursive: true }); copyFileSync(a, b); continue; }
    if (!/\.ts$/.test(e.name) || /(\.test|\.d)\.ts$/.test(e.name)) continue;
    const r = ts.transpileModule(readFileSync(a, "utf8"), { fileName: a, reportDiagnostics: true,
      compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, rewriteRelativeImportExtensions: true } });
    for (const d of r.diagnostics ?? []) check(false, `${a}: ${ts.flattenDiagnosticMessageText(d.messageText, " ")}`);
    mkdirSync(to, { recursive: true });
    writeFileSync(b.replace(/\.ts$/, ext), r.outputText);
  }
}

// ---------------------------------------------------------------- the made-up upstream
const crc = (buf) => { let c = ~0; for (const x of buf) { c ^= x; for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1)); } return ~c >>> 0; };
function png(side) {
  const chunk = (type, data) => { const t = Buffer.concat([Buffer.from(type), data]), n = Buffer.alloc(4), c = Buffer.alloc(4); n.writeUInt32BE(data.length); c.writeUInt32BE(crc(t)); return Buffer.concat([n, t, c]); };
  const head = Buffer.alloc(13); head.writeUInt32BE(side, 0); head.writeUInt32BE(side, 4); head.set([8, 6, 0, 0, 0], 8);
  const row = Buffer.concat([Buffer.from([0]), Buffer.from(Array.from({ length: side }, (_, x) => [200, x % 256, 40, 255]).flat())]);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", head), chunk("IDAT", deflateSync(Buffer.concat(Array(side).fill(row)))), chunk("IEND", Buffer.alloc(0))]);
}
const now = new Date().toISOString(), before = new Date(Date.now() - 864e5).toISOString();
const bar = (t) => ({ t, o: 1, h: 1, l: 1, c: 101, v: 1e6 }), snap = { latestTrade: { t: now, p: 101, c: ["@"], x: "V" }, minuteBar: bar(now), dailyBar: bar(now), prevDailyBar: bar(before) };
const RPC = { kb_runs: [{ id: 1, kind: "paper", status: "running" }], kb_book: { positions: [{ symbol: "AAPL", qty: 2 }] }, kb_me: { owner: true, is_owner: true, role: "owner" },
  kb_check_ticker: { symbol: "AAPL", status: "pending" }, kb_ticker_check_answer: { ok: true, check: { symbol: "AAPL", status: "accepted" } },
  kb_stock_summary: { today: false }, kb_summary_facts: { profile: { name: "Apple", industry: "Technology" }, news: [] }, kb_summary_reserve: { ok: true, call_id: 1 }, kb_summary_settle: null,
  kb_rule_draft_menu: { menu: { signals: [] }, lists: [] }, kb_rule_draft_reserve: { draft_id: 1, menu: { signals: [] }, lists: [] }, kb_rule_draft_settle: { draft: { name: "x" }, logged_id: 1 },
  kb_notify_sender_key: null, kb_notify_report: 1 };
let asked = [], queue = [];
const answer = (body) => new Response(body === null ? null : JSON.stringify(body), { status: body === null ? 204 : 200, headers: { "content-type": "application/json" } });
globalThis.fetch = async (input, init = {}) => {
  const url = new URL(typeof input === "string" ? input : input.url ?? input), fn = /\/rpc\/(\w+)$/.exec(url.pathname)?.[1];
  asked.push({ url: url.href, fn, init });
  if (fn === "kb_notify_claim") return answer(queue.splice(0));
  if (fn) { if (!(fn in RPC)) throw new Error(`the check has no answer for ${fn}: add one to RPC`); return answer(RPC[fn]); }
  if (url.pathname === "/v2/stocks/snapshots") return answer({ AAPL: snap, SPY: snap });
  if (url.pathname.startsWith("/v2/assets/")) return answer({ symbol: "AAPL", class: "us_equity", exchange: "NASDAQ", status: "active", tradable: true, name: "Apple" });
  if (url.pathname.endsWith("/bars")) return answer({ bars: Array.from({ length: 90 }, (_, i) => bar(new Date(Date.now() - (i + 2) * 864e5).toISOString())).reverse() });
  if (url.host === "api.anthropic.com") return answer({ content: [{ type: "tool_use", name: "rule_draft", input: { draft: { name: "x" }, missing: null } }], usage: { input_tokens: 10, output_tokens: 10 } });
  if (url.pathname.startsWith("/api/logo-search")) return answer({ results: [{ symbol: "AAPL", exchange: "NASDAQ", website: "https://www.apple.com" }] });
  if (/tickerlogos|financialmodelingprep|static\d\.finnhub/.test(url.host)) return new Response(png(128), { headers: { "content-type": "image/png" } });
  if (url.host.endsWith("push.apple.com")) return new Response(null, { status: 201 });
  if (url.host === "kaibo-intel.vercel.app") return new Response("<html><head></head></html>", { headers: { "content-type": "text/html" } });
  return answer({});
};
const quiet = { error: console.error, warn: console.warn };
async function call(f, request) {
  asked = []; console.error = console.warn = () => {};
  try { return await f(request); } catch (e) { return { status: `threw ${e?.name}: ${e?.message}` }; } finally { Object.assign(console, quiet); }
}

// ---------------------------------------------------------------- 1. the Vercel routes
const ENV = { SUPABASE_URL: "https://db.example", SUPABASE_PUBLISHABLE_KEY: "sb_publishable_check", ALPACA_DATA_KEY: "check", ALPACA_DATA_SECRET: "check", ANTHROPIC_API_KEY: "check", FINNHUB_API_KEY: "check" };
const base = "https://site.example/api/", owner = { authorization: "Bearer check.check.check" };
const post = (body, headers = {}) => ({ method: "POST", headers: { "content-type": "application/json", ...headers }, body: JSON.stringify(body) });
/** Per route: [method, address, init, status] of the bare call and of the calls with everything there. */
export const ROUTES = {
  "check-ticker": [["POST", "", post({}), 401], ["POST", "", post({ symbol: "AAPL" }, owner), 200]],
  "csp-report": [["GET", "", {}, 405], ["POST", "", post({ "csp-report": { "effective-directive": "img-src", "blocked-uri": "https://x.example/a" } }), 204]],
  extended: [["GET", "", {}, 401], ["GET", "", { headers: owner }, 200]],
  intel: [["GET", "", {}, 200]],
  "logo-domain": [["GET", "", {}, 400], ["GET", "?symbol=AAPL", {}, 200]],
  logo: [["GET", "", {}, 400], ["GET", "?t=apple.com", {}, 200], ["GET", "?t=apple.com&tile=1", {}, 200]],
  marks: [["GET", "", {}, 401], ["GET", "", { headers: owner }, 200]],
  news: [["GET", "", {}, 401], ["GET", "", { headers: owner }, 200]],
  summary: [["GET", "?symbol=AAPL", {}, 401], ["GET", "?symbol=AAPL", { headers: owner }, 200]],
};
async function routes() {
  compile(join(WEB, "api"), join(out, "api"));
  compile(join(WEB, "src"), join(out, "src"));
  const files = readdirSync(join(WEB, "api")).filter((f) => /^[^_.][^.]*\.ts$/.test(f)).map((f) => f.slice(0, -3));
  Object.assign(process.env, ENV);
  for (const name of files) {
    if (!ROUTES[name]) { check(false, `api/${name}.ts: no calls for it here: add them to ROUTES`); continue; }
    let mod;
    try { mod = await import(pathToFileURL(join(out, "api", `${name}.js`)).href); } catch (e) { check(false, `api/${name}.ts does not load in Node: ${e.message.replaceAll(out, "").split("\n")[0]}`); continue; }
    for (const [method, query, init, want] of ROUTES[name]) {
      const r = typeof mod[method] === "function" ? await call(mod[method], new Request(`${base}${name}${query}`, init)) : { status: `no ${method} exported` };
      const called = want === 200 ? asked.length > 0 : asked.length === 0;
      check(r.status === want && called, `api/${name} ${method}${query && ` ${query}`}${init.headers?.authorization ? " as the owner" : ""}: ${r.status}, wanted ${want}${called ? "" : `; ${asked.length} upstream calls`}`);
    }
  }
}

// ---------------------------------------------------------------- 2. the edge functions
const DENO = "declare const Deno: { env: { get(name: string): string | undefined }; serve(handler: (req: Request) => Response | Promise<Response>): unknown };\n";
function types(dirs) {
  const decl = join(out, "deno.d.ts");
  writeFileSync(decl, DENO);
  for (const d of dirs) {
    const p = ts.createProgram([decl, join(FUNCS, d, "index.ts")], { noEmit: true, strict: true, skipLibCheck: true, allowImportingTsExtensions: true, types: [],
      target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler, lib: ["lib.es2022.d.ts", "lib.dom.d.ts", "lib.dom.iterable.d.ts"] });
    const found = ts.getPreEmitDiagnostics(p);
    check(!found.length, `functions/${d}: types${found.length ? `: ${found.slice(0, 3).map((x) => `${x.file?.fileName.split("/").pop()}:${x.file ? x.file.getLineAndCharacterOfPosition(x.start).line + 1 : ""} ${ts.flattenDiagnosticMessageText(x.messageText, " ")}`).join("; ")}` : ""}`);
  }
}
const b64u = (b) => Buffer.from(b).toString("base64url");
async function functions() {
  const dirs = readdirSync(FUNCS).filter((d) => existsSync(join(FUNCS, d, "index.ts")));
  types(dirs);
  compile(FUNCS, join(out, "functions"));
  const env = { SUPABASE_URL: "https://db.example", SUPABASE_SERVICE_ROLE_KEY: "check", SUPABASE_ANON_KEY: "check", ANTHROPIC_API_KEY: "check", NOTIFY_SEND_SECRET: "check-secret" };
  let handler = null;
  globalThis.Deno = { env: { get: (k) => env[k] }, serve: (h) => { handler = h; } };
  const load = async (d) => {
    handler = null;
    try { await import(pathToFileURL(join(out, "functions", d, "index.js")).href); } catch (e) { check(false, `functions/${d} does not load: ${e.message.replaceAll(out, "").split("\n")[0]}`); return null; }
    check(!!handler, `functions/${d}: loads and serves`);
    return handler;
  };
  const CALLS = {
    "notify-send": async () => {
      const push = await import(pathToFileURL(join(out, "functions/notify-send/webpush.js")).href), v = await push.generateVapidKeys();
      Object.assign(env, { VAPID_PUBLIC_KEY: v.publicKey, VAPID_PRIVATE_KEY: v.privateJwk });
      const h = await load("notify-send");
      if (!h) return;
      const url = "https://db.example/functions/v1/notify-send";
      check((await call(h, new Request(url, post({})))).status === 401, "notify-send without its secret: 401");
      const phone = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
      queue = [{ id: 7, channel: "webpush", endpoint: "https://web.push.apple.com/check", p256dh: b64u(await crypto.subtle.exportKey("raw", phone.publicKey)), auth: b64u(crypto.getRandomValues(new Uint8Array(16))),
        title: "t", body: "b", url: "/", tag: null, category: "halt", ttl: 60, urgency: "high" }];
      const r = await call(h, new Request(url, post({}, { "x-kaibot-notify-secret": "check-secret" }))), told = r.status === 200 ? await r.json() : {};
      check(told.sent === 1 && told.failed === 0 && asked.some((a) => a.url === "https://web.push.apple.com/check"), `notify-send delivers one push: ${r.status} ${JSON.stringify(told)}`);
    },
    "rule-draft": async () => {
      const h = await load("rule-draft"), url = "https://db.example/functions/v1/rule-draft";
      if (!h) return;
      check((await call(h, new Request(url, { method: "OPTIONS" }))).status === 204, "rule-draft OPTIONS: 204");
      check((await call(h, new Request(url, post({ text: "x" })))).status === 401, "rule-draft without a session: 401");
      const r = await call(h, new Request(url, post({ text: "strong stocks" }, owner))), told = r.status === 200 ? await r.json() : {};
      check(told.logged_id === 1 && told.draft?.name === "x", `rule-draft makes one draft: ${r.status}`);
    },
  };
  for (const d of dirs) if (CALLS[d]) await CALLS[d](); else check(false, `functions/${d}: no calls for it here: add them to CALLS`);
}

try { await routes(); await functions(); } finally { rmSync(out, { recursive: true, force: true }); }
for (const g of good) console.log(`ok    ${g}`);
for (const b of bad) console.log(`FAIL  ${b}`);
console.log(bad.length ? `${bad.length} failed` : `server code: ${good.length} checks passed`);
process.exit(bad.length ? 1 : 0);
