// Home's quiet cards under the chart, each its own answer and gone when it has nothing to say: the status rows, "Since
// you last looked", the market notices, the headline line, the upcoming earnings and the engine's daily note. The facts
// and the sentences are the web's (lib/statusrows, sincelast, notices, headlines, earnings, engineevents).
import { openPage } from "@/openPage";
import { useQuery } from "@tanstack/react-query";
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Linking, View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withSequence, withTiming } from "react-native-reanimated";
import { NAME, brandText } from "@kaibot/shared/brand";
import { HELD_UNKNOWN_TEXT, NOTHING_HELD_TEXT, NOT_LOADED_TEXT, TIME_LABEL, clearText, coverage, dateText, estimateText, fetchUpcoming, missingText, rowSourceText, sourceText, staleText, untilText } from "@kaibot/shared/earnings";
import { type DailyNote, isToday, noteLabel } from "@kaibot/shared/engineevents";
import { dateWord } from "@kaibot/shared/fmt";
import { engineDetail } from "@kaibot/shared/experiment";
import type { Freshness } from "@kaibot/shared/freshness";
import { DWELL_MS, type Headline, SOURCE_LABEL, STATIC_ROWS, TAGS, age, fetchHeadlines, newsNote, nextIndex } from "@kaibot/shared/headlines";
import { BIG_DAY_WHY, HOW_OFTEN, KIND_LABEL, LISTING_WHY, NOTICES_EVERY, type Notice, type Notices, ONLY_INFORMS, clock, dayName, eligibleRows, fetchNotices, homeNotices, merged, noticeLine, noticesFreshness, untilText as noticeUntil, when } from "@kaibot/shared/notices";
import { noteWords } from "@kaibot/shared/notewords";
import { MIN, poll } from "@kaibot/shared/poll";
import { serverNow } from "@kaibot/shared/serverclock";
import { digest, lookWords, takeLook } from "@kaibot/shared/sincelast";
import type { Say, StatusFact, StatusIcon } from "@kaibot/shared/statusrows";
import { holdingsLine } from "@kaibot/shared/stopfacts";
import type { Run } from "@kaibot/shared/types";
import { HUE_ICONS } from "@kaibot/shared/hueIcons";
import { TILE_ICON } from "@kaibot/shared/tileicons";
import { type Tone, useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListRow } from "../ui/Cards";
import { ExperimentBody } from "../ui/Experiment";
import { FreshNote } from "../ui/FreshNote";
import { Icon } from "../ui/Icon";
import { useHold } from "../ui/InOrder";
import { KV } from "../ui/KV";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { MAX_SCALE, T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { useVisible } from "../visible";
import { useRunCtx } from "../run";
import { api } from "../webapi";

export const INFO = "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 11 V16.5 M12 7.5 H12.01";
const FLASK = "M9 3 H15 M10 3 V9 L5 18 A2 2 0 0 0 6.8 21 H17.2 A2 2 0 0 0 19 18 L14 9 V3 M7.5 15 H16.5";
const FLAG = "M5 21V4m0 0h11l-2 4 2 4H5", CAL = "M7 3v3m10-3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z";

const FACT_ICON: Record<StatusIcon, string> = { warn: TILE_ICON.warn, cal: TILE_ICON.cal, flask: FLASK, moon: HUE_ICONS.moon, info: INFO };
const FACT_TONE: Record<StatusFact["tone"], Tone> = { breach: "red", warn: "amber", info: "blue", neutral: "grey", exp: "violet" };
/** A status row and its explanation in a sheet, from lib/statusrows' facts (Home and Safety). */
export function FactRow({ f, onShow }: { f: StatusFact; /** the new run's button */ onShow?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <View accessibilityLiveRegion={f.tone === "breach" ? "polite" : "none"}>
      <ListRow icon={FACT_ICON[f.icon ?? "warn"]} tone={FACT_TONE[f.tone]} title={f.head ?? f.title} sub={[`${f.text}${f.more ? ` · ${f.more}` : ""}`, f.review].filter(Boolean).join("\n")} onPress={() => setOpen(true)} hint="Opens the explanation" />
      <Sheet open={open} onClose={() => setOpen(false)} title={f.title}>
        {f.body.map((b, i) => <Said key={i} b={b} close={() => setOpen(false)} />)}
        {onShow && <Button full primary label="Show the new run" onPress={() => { setOpen(false); onShow(); }} />}
      </Sheet>
    </View>
  );
}
export function Said({ b, close }: { b: Say; close: () => void }) {
  const t = useTheme();
  if ("list" in b) return <View style={{ gap: t.space[2] }}>{b.list.map((x) => <View key={x} style={{ flexDirection: "row", gap: t.space[2] }}><T>{"\u2022"}</T><T style={{ flex: 1 }}>{x}</T></View>)}</View>;
  if ("to" in b) return <Button kind="link" label={b.label} onPress={() => { close(); openPage(b.to as never); }} />;
  if ("href" in b) return <Button kind="link" label={b.label} hint="Opens in the browser" onPress={() => { void Linking.openURL(b.href); }} />;
  if ("experiment" in b) return <ExperimentBody e={b.experiment} md={b.md} />;
  if ("journal" in b) return (
    <>
      <T>{`An entry in ${NAME}'s local journal failed its check, so the engine stopped and will refuse every start until the file is dealt with. It will not start by itself.`}</T>
      <T>{'At the Mac: move the damaged journal file aside, then restore last night\'s backup, or start a fresh journal from Supabase ("Taking over" in docs/ops/ledger.md). Do not edit the file.'}</T>
      {b.journal.known && <T tone="text2">{holdingsLine(b.journal, NAME)}</T>}
    </>
  );
  return <T size={b.small ? "sm" : "md"} tone={b.muted ? "text2" : "text"}>{b.p.split("`").map((x, i) => (i % 2 ? <T key={i} size={b.small ? "sm" : "md"} weight="600">{x}</T> : x))}</T>;
}

export function Banner({ warn = false, lead, children }: { warn?: boolean; lead?: string; children: string }) {
  const t = useTheme();
  return (
    <View accessible accessibilityLiveRegion="polite" style={{ borderWidth: 1, borderColor: warn ? t.c.warnLine : t.c.line, backgroundColor: t.c.surface, borderRadius: t.radius.row, paddingVertical: t.space[4], paddingHorizontal: t.space[5] }}>
      <T size="sm">{lead ? <T size="sm" weight="600">{`${lead} `}</T> : null}{children}</T>
    </View>
  );
}

/** What happened since the last visit; each line opens its Activity row. */
export function SinceLastLook({ run }: { run: Run }) {
  const t = useTheme(), seen = useVisible(), [since, setSince] = useState(() => takeLook(run.id)), on = since !== null;
  useFocusEffect(useCallback(() => { if (seen) setSince(takeLook(run.id)); }, [run.id, seen]));
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: on, retry: false, staleTime: 60_000 });
  const tape = useQuery({ queryKey: ["tape-since", run.id], queryFn: () => api.tape(run.id, 100), enabled: on, retry: false, staleTime: 60_000 });
  const { filling = false, close } = useRunCtx(); // what the owner accepted comes with the book: no line says "differ" before it is read
  useHold(health.isLoading || tape.isLoading || filling);
  if (since === null || filling || (health.isPending && tape.isPending) || (health.isError && tape.isError)) return null;
  const d = digest(since, health.data?.events, tape.data, run.id, health.data?.halts, engineDetail(health.data?.heartbeat), close?.rec.told);
  if (!d.lines.length) return null;
  return (
    <View style={{ gap: t.space[2] }}>
      <T size="cap" weight="600" tone="text2" accessibilityRole="header">{`Since you last looked · ${lookWords(since)}`}</T>
      {d.lines.map((l) => (
        <Quiet key={l.key} label={l.text} onPress={() => openPage(l.to as never)} start={<View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: l.tone === "red" ? t.c.fail : l.tone === "warn" ? t.c.warn : t.c.text3 }} />} />))}
      {d.more > 0 && <Button kind="link" label={`${d.more} more on Activity`} onPress={() => openPage("/activity?symbol=")} />}
      {(health.isError || tape.isError) && <T size="cap" tone="text2">{`Part of the record couldn't be read: ${health.isError ? "engine events" : "buys and sells"}.`}</T>}
    </View>
  );
}
/** A calm 48 px row that opens something. */
function Quiet({ label, onPress, start, spoken }: { label: string; onPress: () => void; start: React.ReactNode; spoken?: string }) {
  const t = useTheme();
  return (
    <Press scale={0.98} onPress={onPress} accessibilityLabel={spoken ?? label} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 48, paddingVertical: t.space[2], paddingHorizontal: t.space[3], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface }}>
      {start}<T size="sm" weight="500" style={{ flex: 1 }}>{label}</T><Icon d="chevron" size={18} color={t.c.stale} />
    </Press>
  );
}

