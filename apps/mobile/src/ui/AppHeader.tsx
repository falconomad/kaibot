// The top of every page, as on the web's phone layout: the logo at 20, PAPER in line, the run switcher, and the quiet
// status line under them; then the strips for a lost connection and the red halt bar. All of it reads the run's frame
// (src/run.tsx); before there is a run it shows the logo and PAPER alone.
import { openPage } from "@/openPage";
import { usePathname } from "expo-router";
import { useState } from "react";
import { Linking, View, useWindowDimensions } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { engineDetail, experimentTag, runExperiments } from "@kaibot/shared/experiment";
import { marketSession, nextDecision, noDecision } from "@kaibot/shared/nextdecision";
import { DB_DOWN, DB_DOWN_WHY, DB_ERROR } from "@kaibot/shared/ownernotes";
import { serverNow } from "@kaibot/shared/serverclock";
import { hm } from "@kaibot/shared/shellstate";
import { holdingsLine } from "@kaibot/shared/stopfacts";
import { LABEL_TINY, MARKET_SHORT, marketWords } from "@kaibot/shared/marketsession";
import { tradingLine } from "@kaibot/shared/tradingstate";
import { type Frame, useFrame } from "../run";
import { useTheme } from "../theme";
import { oddities } from "../selfcheck";
import { RunSwitch } from "../profiles/RunSwitch";
import { TILE_ICON } from "@kaibot/shared/tileicons";
import { Button } from "./Button";
import { Icon } from "./Icon";
import { ExperimentSheet } from "./Experiment";
import { Logo } from "./Logo";
import { Press } from "./Press";
import { Sheet } from "./Sheet";
import { useOnline } from "../net";
import { WEB_URL } from "../env";
import { NoteStrip, OfflineNote } from "./States";
import { T } from "./Text";
import { face, useEdges } from "./platform";

export function AppHeader({ run = true, odd = oddities() }: { /** what this phone's dates or numbers answer wrongly */ odd?: string[]; /** the run switcher and the status line; the start screens leave them out */ run?: boolean }) {
  const t = useTheme(), edge = useEdges(), all = useFrame(), f = run ? all : null, path = usePathname(), online = useOnline();
  return (
    <View style={{ zIndex: 2 }}>
      <View style={{ paddingTop: edge.top, backgroundColor: t.c.surface, borderBottomWidth: 1, borderBottomColor: t.c.surface2 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], paddingHorizontal: t.space[4], paddingTop: t.space[1] }}>
          <Press accessibilityLabel={`${NAME} home`} accessibilityRole="link" onPress={() => openPage("/")} style={{ minHeight: t.size.tap, justifyContent: "center" }}><Logo /></Press>
          <Paper f={f} />
          {run && <Intel />}
          <View style={{ flex: 1 }} />
          {f?.ctx.run.kind === "paper" && <RunSwitch run={f.ctx.run} runs={f.ctx.runs} pickRun={f.ctx.pickRun} overview={f.ctx.overview} />}
        </View>
        {f && <StatusStrip f={f} />}
        <View style={{ height: t.space[1] }} />
      </View>
      {odd.length > 0 && <NoteStrip tone="warn" title="This phone writes dates or numbers in its own way:">{`the day, market hours or amounts can be wrong here. Read them on the web. Pause buying and Sell everything still work. Send Claude this line: ${odd.join("; ")}`}</NoteStrip>}
      {f && f.facts.red.length > 0 && <HaltBar items={f.facts.red} f={f} />}
      {(run ? f && !f.online : !online) && <OfflineNote since={all?.readAt ?? null} />}
      {f && f.online && f.dbDown && <NoteStrip tone="warn" title={`${f.answered ? DB_ERROR : DB_DOWN}:`} action={<Button kind="link" label="Try again" onPress={f.ctx.retryOverview} />}>{`the figures below may be behind. ${DB_DOWN_WHY} ${holdingsLine(f.facts.stops, NAME)}`}</NoteStrip>}
      {f && f.facts.red.length === 0 && f.facts.risk.severity === "warn" && path !== "/" && path !== "/safety" && <NoteStrip tone="warn" title="Heads up:">{f.facts.risk.items.join(" · ")}</NoteStrip>}
    </View>
  );
}
/** The way to kaibo-intel (Beta), as in the web's header: the whole of it at the website's /intel, in the browser.
 *  The tag stands under the word, so the run's name keeps its room. */
function Intel() {
  const t = useTheme();
  return (
    <Press accessibilityRole="link" accessibilityLabel="Intel Beta. Opens in the browser" onPress={() => { Linking.openURL(WEB_URL ? `${WEB_URL}/intel/` : "https://kaibo-intel.vercel.app").catch(() => undefined); }}
      style={{ alignItems: "center", justifyContent: "center", minHeight: t.size.tap, minWidth: t.size.tap, flexShrink: 0 }}>
      <T size="sm" weight="500" tone="text2" maxFontSizeMultiplier={1.1}>Intel</T>
      <View style={{ backgroundColor: t.c.surface2, borderRadius: t.radius.pill, paddingHorizontal: 5, minHeight: 14, justifyContent: "center" }}><T maxFontSizeMultiplier={1.1} tone="text2" style={{ fontSize: 10, lineHeight: 12, fontFamily: face("700") }}>Beta</T></View>
    </Press>
  );
}
/** PAPER; while a rule runs as an experiment it opens the experiment's sheet. */
function Paper({ f }: { f: Frame | null }) {
  const t = useTheme(), [open, setOpen] = useState(false);
  const e = f?.ctx.run.kind === "paper" ? runExperiments(f.ctx.run, f.ctx.overview?.heartbeat).find((x) => x.experiment) ?? null : null;
  const pill = <View style={{ backgroundColor: t.c.warn, borderRadius: t.radius.pill, paddingHorizontal: 6, minHeight: 18, justifyContent: "center" }}><T maxFontSizeMultiplier={1.1} style={{ fontSize: 12, lineHeight: 15, letterSpacing: 0.96, fontFamily: face("700"), color: t.c.onWarn }}>PAPER</T></View>;
  if (!e) return pill;
  return (
    <>
      <Press onPress={() => setOpen(true)} accessibilityLabel={`PAPER: ${experimentTag(e)}`} style={{ minHeight: t.size.tap, justifyContent: "center" }}>{pill}</Press>
      <ExperimentSheet e={e} md={f!.facts.md} open={open} onClose={() => setOpen(false)} />
    </>
  );
}
/** One quiet line while all is well ("Running · Open · next decision Tue", "as of 14:32"); the dot and the words in amber or red
 *  when something is wrong; only the market where the state is already on the screen. A tap opens Safety. */
