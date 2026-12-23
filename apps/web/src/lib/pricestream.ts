// The relay's streamed prices: one private Realtime channel for the whole app, joined on the first ask and left 2 s after
// the last. `realtime` makes the client: the web's lib/api.ts and the phone app's src/webapi.ts each bring their own.
import type { RealtimeChannel, RealtimeClient } from "@supabase/realtime-js";
import { STREAM_EVENT, STREAM_TOPIC, type Stream, parseStream } from "./stream";

export function makePrices(realtime: () => Promise<RealtimeClient>) {
  /** The one shared subscription behind api.prices. */
  const PRICES_LEAVE_MS = 2_000;
  const priceStream: {
    listeners: Set<(s: Stream) => void>; rt: RealtimeClient | null; ch: RealtimeChannel | null; joining: boolean;
    leaveTimer: ReturnType<typeof setTimeout> | null;
    /** `joined`: the channel was subscribed once; `down`: it was, and is lost now. */
    joined: boolean; down: boolean; downs: Set<(down: boolean) => void>;
  } = { listeners: new Set(), rt: null, ch: null, joining: false, leaveTimer: null, joined: false, down: false, downs: new Set() };

  function setDown(down: boolean): void {
    const p = priceStream;
    if (p.down === down) return;
    p.down = down;
    for (const f of [...p.downs]) f(down);
  }

  function leavePrices(): void {
    const p = priceStream;
    if (p.leaveTimer) { clearTimeout(p.leaveTimer); p.leaveTimer = null; }
    if (p.ch) { const ch = p.ch; p.ch = null; void p.rt?.removeChannel(ch); }
    p.joined = false;
    setDown(false);
  }

  /** Sign-out or another account (lib/session.ts): the price channel and every other realtime channel are left, and the
   *  listeners of the account before are dropped, so nothing it subscribed to reaches the next one. */
  function stopRealtime(): void {
    const p = priceStream;
    leavePrices();
    p.listeners.clear();
    p.downs.clear();
    void p.rt?.removeAllChannels().catch(() => []);
  }

  async function joinPrices(): Promise<void> {
    const p = priceStream;
    p.joining = true;
    let rt: RealtimeClient;
    try {
      // The realtime code is not in the first load (lib/supa.ts): it is fetched here, the first time a page asks for
      // streamed prices. If that fails the page stays on the 10 s poll, and the next page that asks tries again.
      rt = p.rt = await realtime();
      await rt.setAuth().catch(() => {});  // the signed-in session's token, so the owner policy can see who asks
      // A channel of this topic still leaving (an earlier leave) would be handed back by rt.channel and never join again.
      const old = rt.getChannels().find((c) => c.topic === `realtime:${STREAM_TOPIC}`);
      if (old) await rt.removeChannel(old).catch(() => "error");
    } catch {
      return;
    } finally {
      p.joining = false;
    }
    if (!p.listeners.size || p.ch) return;
    const ch = rt.channel(STREAM_TOPIC, { config: { private: true } });
    p.ch = ch
      .on("broadcast", { event: STREAM_EVENT }, (m: { payload?: unknown }) => {
        const s = parseStream(m.payload);
        if (s) for (const f of [...p.listeners]) f(s);
      })
      .subscribe((status, err) => {
        if (p.ch !== ch) return;
        // refused by the owner policy: there is no stream here at all, which is not a stream that dropped
        if (status === "CHANNEL_ERROR" && /unauthori[sz]ed|denied|policy/i.test(String(err?.message ?? ""))) return leavePrices();
        if (status === "SUBSCRIBED") { p.joined = true; setDown(false); }
        else if (p.joined) setDown(true);  // CHANNEL_ERROR, TIMED_OUT or CLOSED after a join; supabase-js joins again
      });
  }
  const prices = (on: (s: Stream) => void, onDown?: (down: boolean) => void): (() => void) => {
    const p = priceStream;
    p.listeners.add(on);
    if (onDown) { p.downs.add(onDown); onDown(p.down); }
    if (p.leaveTimer) { clearTimeout(p.leaveTimer); p.leaveTimer = null; }
    if (!p.ch && !p.joining) void joinPrices();
    let done = false;
    return () => {
      if (done) return;
      done = true;
      p.listeners.delete(on);
      if (onDown) p.downs.delete(onDown);
      if (!p.listeners.size && !p.leaveTimer) p.leaveTimer = setTimeout(leavePrices, PRICES_LEAVE_MS);
    };
  };
  return { prices, stopRealtime };
}