/** "New on the market" and "Big day": they inform only. */
export function MarketNotices() {
  const t = useTheme(), q = useQuery({ queryKey: ["market-notices"], queryFn: fetchNotices, staleTime: 10 * MIN, ...poll(NOTICES_EVERY) }), [all, setAll] = useState(false);
  useHold(q.isLoading);
  if (!q.data) return q.isError ? <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T size="cap" tone="text2">Market notices could not load.</T><Button kind="link" label="Try again" onPress={() => { void q.refetch(); }} /></View> : null;
  const rows = homeNotices(q.data), rest = rows.length - 2;
  if (!rows.length) return null;
  return (
    <View accessibilityLabel="Market notices" style={{ gap: t.space[2] }}>
      {rows.slice(0, 2).map((x) => <NoticeRow key={`${x.kind}-${x.flag}-${x.session}-${x.symbol ?? ""}`} n={x} data={q.data!} />)}
      {rest > 0 && <Quiet label={`${rest} more market notice${rest === 1 ? "" : "s"}`} onPress={() => setAll(true)} start={<Icon d={CAL} size={20} />} />}
      <FreshNote f={noticesFreshness(q.dataUpdatedAt, q.isError)} what="Market notices" />
      <Sheet open={all} onClose={() => setAll(false)} title="Market notices"><NoticeList data={q.data} /><T size="cap" tone="text2">{ONLY_INFORMS}</T></Sheet>
    </View>
  );
}
function NoticeRow({ n, data }: { n: Notice; data: Notices }) {
  const [open, setOpen] = useState(false), line = noticeLine(n, data), listing = n.kind === "new_listing", icon = <Icon d={listing ? FLAG : CAL} size={20} />;
  const ny = n.starts ? clock(n.starts, "America/New_York") : null, w = when(n, data);
  return (
    <>
      <Quiet label={line} spoken={`${KIND_LABEL[n.kind]}: ${line}`} onPress={() => setOpen(true)} start={icon} />
      <Sheet open={open} onClose={() => setOpen(false)} title={noticeLine(n, data, { full: true })}>
        <View style={{ flexDirection: "row", gap: 8, alignItems: "center" }}>{icon}<T size="cap" weight="600" tone="text2">{KIND_LABEL[n.kind]}</T></View>
        {listing ? <>
          <T>{LISTING_WHY}</T>
          {n.first_eligible && <T>{`Its rules could first look at ${n.symbol} ${noticeUntil(n.session, n.first_eligible)}.`}</T>}
          <View><KV k="First day of trading" first>{`${dayName(n.session)}${w === "next" || w === "later" ? " (expected)" : ""}`}</KV>{eligibleRows(n).map(([k, v]) => <KV key={k} k={k}>{v}</KV>)}</View>
          <T tone="text2">{"The earliest dates, not a forecast. The standard rule looks only at S&P 500 companies, and a new company can join the index after 12 months of trading at the earliest."}</T>
          {n.alsoBigDay && <T tone="text2">{`${NAME} is also recording how the rest of the market moves ${w === "today" ? "today" : "on its first day"}.`}</T>}
        </> : <>
          <T>{BIG_DAY_WHY}</T>
          {HOW_OFTEN[n.flag] && <T tone="text2">{HOW_OFTEN[n.flag]}</T>}
          <View><KV k="When" first>{`${dayName(n.session)}${n.starts ? ` · ${clock(n.starts)} your time` : ""}`}</KV>{ny && <KV k="In New York">{`${ny} ET`}</KV>}</View>
        </>}
        <NoticeList data={data} except={n} title={listing ? "Also this week" : "Coming up"} />
        <T size="cap" tone="text2">{ONLY_INFORMS}</T>
      </Sheet>
    </>
  );
}
function NoticeList({ data, except, title }: { data: Notices; except?: Notice; title?: string }) {
  const t = useTheme();
  const items = merged(data).filter((x) => x.session >= data.today || (x.kind === "new_listing" && x.session >= data.from))
    .filter((x) => !except || !(x.kind === except.kind && x.flag === except.flag && x.session === except.session && x.symbol === except.symbol));
  if (!items.length) return null;
  return (
    <View style={{ gap: t.space[2] }}>{title && <T size="cap" caps tone="text3">{title}</T>}
      {items.map((x) => <View key={`${x.kind}-${x.flag}-${x.session}-${x.symbol ?? ""}`} accessible style={{ flexDirection: "row", gap: t.space[3] }}><T size="sm" tone="text2" style={{ width: 96 }}>{dayName(x.session)}</T><T size="sm" style={{ flex: 1 }}>{noticeLine(x, data, { list: true })}</T></View>)}</View>
  );
}

