/* eslint-disable import/export -- the types come from the web's file; the names below stand in for its functions */
// The web's `lib/api` inside this app: the same functions, made by the same code (apps/web/src/lib/apiCore.ts) on this
// app's signed-in client. Modules shared with the web import it without knowing (webResolver.js), so a command is sent
// with the same name, arguments and key on both. The answers of the web's own server (/api/...) are asked for at
// EXPO_PUBLIC_WEB_URL with the session's token; without that address they are "not available here" (null), as on a
// preview of the web app.
import { FunctionsClient } from "@supabase/functions-js";
import { makeApi, optional, rpcOn, type RpcCall } from "../../web/src/lib/apiCore";
import { type ExtAnswer, parseExtended } from "../../web/src/lib/extended";
import { type Marks, parseMarks } from "../../web/src/lib/marks";
import { noteServerTime } from "../../web/src/lib/serverclock";
import { makePrices } from "../../web/src/lib/pricestream";
import { parseSummary } from "../../web/src/lib/summary";
import { checkerAnswer, type TickerCheck } from "../../web/src/lib/tickers";
import { SUPABASE_KEY, SUPABASE_URL, WEB_URL } from "./env";
import { patient } from "./patient";
import { getClient } from "./supabase";

export type * from "../../web/src/lib/api";

const client = () => { const c = getClient(); if (!c) throw new Error("no client"); return c; };
const call: RpcCall = (fn, args) => client().rpc(fn, args);
const rpc = rpcOn(call);
/** One RPC that may not be in the database yet (null until it is). */
export const optionalRpc = (fn: string, args?: Record<string, unknown>) => optional(() => rpc<unknown>(fn, args));

/** What the web's own modules ask its client for: the RPCs behind the notices, the earnings and the engine's headlines, and
 *  the Edge Functions (the rule drafter), asked with the session's token as the web's client does. */
export const supa = { rpc: call, functions: { invoke: async (fn: string, opts: { body: Record<string, unknown> }) => {
  const token = (await client().auth.getSession()).data.session?.access_token ?? SUPABASE_KEY;
  return new FunctionsClient(`${SUPABASE_URL.replace(/\/+$/, "")}/functions/v1`, { headers: { apikey: SUPABASE_KEY, Authorization: `Bearer ${token}` }, customFetch: patient((i, o) => fetch(i, o), 60_000) }).invoke(fn, opts);
} } };

/** One of the web's own functions, or null where it cannot be asked (no address set, signed out). */
async function web(path: string, ms: number, init: RequestInit = {}): Promise<{ r: Response; json: unknown; at: number; sent: number } | null> {
  const token = WEB_URL ? (await client().auth.getSession()).data.session?.access_token : null;
  if (!token) return null;
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), ms), sent = Date.now();
  try {
    const r = await fetch(`${WEB_URL}${path}`, { ...init, signal: stop.signal, headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${token}` } });
    const at = Date.now();
    return { r, at, sent, json: (r.headers.get("content-type") ?? "").includes("application/json") ? await r.json().catch(() => null) : null };
  } finally { clearTimeout(t); }
}

/** The relay's streamed prices, and leaving them at sign-out (auth.tsx). */
export const { prices, stopRealtime } = makePrices(() => client().realtime());

export const api = {
  ...makeApi(call),
  prices,
  marks: async (): Promise<Marks | null> => {
    const a = await web("/api/marks", 8000);
    if (!a) return null;
    noteServerTime(a.r.headers.get("date"), a.sent, a.at);
    return a.r.ok && a.json ? parseMarks(a.json, a.at, a.r.headers.get("date")) : null;
  },
  extended: async (): Promise<ExtAnswer | null> => { const a = await web("/api/extended", 8000); return a?.r.ok && a.json ? parseExtended(a.json) : null; },
  /** The main stock news (the web's api/news.ts), unread: lib/headlines.ts parses it. */
  marketNews: async (): Promise<unknown> => { const a = await web("/api/news", 8000); return a?.r.ok ? a.json : null; },
  runTickerCheck: async (symbol: string): Promise<TickerCheck | null> => {
    const a = await web("/api/check-ticker", 25_000, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ symbol }) });
    return a ? checkerAnswer(a.r.status, a.r.headers.get("content-type"), a.json) : null;
  },
  stockSummary: async (symbol: string) => {
    const a = await web(`/api/summary?symbol=${encodeURIComponent(symbol)}`, 25_000);
    if (a?.r.ok && a.json) return parseSummary((a.json as { summary?: unknown }).summary ?? null);
    if (a && (a.r.status === 401 || a.r.status === 403)) throw Object.assign(new Error("not authorised"), { code: "42501" });
    if (a?.json && a.r.status !== 404 && a.r.status !== 405) throw new Error(`The summary could not be loaded (HTTP ${a.r.status}).`);
    return parseSummary(await optionalRpc("kb_stock_summary", { p_symbol: symbol }));
  },
};
