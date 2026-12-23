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

/** What is sent when an e-mail's button brings the app back: the link itself. */
const LINK_REQUEST = /\/token\?(?:.*&)?grant_type=pkce(?:&|$)|\/verify(?:\?|$)/;
const LINK_WAITS = [300, 1_000, 2_500];
/** The app was asleep behind the browser, and the iPhone closed its connection to the server. The first request after that is
 *  written into the dead connection and fails at once; the iPhone repeats a read by itself, never a POST (23 Dec 2026: the
 *  link's request never reached the server). The library throws a link's secret away after one failure, so the request is
 *  sent again here, before the library hears of it. Only without any answer: one that did arrive makes the second "used". */
export function steady(send: typeof fetch, waits = LINK_WAITS): typeof fetch {
  return async (input, init) => {
    const link = LINK_REQUEST.test(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
    for (let i = 0; ; i++) {
      try { return await send(input, init); } catch (e) {
        if (!link || i >= waits.length || init?.signal?.aborted) throw e;
        await new Promise((ok) => setTimeout(ok, waits[i]));
        if (init?.signal?.aborted) throw e;
      }
    }
  };
}
