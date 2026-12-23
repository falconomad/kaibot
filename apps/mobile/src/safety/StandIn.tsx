// The two controls when the Safety page, or the controls card itself, breaks while it is drawn: Pause buying and Sell
// everything, with as little code as they need (no health answer, no overview, no card of the page). The same commands with
// one key each, kept until an answer is known; Sell everything asks first and nothing closes the question while it is sent.
import { useEffect, useRef, useState } from "react";
import { NAME } from "@kaibot/shared/brand";
import { flattenWords } from "@kaibot/shared/controlwords";
import { intentKeys } from "@kaibot/shared/intentkey";
import { isFor, saleAnswered, saleKey, useSale } from "@kaibot/shared/salereceipt";
import type { Run } from "@kaibot/shared/types";
import { CONTROL_WORDS } from "@kaibot/shared/useControls";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { api } from "../webapi";

type Kind = "pause" | "flatten_and_stop";
export const STAND_IN = { title: "Part of the Safety page couldn't load.", text: "The two controls still work from here.",
  pause: "Pause is sent. The engine picks it up within about 10 seconds while it runs.", sell: `Sell everything is sent. ${NAME} picks it up within about 10 seconds while it runs.` } as const;

/** `run` null: no run could be read (yet); the two controls need none. `title`: what is missing then. */
export function StandIn({ run, retry, title = STAND_IN.title, onHeld }: { run: Run | null; retry: () => void; title?: string; /** a question is open or a command is on its way: this must stay */ onHeld?: (on: boolean) => void }) {
  const [busy, setBusy] = useState<Kind | null>(null), [done, setSent] = useState<Kind[]>([]), [failed, setFailed] = useState<string | null>(null), [ask, setAsk] = useState(false);
  const keys = useRef(intentKeys()).current, out = useRef(false);
  // the sale's receipt and key are the page's own (lib/salereceipt.ts): going back never sends a second one
  const id = run?.id ?? null, sale = useSale(), sent = isFor(sale, id) && sale.at !== null && !done.includes("flatten_and_stop") ? [...done, "flatten_and_stop" as const] : done;
  const live = !run || (run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status)), held = ask || busy !== null;
  useEffect(() => { onHeld?.(held); }, [held, onHeld]);
  const send = async (kind: Kind) => {
    if (out.current) return;
    out.current = true; setBusy(kind); setFailed(null);
    const key = kind === "pause" ? keys.key(kind) : saleKey(id);
    try { await api.command(kind, undefined, key); if (kind === "pause") keys.done(kind); else saleAnswered(key); setSent((s) => [...s, kind]); setAsk(false); }
    catch (e) { setFailed(`No answer to the command: ${e instanceof Error ? e.message : String(e)}. Try again; a second try of the same command is queued once.`); }
    finally { out.current = false; setBusy(null); }
  };
  // nothing here has read whether kaibo runs, so the question promises no time (audit 8, W8-3)
  const w = flattenWords({ stocks: null, value: null, unread: true, state: { kind: "unknown", tone: "warn" }, started: run?.started_on ?? null, now: new Date() }), error = failed ? <T size="sm" tone="down" accessibilityRole="alert">{failed}</T> : null;
  return (
    <Card testID="stand-in">
      <T weight="600" accessibilityRole="alert">{title}</T>
      {live && <><T size="sm" tone="text2">{STAND_IN.text}</T>
        <Button full primary label={busy === "pause" ? CONTROL_WORDS.sending : "Pause buying"} busy={busy !== null} disabled={sent.includes("pause")} onPress={() => void send("pause")} testID="stand-in-pause" />
        <Button full kind="danger" label={CONTROL_WORDS.sell} hint="Asks first" busy={busy !== null} disabled={sent.includes("flatten_and_stop")} onPress={() => { setFailed(null); setAsk(true); }} testID="stand-in-sell" /></>}
      {sent.includes("pause") && <T size="sm" accessibilityLiveRegion="polite">{STAND_IN.pause}</T>}
      {sent.includes("flatten_and_stop") && <T size="sm" accessibilityLiveRegion="polite">{STAND_IN.sell}</T>}
      {!ask && error}
      <Button kind="link" label="Try to load it again" disabled={busy !== null} onPress={retry} />
      <Sheet open={ask} onClose={() => setAsk(false)} busy={busy !== null} title={w.title} testID="stand-in-sheet" footer={<>
        <Button full primary label={CONTROL_WORDS.keep} disabled={busy !== null} onPress={() => setAsk(false)} />
        <Button full kind="danger" label={busy ? CONTROL_WORDS.sending : w.confirm} busy={busy !== null} onPress={() => void send("flatten_and_stop")} testID="stand-in-confirm" /></>}>
        <T>{w.what}</T>{w.when ? <T>{w.when}</T> : null}<T weight="600">{w.ends}</T>{error}
      </Sheet>
    </Card>
  );
}
