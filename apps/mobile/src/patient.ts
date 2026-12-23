// Neither phone ends a request that is never answered: in a dead spot that still looks like a connection a page would wait
// for ever, and the polls behind it too. Everything that is only read, and the renewal of the sign-in, gets this limit, for
// the answer's head and its body. A command brings its own limit and words (the web's lib/writes.ts) and is left alone.
export const READ_MS = 15_000;
const tired = (ms: number) => new Error(`Network request failed: no answer within ${ms / 1000} seconds`);
export const noReply = (e: unknown) => /no answer within \d+ seconds/.test(String((e as { message?: unknown } | null)?.message ?? ""));

export function patient(send: typeof fetch, ms = READ_MS): typeof fetch {
  return async (input, init) => {
    if (init?.signal) return send(input, init);
    const stop = new AbortController();
    let t: ReturnType<typeof setTimeout> | undefined;
    // raced, not only aborted: the page goes on even where the phone's own request does not listen
    const late = new Promise<never>((_ok, no) => { t = setTimeout(() => { no(tired(ms)); stop.abort(); }, ms); });
    late.catch(() => {});
    const end = () => clearTimeout(t);
    try {
      const r = await Promise.race([send(input, { ...init, signal: stop.signal }), late]);
      const timed = <F extends () => Promise<unknown>>(read: F) => (() => Promise.race([read.call(r), late]).finally(end)) as F;
      return Object.assign(r, { text: timed(r.text), json: timed(r.json) });
    } catch (e) { end(); throw e; }
  };
}
/** A failed read is tried once more, but not one that was waited for in full: the page says so after 15 seconds, not 30. */
export const again = (failures: number, e: unknown) => failures < 1 && !noReply(e);
