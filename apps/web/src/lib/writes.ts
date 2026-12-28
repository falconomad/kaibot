// Nothing that changes something is ever sent later by itself. A command pressed without a connection was held by the
// query library and sent when the connection came back, perhaps hours later: Pause buying and Sell everything among them.
// Now every such call is refused at once while the device is offline (lib/api.ts rpc, and every mutation: queryclient.ts),
// and one that gets no answer within 20 s is given up, so it cannot go out after a long dead spot either.

import { offlineNow } from "./keptsession";
import { noConnection } from "./ownernotes";

/** The functions that change something for the owner. Every `kb_*` the app names is sorted by writes.test.ts: a new one
 *  fails it until it is here or listed there as a read. */
export const WRITES = /^kb_(command|new_run|(save|apply|reset)_config|(save|delete)_ticker_list|request_history|invite_(create|revoke)|notify_(subscribe|unsubscribe|test)|profile_(save|delete|test_now)|agreement_(accept|decline)|account_delete|rule_(save|freeze|retire|start_experiment|cancel_experiment|draft_link)|side_run_(start|stop|promote))$/;

export const NOT_SENT = "Not sent: you are offline. Nothing was changed.";
/** What stands over the two controls while the device is offline: nothing is sent from here then. */
export const OFFLINE = { title: "This device is offline.", text: "Pause buying and Sell everything can't be sent until the connection is back." } as const;
export const NO_ANSWER = "No answer came within 20 seconds. The command may still have arrived: look at Safety before you try again.";
export const ANSWER_MS = 20_000;

export function refuseOffline(): void {
  if (offlineNow()) throw new Error(NOT_SENT);
}
/** What a page says about a failed write: `NOT_SENT` or `NO_ANSWER` alone (a page's "it was not sent" would be wrong about
 *  the second), or the page's own sentence. */
export function said<T>(e: unknown, other: T): T | string {
  const m = (e as { message?: unknown } | null)?.message;
  return m === NOT_SENT || m === NO_ANSWER ? m : other;
}

/** The server itself said no: it has a code. Without one (a lost connection, a gateway), or when the database lost its own
 *  connection on the way (08…, 57P…, PGRST00…), the write may have arrived. */
export const refusedBy = (e: unknown): boolean => { const c = (e as { code?: unknown } | null)?.code; return typeof c === "string" && /^(?!08|57P|PGRST00)./.test(c); };

/** A read ends too, as on the phones: without an end a page would wait for ever and its polling would stop behind it (audit 8, W8-6). */
const READ_MS = 15_000;
const NO_REPLY = "Network request failed: no answer within 15 seconds";
/** True while the last visit's figures stand in for the live ones (the shell says so). In a dead spot the device says it is connected and
 *  nothing gets through: every read is then asked again and again, instead of an error that takes the figures and the page away
 *  (R45-PHONE-2). More than one failure of a read they stand in for therefore means a dead spot. */
let standing = false;
export const figuresStand = (on: boolean) => { standing = on; };
/** The same for the question whose dashboard this is: only for a device that has figures of its owner. */
export const holding = { retry: (failures: number, e: unknown) => noConnection(e) || again(failures, e) };
/** A failed read is tried once more, but not one that was waited for in full. */
export const again = (failures: number, e: unknown): boolean => (standing && noConnection(e)) || (failures < 1 && (e as { message?: unknown } | null)?.message !== NO_REPLY);
/** 1, 2, 4, 8 s, then every 10 s: a connection that is back is soon noticed. */
export const retryDelay = (failures: number) => Math.min(1_000 * 2 ** failures, 10_000);

/** Whether a request given a limit by `within` may still go out. The device can stop every timer (a phone in the pocket, a tab
 *  asleep), so the clock is asked as well: a command pressed long ago is never sent when the app wakes up. */
const until = new WeakMap<AbortSignal, number>();
export const givenUp = (s: AbortSignal | null | undefined): boolean => !!s && (s.aborted || Date.now() > (until.get(s) ?? Infinity));

type Answer = { data: unknown; error: { message: string; code?: string; hint?: string | null } | null };
/** Send a write now or not at all. `call`: the request, which a postgrest builder lets us give up on. The 20 s are for all
 *  of it: a sign-in that has to be renewed first may never answer, and one that answers late must not send the write then
 *  (the clients look at the signal again before they send: lib/supa.ts, apps/mobile/src/supabase.ts). */
export async function sendNow(call: () => PromiseLike<Answer>): Promise<Answer> {
  refuseOffline();
  return within(call, ANSWER_MS, NO_ANSWER);
}
export const readInTime = (call: () => PromiseLike<Answer>) => within(call, READ_MS, NO_REPLY);
async function within(call: () => PromiseLike<Answer>, ms: number, words: string): Promise<Answer> {
  const stop = new AbortController();
  until.set(stop.signal, Date.now() + ms);
  let t: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_ok, no) => { t = setTimeout(() => { no(new Error(words)); stop.abort(); }, ms); });
  try {
    const q = call() as PromiseLike<Answer> & { abortSignal?: (s: AbortSignal) => PromiseLike<Answer> };
    return await Promise.race([q.abortSignal ? q.abortSignal(stop.signal) : q, late]);
  } finally { clearTimeout(t); }
}
