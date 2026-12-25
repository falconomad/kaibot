// The app sends exactly what the web sends: the same kb_* function, the same arguments, the same key for a second try, as
// the signed-in owner; and no screen has a way of its own to the database, the broker or anywhere else.
import { readFileSync, readdirSync, statSync } from "fs";
import { join, relative } from "path";
import { makeApi } from "../../../web/src/lib/apiCore";
import { intentKeys } from "../../../web/src/lib/intentkey";
import { ANSWER_MS, NO_ANSWER } from "@kaibot/shared/writes";
import { sessionOf, token } from "../testkit/client";

const mockKey = "sb_publishable_test";
jest.mock("../env", () => ({ SUPABASE_URL: "https://abc.example.test", SUPABASE_KEY: "sb_publishable_test", WEB_URL: "", configured: () => true }));
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { api } = require("../webapi") as typeof import("../webapi");
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { getClient } = require("../supabase") as typeof import("../supabase");

type Sent = { url: string; body: unknown; auth: string | null; key: string | null; method?: string };
const sent: Sent[] = [];
beforeEach(() => {
  sent.length = 0;
  jest.spyOn(getClient()!.auth, "getSession").mockResolvedValue({ data: { session: sessionOf() }, error: null } as never);
  global.fetch = jest.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const h = new Headers(init?.headers);
    sent.push({ url: String(url), body: JSON.parse(String(init?.body ?? "null")), auth: h.get("authorization"), key: h.get("apikey"), method: init?.method });
    return new Response(JSON.stringify({ queued: true, ok: true }), { status: 200, headers: { "content-type": "application/json" } });
  }) as never;
});
afterEach(() => { jest.restoreAllMocks(); });

const K = "11111111-1111-4111-8111-111111111111";
type Api = ReturnType<typeof makeApi>;
/** Everything that changes something: what is called, and what the database must get. */
const CHANGES: [string, (a: Api) => Promise<unknown>, string, Record<string, unknown>][] = [
  ["Pause buying", (a) => a.command("pause", {}, K), "kb_command", { p_kind: "pause", p_idem: K, p_payload: {} }],
  ["Resume buying", (a) => a.command("resume", { expected_run: 7 }, K), "kb_command", { p_kind: "resume", p_idem: K, p_payload: { expected_run: 7 } }],
  ["Sell everything of run 7", (a) => a.command("flatten_and_stop", { expected_run: 7 }, K), "kb_command", { p_kind: "flatten_and_stop", p_idem: K, p_payload: { expected_run: 7 } }],
  ["Change the level", (a) => a.command("set_level", { level: "balanced", expected_run: 7 }, K), "kb_command", { p_kind: "set_level", p_idem: K, p_payload: { level: "balanced", expected_run: 7 } }],
  ["Sell everything", (a) => a.command("flatten_and_stop", {}, K), "kb_command", { p_kind: "flatten_and_stop", p_idem: K, p_payload: {} }],
  ["Start a paper run", (a) => a.newRun(5000, "balanced", K, 7), "kb_new_run", { p_amount: 5000, p_level: "balanced", p_idem: K, p_profile: null, p_replaces: 7 }],
  ["Save the settings", (a) => a.saveConfig(7, { x: 1 } as never), "kb_save_config", { p_run: 7, p_body: { x: 1 } }],
  ["Apply the settings", (a) => a.applyConfig(7, K), "kb_apply_config", { p_run: 7, p_idem: K }],
  ["Undo the draft", (a) => a.resetConfig(7), "kb_reset_config", { p_run: 7 }],
  ["Save a list", (a) => a.saveTickerList("Chips", ["NVDA"]), "kb_save_ticker_list", { p_name: "Chips", p_symbols: ["NVDA"] }],
  ["Delete a list", (a) => a.deleteTickerList("Chips"), "kb_delete_ticker_list", { p_name: "Chips" }],
  ["Invite", (a) => a.inviteCreate("a@example.com"), "kb_invite_create", { p_email: "a@example.com" }],
  ["Take an invite back", (a) => a.inviteRevoke(3), "kb_invite_revoke", { p_id: 3 }],
];
test.each(CHANGES)("%s: the same function and arguments as the web's, as the signed-in owner", async (_n, run, fn, args) => {
  const web: { fn: string; args?: Record<string, unknown> }[] = [];
  await run(makeApi(async (f, a) => { web.push({ fn: f, args: a }); return { data: { queued: true, ok: true }, error: null }; }));
  expect(web).toEqual([{ fn, args }]);
  await run(api as unknown as Api);
  expect(sent).toEqual([{ url: `https://abc.example.test/rest/v1/rpc/${fn}`, body: args, auth: `Bearer ${token()}`, key: mockKey, method: "POST" }]);
});
test("a second try of one command carries the first one's key; the next command gets its own", async () => {
  const keys = intentKeys();
  await api.command("flatten_and_stop", {}, keys.key("flatten_and_stop"));
  await api.command("flatten_and_stop", {}, keys.key("flatten_and_stop"));
  keys.done("flatten_and_stop");
  await api.command("flatten_and_stop", {}, keys.key("flatten_and_stop"));
  const k = sent.map((s) => (s.body as { p_idem: string }).p_idem);
  expect(k[1]).toBe(k[0]);
  expect(k[2]).not.toBe(k[0]);
});

