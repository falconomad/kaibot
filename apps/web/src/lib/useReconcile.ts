// Accepting a difference between the books and the broker (M9 1.14, #439; #529): what is sent, when it may be sent and
// what the sheet says about it. No DOM: the web's ReconcileAccept and the phone app's run this one hook.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { api } from "./api";
import { mayHaveArrived } from "./errorwords";
import { timeBoth } from "./fmt";
import { intentKeys } from "./intentkey";
import { REASON_MIN, type ReconState, type UnbookedAction, acceptable, diffView, oneStock, queueErrorText, refusedText, shownOf, unbookedOf, unreadBroker } from "./reconcile";

export function useReconcile(state: ReconState, engineLive: boolean, waiting: boolean) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [choice, setChoice] = useState<Record<string, UnbookedAction>>({});
  // The tick is for the numbers that were on the screen when it was set: when the engine's next check shows other
  // numbers, the tick is gone and the owner compares again before anything can be sent.
  const numbers = JSON.stringify(shownOf(state, choice));
  const [tickedFor, setTickedFor] = useState<string | null>(null);
  const checked = tickedFor === numbers;
  const refusedAtSend = useRef<string | null>(null);
  // W6-2 (#1576): one idempotency key per intent (the same reason and rows), kept until the server answers: a retry
  // after a lost answer is queued once
  const keys = useRef(intentKeys()).current;
  const cmd = useMutation({
    mutationFn: (payload: { reason: string; shown: unknown }) => {
      refusedAtSend.current = state.refused?.ts ?? null;
      return api.command("accept_reconcile", payload, keys.key("accept_reconcile", { payload, after: refusedAtSend.current })); // the engine's no since is an answer: the next press is a new one
    },
    onSuccess: (_r, payload) => { keys.clear(); setTickedFor(null); void qc.invalidateQueries({ queryKey: ["health"] }); },
    onError: (e) => { if (mayHaveArrived(e)) void qc.invalidateQueries({ queryKey: ["health"] }); }, // it may be waiting already: show what is true now
  });
  const over = state.ok && cmd.isSuccess;
  useEffect(() => { if (state.ok) keys.clear(); }, [state.ok]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (over) cmd.reset(); }, [over]); // eslint-disable-line react-hooks/exhaustive-deps -- the books agree again: the same difference later is a new one
  const can = acceptable(state);
  const unbooked = unbookedOf(state);
  const views = state.diffs.map(diffView);
  const some = views.some((v) => !v.canAccept) && views.some((v) => v.canAccept);
  // The engine answered this send with a refusal (a newer one than was on the screen when it was sent): the sheet
  // stops saying "Sent", says why, and the owner can look again and accept the new numbers.
  const answered = cmd.isSuccess && !waiting && !!state.refused && state.refused.ts !== refusedAtSend.current;
  const sent = waiting || (cmd.isSuccess && !answered && JSON.stringify(cmd.variables.shown) === numbers);
  const ready = can && engineLive && checked && reason.trim().length >= REASON_MIN && !cmd.isPending && !sent;
  const book = unbooked.length > 0;
  return { reason, setReason, choice, setChoice, checked, tick: (on: boolean) => setTickedFor(on ? numbers : null), can, unbooked, views, sent, ready, busy: cmd.isPending,
    send: () => { if (ready) cmd.mutate({ reason: reason.trim(), shown: shownOf(state, choice) }); },
    refused: state.refused && !sent ? refusedText(state.refused.why) : null, error: cmd.isError ? queueErrorText(cmd.error) : null,
    /** the sheet's first sentence, in bold, and what follows it */ stopped: state.close ? RECON_WORDS.close : unreadBroker(state) ? RECON_WORDS.unread : oneStock(state) ? RECON_WORDS.oneStock : RECON_WORDS.stopped,
    seen: `${state.ts ? `As the engine saw it at ${timeBoth(state.ts)}. ` : ""}${state.close || unreadBroker(state) || state.diffs.some((d) => d.kind === "split_not_applied_at_venue" || (d.kind === "unbooked" && d.aged)) ? "" : "A late booking often clears a difference by itself within the hour."}`.trim(),
    more: state.more > 0 ? `And ${state.more} more that don't fit here, so the list can't be accepted from this page. It can be accepted on the computer that runs the engine (see docs/ops/ledger.md).` : null,
    head: book ? `Decide on the fill${unbooked.length === 1 ? "" : "s"} the broker never reported` : "Accept the difference",
    /** how many gaps accepting covers, and whether some stay open */
    gaps: views.filter((v) => v.canAccept).length === 1 ? "this gap" : "these gaps", some };
}
export const RECON_WORDS = {
  agree: (ts: string | null) => `${NAME}'s books and the broker's account agree${ts ? ` (checked ${timeBoth(ts)})` : ""}. Nothing to do.`,
  how: `${NAME} compares its own record of shares and cash with the broker at every start, at every session start and at the close, and the shares through the day too. If they differ it stops new buys until they agree again or you accept the difference. Sales always go on.`,
  stopped: [`${NAME}'s books and the broker don't agree, so new buys are stopped.`, " Sales and \"sell everything\" still work."],
  close: [`At the last close ${NAME}'s books and the broker differed.`, ` ${NAME} compares them again at the next session start and stops new buys if they still differ. You can accept the difference here then. Sales and "sell everything" always work.`],
  oneStock: [`${NAME}'s books and the broker differ in one stock only.`, " Buys of that stock wait; every other buy, sales and \"sell everything\" go on."],
  unread: [`${NAME} could not read the broker's account, so its books are not compared yet.`, " No new buys until it can. Sales and \"sell everything\" still work."],
  book: "Book the broker's fill", accept: "Accept it without booking", compared: "I compared these numbers with the broker's account.",
  off: "The engine isn't running, so it can't do anything now. Start it, then come back.",
  lost: `This page gets no news of ${NAME} now, so nothing can be accepted from here. Come back in a few minutes.`,
  sent: "Sent. The engine reads the broker once more and acts only if the numbers are still the same. This takes about 10 seconds; this page updates by itself.",
  decide: `For each one: book it puts the shares the broker filled into ${NAME}'s books, at the broker's average price for that order (the rule can then sell them, and buys in the stock resume), or accept it leaves the books as they are and stops waiting for the report. Nothing is bought or sold. The other gaps on this page are looked at again afterwards.`,
  /** before "starts buying again", and after it */
  means: (gaps: string) => `Accepting means: ${NAME} keeps its books as they are, treats ${gaps} as known, and `, buying: "starts buying again",
  after: (some: boolean) => `. Nothing is bought or sold to close the gap. If a number changes later, buys stop again.${some ? " The differences marked as not acceptable stay open and keep their own stop on buys." : ""}`,
  only: "Do this only after you have compared these numbers with the broker's account and know why they differ.",
  whyBook: "Why (kept in the engine's record)", whyDiffer: "Why they differ (kept in the engine's record)", egBook: "for example: the broker never listed this fill", egDiffer: "for example: a broker fee the books don't include",
  sending: "Sending…", sendBook: "Send my decision", sendAccept: "Accept the difference and resume buys",
} as const;
