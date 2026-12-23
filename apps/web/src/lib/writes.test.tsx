// @vitest-environment jsdom
// No command is ever sent later by itself: refused at once offline, given up without an answer, and never repeated.
import { onlineManager, useMutation, useQuery, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
const rpc = vi.hoisted(() => vi.fn());
vi.mock("./supa", async (o) => ({ ...(await o<typeof import("./supa")>()), createClient: () => ({ auth: {}, rpc, functions: {} }) }));
import { api, optionalRpc } from "./api";
import { makeQueryClient } from "./queryclient";
import { ANSWER_MS, NOT_SENT, NO_ANSWER, WRITES, again, givenUp, said, sendNow } from "./writes";
import { keptSession } from "./keptsession";
import { queueErrorText } from "./reconcile";
import { rpcErrorText } from "./tickers";
import { inviteErrorText } from "./invites";
import { refusal } from "../profiles/custom/model";

const sources = import.meta.glob("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
/** Answers without changing anything of the owner's. The two that may write do so for the account itself at sign-in
 *  (claim the dashboard, make a missing profile), are asked by the page and not by the owner, and are asked again safely. */
const READS = new Set(["kb_claim_owner", "kb_profile_repair", ...`agreement_for_invite attribution book book_closed chapters check_ticker command_result deadman deadman_state equity_series evidence gate_report get_config headlines health
  history_status invite_check invite_list legal llm_budget market_notices me multiday_plan my_agreement notify_status overview price_history profile_capabilities profile_events profile_get profile_list profile_trials report
  results_orders room room_ab rule_card rule_preview rule_result rules run_profile runs side_run_list side_run_results statement stock_summary summary_facts summary_reserve summary_settle summary_spend tape
  ticker_check_answer ticker_lists tracking trade trades upcoming_earnings`.split(/\s+/).map((x) => `kb_${x}`)]);

const net = (on: boolean) => { Object.defineProperty(navigator, "onLine", { configurable: true, get: () => on }); act(() => { onlineManager.setOnline(on); window.dispatchEvent(new Event(on ? "online" : "offline")); }); };
beforeEach(() => { (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true; rpc.mockReset(); rpc.mockImplementation(async () => ({ data: { queued: true, ok: true }, error: null })); });
afterEach(() => { net(true); vi.useRealTimers(); });

describe("which calls change something", () => {
  it("every kb_ function the app names is a write or a read, never unsorted", () => {
    const named = new Set(Object.entries(sources).filter(([p]) => !/\.test\.|testkit|fixtures|a11y\//.test(p)).flatMap(([, s]) => [...s.matchAll(/["'`](kb_[a-z_]+)["'`]/g)].map((m) => m[1])));
    expect(named.size).toBeGreaterThan(60);
    expect([...named].filter((n) => WRITES.test(n) === READS.has(n))).toEqual([]);
  });
});

const EVERY: [string, () => Promise<unknown>][] = [
  ["Pause buying", () => api.command("pause")], ["Sell everything", () => api.command("flatten_and_stop")], ["a new run", () => api.newRun(5000, "balanced", "key-of-this-start", "none")],
  ["save settings", () => api.saveConfig(1, {} as never)], ["apply settings", () => api.applyConfig(1)], ["undo settings", () => api.resetConfig(1)],
  ["save a list", () => api.saveTickerList("a", ["NVDA"])], ["delete a list", () => api.deleteTickerList("a")], ["ask for history", () => api.requestHistory(["NVDA"])],
  ["invite", () => api.inviteCreate("a@b.co")], ["revoke", () => api.inviteRevoke(1)], ["stop notifications", () => api.notifyUnsubscribe("e")],
  ...["kb_profile_save", "kb_profile_delete", "kb_profile_test_now", "kb_rule_save", "kb_rule_freeze", "kb_rule_retire", "kb_rule_start_experiment", "kb_rule_cancel_experiment", "kb_side_run_start", "kb_side_run_stop",
    "kb_side_run_promote"].map((f): [string, () => Promise<unknown>] => [f, () => optionalRpc(f)]),
];
describe("offline", () => {
  it.each(EVERY)("%s: refused at once, nothing sent, and nothing sent when the connection is back", async (_n, go) => {
    net(false);
    await expect(go()).rejects.toThrow(NOT_SENT);
    net(true);
    await new Promise((r) => setTimeout(r, 0));
    expect(rpc).not.toHaveBeenCalled();
  });
  it("a read is still asked: only it knows what the device can reach", async () => {
    net(false);
    await api.gate(1);
    expect(rpc).toHaveBeenCalledTimes(1);
  });
  it("every page says the same one sentence", () => {
    const e = new Error(NOT_SENT);
    expect([said(e, "other"), queueErrorText(e), rpcErrorText(e), inviteErrorText(e), refusal(e, null).text]).toEqual(Array(5).fill(NOT_SENT));
    const n = new Error(NO_ANSWER);
    expect([said(n, "other"), queueErrorText(n), rpcErrorText(n), inviteErrorText(n), refusal(n, null).text]).toEqual(Array(5).fill(NO_ANSWER));
    expect(NO_ANSWER).not.toMatch(/not sent/i);
    expect(said(new Error("boom"), "other")).toBe("other");
  });
});

it("a write without an answer is given up after 20 s, and does not say that nothing happened", async () => {
  vi.useFakeTimers();
  rpc.mockImplementation(() => { let stop!: () => void; const p = new Promise((r) => { stop = () => r({ data: null, error: { message: "AbortError" } }); });
    return Object.assign(p, { abortSignal: (s: AbortSignal) => { s.addEventListener("abort", stop); return p; } }); });
  const got = api.command("flatten_and_stop").catch((e: Error) => e.message);
  await vi.advanceTimersByTimeAsync(ANSWER_MS - 1);
  expect(rpc).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(await got).toBe(NO_ANSWER);
  expect(rpc).toHaveBeenCalledTimes(1);
});

describe("the sign-in is renewed first, inside the same 20 s", () => {
  const start = async (renewed: Promise<unknown>) => {
    const { createClient } = await vi.importActual<typeof import("./supa")>("./supa");
    const c = createClient("https://abc.example.test", "key"), net = vi.fn(async (..._a: unknown[]) => new Response(JSON.stringify({ queued: true }), { status: 200, headers: { "content-type": "application/json" } }));
    vi.spyOn(c.auth, "getSession").mockReturnValue(renewed as never);
    vi.stubGlobal("fetch", net);
    const got = sendNow(() => c.rpc("kb_command", { p_kind: "flatten_and_stop" })).then((a) => a.data, (e: Error) => e.message);
    return { net, got };
  };
  beforeEach(() => { vi.useFakeTimers(); }); // before the renewals below start their clocks
  afterEach(() => { vi.unstubAllGlobals(); });
  const answer = { data: { session: { access_token: "t" } }, error: null };
  it("never renewed: given up after 20 s, nothing sent", async () => {
    const { net, got } = await start(new Promise(() => {}));
    await vi.advanceTimersByTimeAsync(ANSWER_MS);
    expect(await got).toBe(NO_ANSWER);
    expect(net).not.toHaveBeenCalled();
  });
  it("renewed after 25 s: nothing goes out then", async () => {
    const { net, got } = await start(new Promise((r) => { setTimeout(() => r(answer), 25_000); }));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(await got).toBe(NO_ANSWER);
    expect(net).not.toHaveBeenCalled();
  });
  it("renewed after 5 s: sent once", async () => {
    const { net, got } = await start(new Promise((r) => { setTimeout(() => r(answer), 5_000); }));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(await got).toEqual({ queued: true });
    expect(net).toHaveBeenCalledTimes(1);
  });
});

describe("the app's query client", () => {
  async function page(ui: () => React.ReactNode, qc = makeQueryClient()) {
    const Page = ui, el = document.createElement("div"), root = createRoot(el);
    await act(async () => { root.render(<QueryClientProvider client={qc}><Page /></QueryClientProvider>); });
    return { el, qc, press: () => act(async () => { el.querySelector("button")!.click(); await new Promise((r) => setTimeout(r, 5)); }), end: () => act(async () => root.unmount()) };
  }
  it("a mutation offline fails before anything runs, says so, and is not sent when the connection is back", async () => {
    const send = vi.fn(async () => 1);
    const p = await page(() => { const m = useMutation({ mutationFn: send }); return <button onClick={() => m.mutate()}>{m.isPending ? "Sending…" : m.error?.message ?? "go"}</button>; });
    net(false);
    await p.press();
    expect(p.el.textContent).toBe(NOT_SENT);
    net(true);
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(send).not.toHaveBeenCalled();
    await p.press();
    expect(send).toHaveBeenCalledTimes(1);
    await p.end();
  });
  it("started without a connection it waits, so the last visit's figures stay instead of an error", async () => {
    net(false);
    act(() => { onlineManager.setOnline(true); }); // the library's own guess at a start
    const ask = vi.fn(async () => true);
    const p = await page(() => { const q = useQuery({ queryKey: ["owner"], queryFn: ask, placeholderData: true }); return <p>{`${q.status} ${q.fetchStatus} ${String(q.data)}`}</p>; });
    expect(p.el.textContent).toBe("success paused true");
    expect(ask).not.toHaveBeenCalled();
    net(true);
    await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
    expect(ask).toHaveBeenCalledTimes(1);
    await p.end();
  });
});
describe("online by the browser, offline by the query library: it missed the event (the page started without a connection)", () => {
  it.each(["pause", "flatten_and_stop"] as const)("%s is sent at once", async (kind) => {
    net(false);
    const qc = makeQueryClient(); // the library now says offline ...
    Object.defineProperty(navigator, "onLine", { configurable: true, get: () => true }); // ... and hears nothing of the return
    expect(onlineManager.isOnline()).toBe(false);
    const m = qc.getMutationCache().build(qc, { mutationFn: () => api.command(kind) });
    await expect(m.execute(undefined)).resolves.toEqual({ queued: true, ok: true });
    expect(rpc).toHaveBeenCalledTimes(1);
    expect(rpc.mock.calls[0]).toEqual(["kb_command", expect.objectContaining({ p_kind: kind })]);
  });
  it("where nothing like navigator.onLine exists (the phones) the library's word counts", async () => {
    Object.defineProperty(navigator, "onLine", { configurable: true, get: () => undefined });
    onlineManager.setOnline(false);
    await expect(api.command("pause")).rejects.toThrow(NOT_SENT);
    expect(rpc).not.toHaveBeenCalled();
    onlineManager.setOnline(true);
    await expect(api.command("pause")).resolves.toEqual({ queued: true, ok: true });
  });
});
it("a look-up inside a write fails without a connection: held back, the write behind it would go out later", () => {
  const held = Object.entries(sources).filter(([p]) => !/\.test\.|testkit/.test(p)).flatMap(([p, s]) => [...s.matchAll(/\.fetchQuery\(\{[^}]*\}/g)].filter((m) => !m[0].includes('networkMode: "always"')).map((m) => `${p}: ${m[0].slice(0, 60)}`));
  expect(held).toEqual([]);
});

it("the session this device keeps: whose it is, or nothing when it is damaged", () => {
  localStorage.clear();
  expect(keptSession()).toBeNull();
  localStorage.setItem("sb-abc-auth-token", "{");
  expect(keptSession()).toBeNull();
  localStorage.setItem("sb-abc-auth-token", JSON.stringify({ access_token: "a", user: { id: "u1" } }));
  expect(keptSession()?.user.id).toBe("u1");
  localStorage.clear();
});

describe("W8-6: a read ends", () => {
  it("one that is never answered is given up after 15 s, reads as a lost connection, and is not waited for twice", async () => {
    vi.useFakeTimers();
    rpc.mockImplementation(() => new Promise(() => {}) as never);
    const got = api.runs().then(() => null, (e: Error) => e);
    await vi.advanceTimersByTimeAsync(15_000);
    const e = await got;
    expect(e?.message).toBe("Network request failed: no answer within 15 seconds");
    const { dbUnreachable } = await import("./ownernotes");
    expect(dbUnreachable(e)).toBe(true);
    expect(again(0, e)).toBe(false);
    expect(again(0, new Error("boom"))).toBe(true);
    expect(again(1, new Error("boom"))).toBe(false);
    vi.useRealTimers();
  });
});

it("a device that stopped its timers never sends a command it was given long ago: the clock counts too (round 9)", async () => {
  vi.useFakeTimers();
  let signal: AbortSignal | undefined;
  const q = Object.assign(new Promise<never>(() => {}), { abortSignal: (s: AbortSignal) => { signal = s; return new Promise<never>(() => {}); } });
  void sendNow(() => q).catch(() => {});
  expect(givenUp(signal)).toBe(false);
  vi.setSystemTime(Date.now() + ANSWER_MS - 1);
  expect(givenUp(signal)).toBe(false);
  vi.setSystemTime(Date.now() + 2); // three hours in a pocket: no timer ran
  expect(signal!.aborted).toBe(false); expect(givenUp(signal)).toBe(true);
  expect(givenUp(undefined)).toBe(false); expect(givenUp(new AbortController().signal)).toBe(false);
});
