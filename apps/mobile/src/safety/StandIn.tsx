// The two controls when the Safety page, or the controls card itself, breaks while it is drawn: Pause buying and Sell
// everything, with as little code as they need (no health answer, no overview, no card of the page). The same commands with
// one key each, kept until an answer is known; Sell everything asks first and nothing closes the question while it is sent.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useCommands } from "@kaibot/shared/commandstore";
import { flattenWords, goneRun, runName } from "@kaibot/shared/controlwords";
import { runRefused } from "@kaibot/shared/runname";
import { noteRefused, useRunGone } from "@kaibot/shared/rungone";
import { isBefore } from "@kaibot/shared/runrefusal";
import type { Run } from "@kaibot/shared/types";
import { CONTROL_WORDS, commandFailed } from "@kaibot/shared/useControls";
import { OFFLINE, said } from "@kaibot/shared/writes";
import { useOnline } from "../net";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { api } from "../webapi";

type Kind = "pause" | "flatten_and_stop";
export const STAND_IN = { title: "Part of the Safety page couldn't load.", text: "The two controls still work from here.",
  pause: "Pause is sent. The engine picks it up within about 10 seconds while it runs." } as const;

/** `run` null: no run could be read (yet); the two controls need none, and name none then (migration 0110). The same once a
 *  command for it was refused and the list still can't be read (lib/rungone.ts). `title`: what is missing then. */
export function StandIn({ run: given, retry, title = STAND_IN.title, onHeld }: { run: Run | null; retry: () => void; title?: string; /** a question is open or a command is on its way: this must stay */ onHeld?: (on: boolean) => void }) {
  const gone = useRunGone(given), run = gone ? null : given, forRun = run?.id ?? 0;
  // the question is for the run it was asked for: it never turns into one for another run under the finger
  const [failed, setFailed] = useState<{ e: unknown; run: number } | null>(null), [asked, setAsked] = useState<number | null>(null), ask = asked === forRun, setAsk = (on: boolean) => setAsked(on ? forRun : null), online = useOnline(), qc = useQueryClient();
  // what may be sent, with which key, and what is said of it: lib/commandstate.ts, as on the page itself
  // The overview is not read here, so a run that is paused by the list gets no "Resume buying": this stands in for the
  // controls that only stop things, as on the web, and a pause that is not needed changes nothing (#2097, 1)
  const c = useCommands(run && { id: run.id, status: "running" }, null), { main, sale } = c.view, busy = c.sending;
  const live = !run || (run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status)), held = ask || busy !== null;
  useEffect(() => { onHeld?.(held); }, [held, onHeld]);
  const send = async (kind: Kind) => {
    setFailed(null);
    try { if (await c.send(kind, (key, payload) => api.command(kind, payload, key))) setAsk(false); }
    catch (e) { noteRefused(qc, e, forRun); if (runRefused(e)) void qc.invalidateQueries({ queryKey: ["runs"] }); setFailed({ e, run: forRun }); }
  };
  // nothing here has read whether kaibo runs, so the question promises no time (audit 8, W8-3)
  const w = flattenWords({ name: run ? runName(run) : "the run in progress now", stocks: null, value: null, unread: true, state: { kind: "unknown" }, started: run?.started_on ?? null, now: new Date() }), error = failed && (!gone || !failed.run) ? <T size="sm" tone="down" accessibilityRole="alert">{said(failed.e, commandFailed(failed.e, isBefore(failed.run, forRun)))}</T> : null;
  return (
    <Card testID="stand-in">
      <T weight="600" accessibilityRole="alert">{title}</T>
      {gone && given && <T size="sm" tone="amber" accessibilityRole="alert">{goneRun(given)}</T>}
      {live && <><T size="sm" tone="text2">{online ? STAND_IN.text : OFFLINE.text}</T>
        <Button full primary label={busy === "pause" ? CONTROL_WORDS.sending : main.label} busy={busy !== null} disabled={!main.on} onPressIn={c.main.down} onPressOut={c.main.up} onPress={() => { if (c.main.tap() === "pause") void send("pause"); }} testID="stand-in-pause" />
        <Button full kind="danger" label={CONTROL_WORDS.sell} hint="Asks first" busy={busy !== null} disabled={!sale.on} onPress={() => { setFailed(null); setAsk(true); }} testID="stand-in-sell" /></>}
      {!main.on && !busy && <T size="sm" accessibilityLiveRegion="polite">{STAND_IN.pause}</T>}
      {sale.text && <T size="sm" accessibilityLiveRegion="polite">{sale.text}</T>}
      {!ask && error}
      <Button kind="link" label="Try to load it again" disabled={busy !== null} onPress={retry} />
      <Sheet open={ask} onClose={() => setAsk(false)} busy={busy !== null} title={w.title} testID="stand-in-sheet" footer={<>
        <Button full primary label={CONTROL_WORDS.keep} disabled={busy !== null} onPress={() => setAsk(false)} />
        <Button full kind="danger" label={busy ? CONTROL_WORDS.sending : w.confirm} busy={busy !== null} onPress={() => void send("flatten_and_stop")} testID="stand-in-confirm" /></>}>
        <T>{w.what}</T>{w.when ? <T>{w.when}</T> : null}<T weight="600">{w.ends}</T>{sale.note ? <T tone="amber">{sale.note}</T> : null}{error}
      </Sheet>
    </Card>
  );
}
