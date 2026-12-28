// The trade page (the web's pages/TradeDetail.tsx): the result, its facts, the prices, the company, and four parts that
// open in place. `?tab=room` opens one of them. The words come from lib/tradeview.ts.
import { openPage } from "@/openPage";
import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { type Experiment, findExperiment, ruleBadge, runExperiments } from "@kaibot/shared/experiment";
import { experimentView } from "@kaibot/shared/experimentwords";
import { STATUS_TAG, exitText, ruleName } from "@kaibot/shared/explain";
import { R, money, signedMoney } from "@kaibot/shared/fmt";
import { STALE } from "@kaibot/shared/poll";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { RULE_WHAT } from "@kaibot/shared/rulewhat";
import { stockName } from "@kaibot/shared/portfolioview";
import { KIND_ICON } from "@kaibot/shared/profiles/colour";
import { TONE_ICON } from "@kaibot/shared/toneicons";
import { NO_ROOM, TRADE_NOT_FOUND, TRADE_TABS, type TradeTab, fillRows, gateRows, noFills, notRecorded, nyTimes, partLine, sentence, tradeFacts, tradeWhen, whyRows } from "@kaibot/shared/tradeview";
import type { TradeDetail } from "@kaibot/shared/types";
import { StockSummary } from "../portfolio/StockSummary";
import { useFrame } from "../run";
import { type Tone, useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { FactStrip, ListCard, ListLoading, ListRow, SectionHead } from "../ui/Cards";
import { CompanyTile } from "../ui/CompanyTile";
import { ExpTag } from "../ui/Experiment";
import { KV } from "../ui/KV";
import { FactRow, FoldRow } from "../ui/StockParts";
import { Tag } from "../ui/Pill";
import { Screen } from "../ui/Screen";
import { ErrorState } from "../ui/States";
import { Table } from "../ui/Table";
import { Figure, T } from "../ui/Text";
import { api } from "../webapi";
import { Ladder } from "./Ladder";
import { Transcript } from "./Transcript";

const TAB_LOOK: Record<TradeTab, [icon: string, tone: Tone]> = { why: ["eye", "cyan"], gate: ["safety", "green"], room: ["book", "violet"], fills: [TONE_ICON.doc, "blue"] };

export function TradeScreen() {
  const { id, tab } = useLocalSearchParams<{ id: string; tab?: string }>();
  // a closed trade no longer changes: kept for minutes (the web's tradeQuery, the same key)
  const q = useQuery({ queryKey: ["trade", id], queryFn: () => api.trade(Number(id)), staleTime: (x) => ((x.state.data as TradeDetail | null | undefined)?.trade.exit_ts ? STALE.daily : STALE.default) });
  return (
    <Screen anchor="positions" back={{ label: "Portfolio", to: "/positions" }} onRefresh={() => q.refetch()} testID="trade">
      {q.isPending ? <ListLoading rows={5} label="Loading This trade" /> : q.isError ? <ErrorState what="This trade" error={q.error} retry={() => { void q.refetch(); }} />
        : !q.data ? <Card><T>{TRADE_NOT_FOUND}</T><Button kind="link" label="Portfolio" onPress={() => openPage("/positions")} /></Card> : <Trade d={q.data} tab={tab} />}
    </Screen>
  );
}

function Trade({ d, tab }: { d: TradeDetail; tab?: string }) {
  const t = useTheme(), x = d.trade, exp = findExperiment(x.strategy, runExperiments(d.run, useFrame()?.ctx?.overview?.heartbeat)), paper = d.run.kind === "paper", rp = useRunProfile(paper ? d.run.id : null);
  const pf = rp.data !== undefined && paper ? runFacts(d.run, rp.data) : null, hue = pf ? t.profile(pf.kind) : null;
  return (
    <>
      <View style={{ backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: 20, overflow: "hidden" }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], padding: t.space[4] }}><CompanyTile symbol={x.symbol} size={44} />
          <View style={{ flex: 1, minWidth: 0 }}><T size="lg" weight="600" accessibilityRole="header">{stockName(x.symbol)}</T><T size="sm" tone="text2">{`${x.symbol} · ${ruleName(x.strategy)} · ${x.exit_ts ? "closed" : "open"}`}</T><T size="cap" tone="text2">{tradeWhen(d)}</T></View>
          <View style={{ alignItems: "flex-end" }}><Figure v={x.pnl_usd} size="lg">{signedMoney(x.pnl_usd)}</Figure><T size="cap" tone="text2">{R(x.pnl_usd, x.risk_usd)}</T></View></View>
        <FactStrip facts={tradeFacts(x)} />
      </View>
      <View style={{ backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: 20, padding: t.space[4] }}><Ladder t={x} /></View>
      <SectionHead>The trade</SectionHead>
      <ListCard>
        <ListRow icon="clock" tone="amber" title="Why it closed" sub={`${sentence(exitText(x.exit_reason))} ${nyTimes(x)}`} />
        <ListRow icon="sliders" tone="cyan" title={<RuleName code={x.strategy} exp={exp} />} sub={RULE_WHAT[x.strategy] ? `It ${RULE_WHAT[x.strategy]}` : undefined} />
        <FactRow icon="gauge" tone="red" k="Risk (1R)">{money(x.risk_usd)}</FactRow>
        {pf && hue ? <ListRow icon={KIND_ICON[pf.kind]} tone="blue" title="Profile" label={`Profile: ${pf.chip}`} end={<View style={{ backgroundColor: hue.tint, borderRadius: t.radius.pill, paddingHorizontal: t.space[2], paddingVertical: 2 }}><T size="cap" weight="600" style={{ color: hue.hue }}>{pf.chip}</T></View>} /> : null}
      </ListCard>
      <SectionHead>How it was decided</SectionHead>
      <ListCard>{TRADE_TABS.map(([k, l]) => <FoldRow key={k} testID={`trade-${k}`} icon={TAB_LOOK[k][0]} tone={TAB_LOOK[k][1]} title={l} sub={partLine(k, d)} open={tab === k}><Part id={k} d={d} /></FoldRow>)}</ListCard>
      <StockSummary symbol={x.symbol} />
    </>
  );
}
const STATUS_TONE: Record<string, Tone> = { retired: "amber", "gate-fail": "red" };
function RuleName({ code, exp }: { code: string; exp: Experiment | null }) {
  const b = ruleBadge(code, exp);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6 }}><T size="sm" weight="600">{ruleName(code)}</T>
      {b.exp ? <ExpTag>{experimentView(b.exp).text}</ExpTag> : b.st && b.text ? <Tag tone={STATUS_TONE[STATUS_TAG[b.st]] ?? "grey"}>{b.text}</Tag> : null}</View>
  );
}
const TICK_TONE = { pass: "up", warn: "amber", fail: "fail" } as const;
function Part({ id, d }: { id: TradeTab; d: TradeDetail }) {
  const x = d.trade, replay = d.run.kind === "replay", none = (s: string) => <T tone="text2">{s}</T>;
  if (id === "why") { const w = whyRows(x, replay); return <><View>{w.rows.map(([k, v], i) => <KV key={k} first={!i} k={k}>{v}</KV>)}</View>{w.none && none(w.none)}{w.replay && <T size="cap" tone="text2">{w.replay}</T>}</>; }
  if (id === "gate") {
    const g = gateRows(d);
    if (!g) return none(notRecorded("The record of the checks", replay));
    return <><T size="sm" tone="text2">{g.lead}</T><Table label="Checks before the order" head={["Check", "Result", "Actual", "Limit"]} widths={[1.7, 1, 1, 1]} left={2} rows={g.rows.map((r) => [r.name, r.text, r.actual, r.limit])} tones={(n, i) => (i === 1 ? TICK_TONE[g.rows[n].state] : undefined)} /></>;
  }
  if (id === "room") return !d.room ? none(replay ? notRecorded("The news check", true) : NO_ROOM) : <Transcript s={d.room} trade={{ id: x.id, qty: x.qty, pnl_usd: x.pnl_usd, risk_usd: x.risk_usd, exit_reason: x.exit_reason, exit_ts: x.exit_ts }} />;
  if (!d.fills.length) return none(noFills(replay));
  return <Table label="Fills and costs" min={420} left={2} widths={[1, 0.8, 0.8, 1.2, 1.6, 0.9]} head={["Time", "Side", "Qty", "Broker", `${NAME}'s estimate`, "Fees"]} rows={fillRows(d).map((f) => [f.time, f.side, f.qty, f.venue, f.shadow, f.fees])} />;
}
