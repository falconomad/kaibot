// A status row and the sheet behind it, from the web's facts (lib/statusrows.ts): Home's rows above the pot and Safety's.
import { useRouter } from "expo-router";
import { useState } from "react";
import { Linking } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { JOURNAL_STEPS } from "@kaibot/shared/journalwords";
import type { StatusFact } from "@kaibot/shared/statusrows";
import { holdingsLine } from "@kaibot/shared/stopfacts";
import { Button } from "./Button";
import { ExperimentBody } from "./Experiment";
import { Sheet } from "./Sheet";
import { StatusRow } from "./StatusRow";
import { T } from "./Text";

/** A fact's explanation, for a page that draws the row itself (Safety). `close`: a link leaves the sheet first. */
export function FactBody({ f, close }: { f: Pick<StatusFact, "body">; close: () => void }) {
  const router = useRouter();
  return (
    <>
      {f.body.map((s, i) => "p" in s ? <T key={i} size={s.small ? "sm" : "md"} tone={s.muted ? "text2" : "text"}>{s.p.replace(/`/g, "")}</T>
        : "list" in s ? s.list.map((x) => <T key={x}>{`• ${x}`}</T>)
        : "to" in s ? <Button key={i} kind="link" label={s.label} onPress={() => { close(); router.push(s.to as never); }} />
        : "href" in s ? <Button key={i} kind="link" label={s.label} onPress={() => void Linking.openURL(s.href)} />
        : "journal" in s ? [...JOURNAL_STEPS.map((x) => <T key={x}>{x}</T>), s.journal.known ? <T key="h" tone="text2">{holdingsLine(s.journal, NAME)}</T> : null]
        : <ExperimentBody key={i} e={s.experiment} md={s.md} />)}
    </>
  );
}
export function FactRow({ f }: { f: StatusFact }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <StatusRow tone={f.tone} onPress={() => setOpen(true)} sub={f.review}>{f.more ? <T weight="500">{f.text}<T tone="text2">{` · ${f.more}`}</T></T> : f.text}</StatusRow>
      <Sheet open={open} onClose={() => setOpen(false)} title={f.title}>
        <FactBody f={f} close={() => setOpen(false)} />
      </Sheet>
    </>
  );
}
