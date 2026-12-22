// The news check's transcript (the web's components/Room.tsx). Model text is untrusted: it is only ever drawn as text, and
// links come only from the evidence pack through safeUrl (http and https, lib/roomview.ts).
import { type ReactNode, useState } from "react";
import { Linking, View } from "react-native";
import { causeText } from "@kaibot/shared/explain";
import { type ResolvedRef, roomOutcome, roomView } from "@kaibot/shared/roomview";
import { ROOM_NOTE, packHead, packMeta, packTitle, refMeta, roomCost, roomResults, unverifiedText } from "@kaibot/shared/tradeview";
import type { PackItem, Room, RoomSession } from "@kaibot/shared/types";
import { Banner } from "../home/Notes";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { KV } from "../ui/KV";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { T, toneOf } from "../ui/Text";

function PackCard({ item, id }: { item: PackItem; id: string }) {
  const url = item.url;
  return (
    <>
      {url ? <Press accessibilityRole="link" accessibilityLabel={packHead(item)} accessibilityHint="Opens in the browser" onPress={() => { void Linking.openURL(url); }} style={{ minHeight: 44, justifyContent: "center" }}><T size="sm" tone="accent" style={{ textDecorationLine: "underline" }}>{packHead(item)}</T></Press> : <T size="sm">{packHead(item)}</T>}
      <T size="cap" tone="text2">{packMeta(item, id)}</T>
      {item.triage?.summary ? <T size="cap">{item.triage.summary}</T> : null}
    </>
  );
}
function Box({ children, bad = false }: { children: ReactNode; bad?: boolean }) {
  const t = useTheme();
  return <View style={{ gap: 2, padding: t.space[2], borderWidth: 1, borderStyle: bad ? "dashed" : "solid", borderColor: bad ? t.c.fail : t.c.line, borderRadius: t.radius.tag, backgroundColor: t.c.surface }}>{children}</View>;
}
function Refs({ refs }: { refs: ResolvedRef[] }) {
  if (!refs.length) return <T size="cap" tone="text2">No evidence cited.</T>;
  return <>{refs.map((r) => <Box key={r.id} bad={!r.item}>{r.item ? <PackCard item={r.item} id={r.id} /> : <><View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8 }}><Tag tone="red">unverified</Tag><T size="sm">not in the evidence pack</T></View><T size="cap" tone="text2">{refMeta(r)}</T></>}</Box>)}</>;
}
function Role({ name, edge, plain = false, children }: { name: string; edge: string; plain?: boolean; children: ReactNode }) {
  const t = useTheme();
  return <View style={{ gap: t.space[2], padding: t.space[3], borderWidth: 1, borderColor: t.c.line, borderLeftWidth: 3, borderLeftColor: edge, borderRadius: t.radius.tag, backgroundColor: plain ? t.c.surface : t.c.aiTint }}><T size="cap" caps tone="text2" accessibilityRole="header">{name}</T>{children}</View>;
}

export function Transcript({ s, trade }: { s: RoomSession; trade?: Room["trade"] }) {
  const t = useTheme(), v = roomView(s), out = roomOutcome(s.status, s.verdict, s.error, s.rules_only), results = roomResults(s, trade), answered = !!(v.proposer || v.critic || v.judge);
  const [pack, setPack] = useState(!answered), cause = (c: string) => `Cause: ${causeText(c)}`, title = packTitle(v.pack.length, v.pack.filter((p) => v.cited.has(p.id)).length);
  return (
    <View style={{ gap: t.space[3] }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[4], rowGap: t.space[2] }}>
        <Tag tone={({ allow: "green", downgrade: "amber", veto: "red" } as const)[out.tag as "allow"] ?? "grey"}>{out.label}</Tag>
        {v.judge && <T size="sm">Cause <T size="sm" weight="600">{causeText(v.judge.cause)}</T></T>}
        {v.judge?.confidence ? <T size="sm">Confidence <T size="sm" weight="600">{v.judge.confidence}</T></T> : null}
        <T size="sm" tone="text2" style={{ marginLeft: "auto" }}>{roomCost(s)}</T>
      </View>
      <T size="sm">{out.text}</T>
      {s.status === "error" && s.error ? <T size="cap" tone="text2">{`error: ${s.error.slice(0, 300)}`}</T> : null}
      {v.unverified > 0 && <Banner warn>{unverifiedText(v.unverified)}</Banner>}
      {results.length > 0 && <View>{results.map((r, i) => <KV key={r.k} first={!i} k={r.k}><T size="sm" weight="500" tone={toneOf(r.v)} style={{ textAlign: "right", flexShrink: 1 }}>{r.text}</T></KV>)}</View>}
      {answered && <>
        <Role name="Proposer · the case for" edge={t.c.ai}>{v.proposer ? <><T>{v.proposer.thesis || "(no thesis)"}</T><T size="cap" tone="text2">{cause(v.proposer.cause)}</T><Refs refs={v.proposer.evidence} /></> : <T tone="text2">No answer.</T>}</Role>
        <Role name="Critic · strongest counter" edge={t.c.warn}>{v.critic ? <><T>{v.critic.counter || "(no counter)"}</T><T size="cap" tone="text2">{cause(v.critic.cause)}</T>
          {v.critic.redFlags.map((f, i) => <T key={i} size="sm" tone="down">{`\u2022 ${f}`}</T>)}<Refs refs={v.critic.evidence} /></> : <T tone="text2">No answer.</T>}</Role>
        <Role name="Judge" edge={t.c.ink} plain>{v.judge ? <>
          <View><KV first k="Verdict">{`${v.judge.verdict || "—"} · ${causeText(v.judge.cause)} · ${v.judge.confidence || "—"} confidence`}</KV><KV k="Invalidation">{v.judge.invalidation || "—"}</KV><KV k="Horizon">{v.judge.horizon ? `${v.judge.horizon} min` : "—"}</KV></View>
          <T size="cap" caps tone="text2">Evidence the judge relied on</T><Refs refs={v.judge.evidence} /></> : <T tone="text2">No verdict.</T>}</Role>
      </>}
      {v.pack.length > 0 && <View style={{ gap: t.space[2] }}>
        <Button kind="link" label={title} accessibilityLabel={`${pack ? "Hide" : "Show"} ${title}`} onPress={() => setPack(!pack)} />
        {pack && v.pack.map((p) => <Box key={p.id}><PackCard item={p} id={p.id} />{!v.cited.has(p.id) && <T size="cap" tone="text2">not cited</T>}</Box>)}
      </View>}
      <T size="cap" tone="text2">{ROOM_NOTE}</T>
    </View>
  );
}