describe("the sign-in is renewed first, inside the same 20 s", () => {
  beforeEach(() => { jest.useFakeTimers(); });
  afterEach(() => { jest.useRealTimers(); });
  const answer = { data: { session: sessionOf() }, error: null };
  const start = (renewed: Promise<unknown>) => { jest.spyOn(getClient()!.auth, "getSession").mockReturnValue(renewed as never); return api.command("flatten_and_stop", {}, K).then(() => "sent", (e: Error) => e.message); };
  test("never renewed: given up after 20 s, nothing sent", async () => {
    const got = start(new Promise(() => {}));
    await jest.advanceTimersByTimeAsync(ANSWER_MS);
    expect(await got).toBe(NO_ANSWER);
    expect(sent).toEqual([]);
  });
  test("renewed after 25 s: nothing goes out then", async () => {
    const got = start(new Promise((r) => { setTimeout(() => r(answer), 25_000); }));
    await jest.advanceTimersByTimeAsync(60_000);
    expect(await got).toBe(NO_ANSWER);
    expect(sent).toEqual([]);
  });
  test("renewed after 5 s: sent once", async () => {
    const got = start(new Promise((r) => { setTimeout(() => r(answer), 5_000); }));
    await jest.advanceTimersByTimeAsync(5_000);
    jest.useRealTimers();
    expect(await got).toBe("sent");
    expect(sent).toHaveLength(1);
  });
});

const root = join(__dirname, "../.."), web = join(root, "../web/src");
const walk = (d: string): string[] => readdirSync(d).flatMap((n) => { const p = join(d, n); return statSync(p).isDirectory() ? (n === "__tests__" || n === "testkit" ? [] : walk(p)) : /\.tsx?$/.test(n) && !/\.test\./.test(n) ? [p] : []; });
const code = (p: string) => readFileSync(p, "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
const files = [...walk(join(root, "app")), ...walk(join(root, "src"))].map((p) => ({ name: relative(root, p), text: code(p) }));
const named = (t: string) => t.match(/\bkb_[a-z_]+\b/g) ?? [];

test("the app names no function of the database that the web does not call", () => {
  const known = new Set([...walk(web), join(root, "../../packages/shared/src/kbapi.ts")].flatMap((p) => named(code(p))));
  expect(known.has("kb_command")).toBe(true);
  expect(files.flatMap((f) => named(f.text).filter((n) => !known.has(n)).map((n) => `${f.name}: ${n}`))).toEqual([]);
});
test("one door to the database and one to the web's own server; no broker, no web view, nothing else", () => {
  const only: [RegExp, string[]][] = [
    [/\.rpc\(/, ["src/supabase.ts", "src/webapi.ts"]],
    [/\bfetch\(/, ["src/supabase.ts", "src/webapi.ts", "src/ui/CompanyTile.tsx"]],
    [/createNativeClient\(|new (PostgrestClient|AuthClient)\(/, ["src/supabase.ts"]],
    [/\.from\(["'`]/, []],
    [/alpaca\.markets|APCA-|service_role|sb_secret_|XMLHttpRequest|react-native-webview|\beval\(/i, []],
    // a page that failed to draw says so in the phone's log, as on the web: the error, never an answer or a typed word
    [/console\.(log|info|debug|warn|error)\(/, ["src/ui/ErrorBoundary.tsx"]],
  ];
  const extra = only.flatMap(([re, ok]) => files.filter((f) => re.test(f.text) && !ok.includes(f.name.replace(/\\/g, "/"))).map((f) => `${f.name}: ${re.source.slice(0, 40)}`));
  expect(extra).toEqual([]);
});