export function StatusStrip({ f }: { f: Frame }) {
  const t = useTheme(), { ts, facts, readAt } = f, path = usePathname();
  const wrong = ts ? ts.tone === "warn" || ts.tone === "red" : !facts.chip.live && !facts.chip.asleep;
  // Safety's card and the red notice say the state: the strip then says the market alone, never the same thing twice
  const quiet = !!ts && ts.kind !== "offline" && (facts.red.length > 0 || path === "/safety");
  const dot = !ts ? (facts.chip.live ? t.c.live : wrong ? t.c.warn : t.c.text3) : ts.kind === "running" || ts.tone === "ok" ? t.c.live : { calm: t.c.text3, warn: t.c.warn, red: t.c.fail, ok: t.c.live }[ts.tone];
  const beat = facts.engineBeat, next = ts && !wrong && !noDecision(f.ctx.run, facts.known?.pending_commands) ? nextDecision(engineDetail(facts.known?.heartbeat), serverNow(), f.ctx.run.standard) : null;
  const narrow = useWindowDimensions().width <= 360; // as on the web: the whole day, without the word "decision"
  const words = ts ? LABEL_TINY[ts.kind] : facts.chip.text;
  const rest = ts ? ` · ${MARKET_SHORT[marketSession(serverNow(), beat)]}${next ? ` · next ${narrow ? "" : "decision "}${next}` : ""}` : facts.chip.sub ? ` · ${facts.chip.sub}` : "";
  const asOf = readAt && !f.ctx.asOf ? `as of ${hm(readAt)}` : "";
  return (
    <Press scale={0.99} onPress={() => openPage("/safety")} accessibilityRole="link" accessibilityHint="Opens Safety"
      accessibilityLabel={`Trading: ${ts ? `${tradingLine(ts)}${ts.needsYou ? " (needs you)" : ""}${next ? ` · next decision ${next}` : ""}` : `${facts.chip.text} ${facts.chip.sub}`}${asOf ? ` · ${asOf}` : ""}`}
      style={{ minHeight: t.size.tap, justifyContent: "center", paddingHorizontal: t.space[4] }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1], minHeight: 36, }}>
        {!quiet && <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: dot, marginRight: t.space[1] }} />}
        <T size="cap" tone="text2" numberOfLines={1} style={{ flex: 1 }}>{quiet ? marketWords(marketSession(serverNow(), beat)) : <><T size="cap" weight="600" style={ts?.tone === "red" ? { color: t.c.fail } : undefined}>{words}</T>{rest}</>}</T>
        {asOf ? <T size="cap" tone="text2">{asOf}</T> : null}
      </View>
    </Press>
  );
}
/** A halt or a safety problem in force: one slim red line under the header of every page; it opens the whole list. */
export function HaltBar({ items, f }: { items: string[]; f?: Frame }) {
  const t = useTheme(), [open, setOpen] = useState(false);
  return (
    <View accessibilityLiveRegion="assertive" style={{ paddingHorizontal: t.space[4], paddingTop: t.space[2] }}>
      <Press scale={0.98} onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={items.length > 1 ? `${items[0]}, and ${items.length - 1} more` : items[0]} style={{ minHeight: t.size.tap, justifyContent: "center" }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], minHeight: t.size.tap, paddingHorizontal: t.space[3], borderRadius: t.radius.input, backgroundColor: t.c.lossTint }}>
          <Icon d={TILE_ICON.warn} size={17} color={t.c.down} />
          <T size="sm" weight="600" numberOfLines={2} style={{ flex: 1, paddingVertical: t.space[1] }}>{items[0]}</T>
          {items.length > 1 && <T size="cap" weight="700" tone="text2">{`+${items.length - 1}`}</T>}
          <Icon d="chevron" size={16} color={t.c.down} />
        </View>
      </Press>
      <Sheet open={open} onClose={() => setOpen(false)} title="Limit or safety halt in force">
        {items.map((x) => <View key={x} style={{ flexDirection: "row", gap: t.space[2] }}><T>{"\u2022"}</T><T style={{ flex: 1 }}>{x}</T></View>)}
        <T tone="text2">{`${NAME} applies its limits by itself. ${f ? holdingsLine(f.facts.stops) : ""}`}</T>
        <Button kind="link" label="Safety: pause buying or sell everything" onPress={() => { setOpen(false); openPage("/safety"); }} />
      </Sheet>
    </View>
  );
}