/** One headline at a time, about 6 s each; a tap holds it. With less motion asked for: a short still list. */
export function Headlines({ fresh }: { fresh: Freshness | null }) {
  const q = useQuery({ queryKey: ["headlines", "owner"], queryFn: () => fetchHeadlines("owner", api.marketNews), staleTime: MIN, retry: 1, ...poll(2 * MIN) });
  const t = useTheme(), body = useHeadlineHeight(), { fontScale } = useWindowDimensions();
  // it stands above the chart: its room (the card, its edge, the count) is kept while the first answer is on its way
  if (q.isLoading) return <View testID="news-room" style={{ height: body + 2 + t.space[2] + 18 * Math.min(fontScale, MAX_SCALE) }}><Bar h={body + 2} s="box" /></View>;
  return q.data?.items.length ? <HeadlineCard items={q.data.items} fresh={newsNote(q.data, fresh, serverNow())} /> : null;
}
/** Every headline takes the room of the tallest (a tag and two lines), so the page below does not move when it changes. */
function useHeadlineHeight(): number {
  const t = useTheme(), { fontScale } = useWindowDimensions();
  return Math.ceil((18 + 2 * 22) * Math.min(fontScale, MAX_SCALE)) + 4 + 2 * t.space[2];
}
export function HeadlineCard({ items, fresh }: { items: Headline[]; fresh: Freshness | null }) {
  const t = useTheme(), body = useHeadlineHeight(), still = useStill(), seen = useVisible(), [i, setI] = useState(0), [held, setHeld] = useState(false), o = useSharedValue(1), n = items.length;
  useEffect(() => {
    if (still || held || n < 2 || !seen) return;
    const id = setInterval(() => { o.set(withSequence(withTiming(0, { duration: 300 }), withTiming(1, { duration: 300 }))); setTimeout(() => setI((x) => nextIndex(x, n)), 300); }, DWELL_MS);
    return () => clearInterval(id);
  }, [still, held, n, seen, o]);
  const fade = useAnimatedStyle(() => ({ opacity: o.get() }));
  const card = (h: Headline, onPress?: () => void) => (
    <View key={`${h.source}-${h.id}`} style={{ flexDirection: "row", borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface }}>
      <Press scale={0.99} disabled={!onPress} onPress={onPress} accessibilityState={onPress ? { selected: held } : undefined} accessibilityHint={onPress ? (held ? "Paused. Press to go on." : "Press to pause the headlines.") : undefined} style={{ flex: 1, minHeight: onPress ? body : 64, justifyContent: "center", paddingVertical: t.space[2], paddingHorizontal: t.space[3], ...(onPress ? {} : { opacity: 1 }) }}>
        <Animated.View style={[{ gap: 2 }, onPress ? fade : undefined]}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T size="cap" weight="600">{h.symbols[0]}</T>
            {h.tags[0] && <View style={{ borderWidth: 1, borderColor: t.c.lineStrong, borderRadius: t.radius.pill, paddingHorizontal: t.space[2] }}><T size="cap" tone="text2">{TAGS[h.tags[0]]}</T></View>}
            <T size="cap" tone="text2" numberOfLines={1} style={{ flexShrink: 1 }}>{`${h.from ?? SOURCE_LABEL[h.source]} · ${age(h.created_at, serverNow())}`}</T></View>
          <T size="sm" weight="500" numberOfLines={2}>{h.headline}</T>
        </Animated.View>
      </Press>
      {h.url && <Press accessibilityRole="link" accessibilityLabel={`Open the story about ${h.symbols[0]}`} onPress={() => { void Linking.openURL(h.url!); }} style={{ width: 44, alignItems: "center", justifyContent: "center", borderLeftWidth: 1, borderLeftColor: t.c.line }}>
        <Icon d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" size={16} /></Press>}
    </View>
  );
  return (
    <View accessibilityLabel="Stock headlines" style={{ gap: t.space[2] }}>
      {still ? items.slice(0, STATIC_ROWS).map((h) => card(h)) : <>{card(items[i % n], () => setHeld(!held))}{n > 1 && <T size="cap" tone="text3" accessibilityElementsHidden importantForAccessibility="no" style={{ textAlign: "right" }}>{`${held ? "Paused · " : ""}${(i % n) + 1} of ${n}`}</T>}</>}
      <FreshNote f={fresh} what="Headlines" />
    </View>
  );
}

/** The held stocks' next reports; only when there is a date to say. */
export function UpcomingEarnings({ held }: { held: readonly string[] | undefined }) {
  const t = useTheme(), q = useQuery({ queryKey: ["upcoming-earnings"], queryFn: fetchUpcoming, staleTime: 10 * MIN, retry: 1, ...poll(30 * MIN) }), data = q.data;
  useHold(q.isLoading);
  if (!data || data.fetchedAt === null) return null;
  const c = coverage(data, held);
  if (!c.soon.length) return null;
  const clear = clearText(c), missing = missingText(c), stale = staleText(data.fetchedAt, serverNow());
  const none = data.fetchedAt === null ? NOT_LOADED_TEXT : c.soon.length || clear || missing ? null : !c.held ? HELD_UNKNOWN_TEXT : NOTHING_HELD_TEXT;
  return (
    <View style={{ gap: t.space[2], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface }}>
      <T size="cap" weight="600" tone="text2" accessibilityRole="header">Upcoming earnings</T>
      {c.soon.map((r, i) => { const est = estimateText(r), from = rowSourceText(r, c.soon); return (
        <View key={`${r.symbol}-${r.reportDate}`} accessible style={{ flexDirection: "row", gap: t.space[3], minHeight: t.size.tap, paddingVertical: t.space[1], alignItems: "center", borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>
          <T weight="600" style={{ minWidth: 56 }}>{r.symbol}</T>
          <View style={{ flex: 1 }}><T size="sm" weight="500">{dateText(r.reportDate)}</T><T size="cap" tone="text2">{`${untilText(r.daysUntil)}${r.time ? ` · ${TIME_LABEL[r.time]}` : ""}${from ? ` · ${from}` : ""}`}</T>{est && <T size="cap" tone="text2">{est}</T>}</View>
        </View>); })}
      {[none, clear, missing].map((x) => x && <T key={x} size="sm" tone="text2">{x}</T>)}
      <T size="cap" tone="text3">{`${sourceText(data.items)}${stale ? ` · ${stale}` : ""}`}</T>
    </View>
  );
}

export function DailyNoteCard({ note }: { note: DailyNote }) {
  const t = useTheme(), [open, setOpen] = useState(false), now = new Date(), head = `${isToday(note, now) ? "Today" : dateWord(note.session)} in plain words`, label = noteLabel(note, now), body = brandText(noteWords(note.text));
  return (
    <>
      <Press scale={0.98} onPress={() => setOpen(true)} accessibilityLabel={`${head}. ${label}. ${body}`} style={{ gap: t.space[2], padding: t.space[4], borderRadius: t.radius.card, borderWidth: 1, borderColor: t.c.aiLine, backgroundColor: t.c.surface }}>
        <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", columnGap: t.space[3] }}><T weight="600">{head}</T><T size="cap" tone="ai">{label}</T></View>
        <T size="sm" numberOfLines={3}>{body}</T>
      </Press>
      <Sheet open={open} onClose={() => setOpen(false)} title={head}>
        <T>{body}</T>
        <T tone="text2">{`${label}.${note.source === "model" ? " A small AI model wrote it from the engine's own records of the day: the plan, the orders, the fills and the holdings. Every number in it is checked against those records."
          : ` ${NAME} wrote it with a fixed template from the engine's records${note.why ? ` (the AI note was not used: ${brandText(note.why)})` : ""}.`}`}</T>
        <T tone="text2">It explains only. Nothing that trades reads it.</T>
      </Sheet>
    </>
  );
}
