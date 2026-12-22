// Nothing that changes something is ever sent later by itself. A command pressed without a connection was held by the
// query library and sent when the connection came back, perhaps hours later: Pause buying and Sell everything among them.
// Now every such call is refused at once while the device is offline (lib/api.ts rpc, and every mutation: queryclient.ts),
// and one that gets no answer within 20 s is given up, so it cannot go out after a long dead spot either.

import { offlineNow } from "./keptsession";

/** The functions that change something for the owner. Every `kb_*` the app names is sorted by writes.test.ts: a new one
 *  fails it until it is here or listed there as a read. */
export const WRITES = /^kb_(command|new_run|(save|apply|reset)_config|(save|delete)_ticker_list|request_history|invite_(create|revoke)|notify_(subscribe|unsubscribe|test)|profile_(save|delete|test_now)|rule_(save|freeze|retire|start_experiment|cancel_experiment|draft_link)|side_run_(start|stop|promote))$/;

export const NOT_SENT = "Not sent: you are offline. Nothing was changed.";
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

type Answer = { data: unknown; error: { message: string; code?: string; hint?: string | null } | null };
/** Send a write now or not at all. `call`: the request, which a postgrest builder lets us give up on. */
export async function sendNow(call: () => PromiseLike<Answer>): Promise<Answer> {
  refuseOffline();
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), ANSWER_MS);
  try {
    const q = call() as PromiseLike<Answer> & { abortSignal?: (s: AbortSignal) => PromiseLike<Answer> };
    const a = await (q.abortSignal ? q.abortSignal(stop.signal) : q);
    if (a.error && stop.signal.aborted) throw new Error(NO_ANSWER);
    return a;
  } finally { clearTimeout(t); }
}
