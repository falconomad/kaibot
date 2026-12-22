// The trade page (the web's pages/TradeDetail.tsx): the result, its facts, the prices, the company, and four parts that
// open in place. `?tab=room` opens one of them. The words come from lib/tradeview.ts.
import { useQuery } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { companyName } from "@kaibot/shared/companies";
import { type Experiment, experimentView, experimentsOf, findExperiment, ruleBadge } from "@kaibot/shared/experiment";
import { STATUS_TAG, exitText, ruleName } from "@kaibot/shared/explain";
import { R, clock, money, px, signedMoney } from "@kaibot/shared/fmt";
import { STALE } from "@kaibot/shared/poll";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { RULE_WHAT } from "@kaibot/shared/rulewhat";
import { TONE_ICON, resultTone } from "@kaibot/shared/toneicons";
import { NO_ROOM, TRADE_NOT_FOUND, TRADE_TABS, type TradeTab, fillRows, gateRows, noFills, notRecorded, tradeWhen, whyRows } from "@kaibot/shared/tradeview";
import type { TradeDetail } from "@kaibot/shared/types";
import { StockSummary } from "../portfolio/StockSummary";
import { useFrame } from "../run";
import { type Tone, useTheme } from "../theme";
import { Accordion } from "../ui/Accordion";
import { Button } from "../ui/Button";
import { Card, Fact, FillCard } from "../ui/Card";
import { CompanyTile } from "../ui/CompanyTile";
import { ExpTag } from "../ui/Experiment";
import { KV } from "../ui/KV";
import { Pill, Tag } from "../ui/Pill";
import { Screen } from "../ui/Screen";
import { ErrorState, Loading } from "../ui/States";
import { Table } from "../ui/Table";
import { T } from "../ui/Text";
import { api } from "../webapi";
import { Ladder } from "./Ladder";
import { Transcript } from "./Transcript";

const TAB_ICON: Record<TradeTab, string> = { why: TONE_ICON.eye, gate: TONE_ICON.shield, room: TONE_ICON.news, fills: TONE_ICON.doc };

export function TradeScreen() {
  const { id, tab } = useLocalSearchParams<{ id: string; tab?: string }>();
  // a closed trade no longer changes: kept for minutes (the web's tradeQuery, the same key)
  const q = useQuery({ queryKey: ["trade", id], queryFn: () => api.trade(Number(id)), staleTime: (x) => ((x.state.data as TradeDetail | null | undefined)?.trade.exit_ts ? STALE.daily : STALE.default) });
  return (
    <Screen anchor="positions" back={{ label: "Portfolio", to: "/positions" }} onRefresh={() => q.refetch()} testID="trade">
      {q.isPending ? <Loading what="This trade" variant="detail" /> : q.isError ? <ErrorState what="This trade" error={q.error} retry={() => { void q.refetch(); }} />
        : !q.data ? <Card><T>{TRADE_NOT_FOUND}</T><Button kind="link" label="Portfolio" onPress={() => router.navigate("/positions")} /></Card> : <Trade d={q.data} tab={tab} />}
    </Screen>
  );
}

function Trade({ d, tab }: { d: TradeDetail; tab?: string }) {
  const t = useTheme(), x = d.trade, exp = findExperiment(x.strategy, experimentsOf(useFrame()?.ctx?.overview?.heartbeat)), paper = d.run.kind === "paper", rp = useRunProfile(paper ? d.run.id : null), lost = !!x.exit_ts && (x.pnl_usd ?? 0) < 0;
  const pf = rp.data !== undefined && paper ? runFacts(d.run, rp.data) : null, hue = pf ? t.profile(pf.kind) : null;
  return (
    <>
      <FillCard tone={resultTone(x.pnl_usd)}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[4] }}><CompanyTile symbol={x.symbol} size={40} />
          <View style={{ flex: 1 }}><T size="lg" weight="700" accessibilityRole="header">{companyName(x.symbol)}</T><T size="sm" tone="text2">{`${x.symbol} · ${ruleName(x.strategy)} · ${x.exit_ts ? "closed" : "open"}`}</T></View></View>
        <Pill v={x.pnl_usd} size="lg">{`${signedMoney(x.pnl_usd)} · ${R(x.pnl_usd, x.risk_usd)}`}</Pill>
        <T tone="text2">{tradeWhen(d)}</T>
      </FillCard>
      <FillCard tone="blue" accessibilityLabel="This trade" style={{ padding: 0, gap: 0 }}>
        <Fact first d={x.exit_ts ? TONE_ICON.warn : TONE_ICON.clock} tone={lost ? "red" : "blue"} k="Why it closed">{`${exitText(x.exit_reason)}${x.exit_ts ? ` · ${clock(x.exit_ts)}` : ""}`}</Fact>
        <Fact d={TONE_ICON.rule} k="Rule"><RuleName code={x.strategy} exp={exp} /></Fact>
        <Fact d={TONE_ICON.shield} k="Stop · target">{`${px(x.stop_px)} · ${px(x.target_px)}`}</Fact>
        <Fact d={TONE_ICON.gauge} k="Risk (1R)">{money(x.risk_usd)}</Fact>
        {pf && hue && <Fact d={TONE_ICON.profile} k="Profile"><View style={{ backgroundColor: hue.tint, borderRadius: t.radius.pill, paddingHorizontal: t.space[2], paddingVertical: 2 }}><T size="cap" weight="600" style={{ color: hue.hue }}>{pf.chip}</T></View></Fact>}
      </FillCard>
      <Card><Ladder t={x} /></Card>
      <StockSummary symbol={x.symbol} />
      {TRADE_TABS.map(([k, l]) => <Accordion key={k} testID={`trade-${k}`} tone="cyan" d={TAB_ICON[k]} title={l} open={tab === k}><Part id={k} d={d} /></Accordion>)}
    </>
  );
}
const STATUS_TONE: Record<string, Tone> = { retired: "amber", "gate-fail": "red" };
function RuleName({ code, exp }: { code: string; exp: Experiment | null }) {
  const b = ruleBadge(code, exp);
  return (
    <View style={{ alignItems: "flex-end", gap: 4 }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "flex-end", gap: 4 }}><T size="sm" weight="600">{ruleName(code)}</T>
        {b.exp ? <ExpTag>{experimentView(b.exp).text}</ExpTag> : b.st && b.text ? <Tag tone={STATUS_TONE[STATUS_TAG[b.st]] ?? "grey"}>{b.text}</Tag> : null}</View>
      {RULE_WHAT[code] && <T size="sm" tone="text2" style={{ textAlign: "right" }}>{`It ${RULE_WHAT[code]}`}</T>}
    </View>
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
