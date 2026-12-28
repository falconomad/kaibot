// The stock sheet (the web's BookSheet, DaySheet and ClosedSheet in pages/Positions.tsx): first what the owner looks for,
// the value and its result, the chart, the price bought at and now, when it sells; the rest under "More about the holding".
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { View } from "react-native";
import { type Book, type LiveMark, holdingView } from "@kaibot/shared/book";
import { type Experiment, findExperiment } from "@kaibot/shared/experiment";
import { experimentView } from "@kaibot/shared/experimentwords";
import { exitText, ruleName } from "@kaibot/shared/explain";
import { R, clock, dateEt, money, pct, px, shares, signedMoney } from "@kaibot/shared/fmt";
import { readingsAsOf, sellWhen } from "@kaibot/shared/multiday";
import { PRICE_SOURCE } from "@kaibot/shared/ownernotes";
import { OWN_EXITS_MORE, nearestSell, sellsLine } from "@kaibot/shared/holdings";
import { DAY_STOPS, type Open, holdingFacts, paidAndNow, pctOf, ruleAndPrices, stopWords, worthWords } from "@kaibot/shared/portfolioview";
import { RULE_WHAT } from "@kaibot/shared/rulewhat";
import { HOLDING_STOP } from "@kaibot/shared/stopfacts";
import { TONE_ICON } from "@kaibot/shared/toneicons";
import type { Trade } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { ListCard, ListRow } from "../ui/Cards";
import { KV } from "../ui/KV";
import { PriceChartBlock } from "../ui/PriceChart";
import { Change, FLASK, FactRow, FoldRow, PaidNow } from "../ui/StockParts";
import { Figure, T } from "../ui/Text";
import { Tick } from "../ui/Tick";
import { api } from "../webapi";
import { StockSummary } from "./StockSummary";

/** Closes the sheet, then goes: two pages never stand on top of each other. */
export type Go = (to: string) => void;
const Box = ({ children }: { children: ReactNode }) => { const t = useTheme(); return <View style={{ backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: 20, padding: t.space[4], gap: t.space[3] }}>{children}</View>; };

/** The experiment as a row that opens in place: its limits, and what it is. */
function ExperimentRow({ e }: { e: Experiment }) {
  const v = experimentView(e), more = [v.cap, v.stop].filter(Boolean).join(" · ");
  return <FoldRow icon={FLASK} tone="violet" title="Paper experiment" sub={v.text}><T size="sm">{v.tip}</T>{more ? <T size="sm" tone="text2">{more}</T> : null}</FoldRow>;
}
function Worth({ value, gain, base, from, label }: { value: number; gain: number | null; base: number; from?: string; label: string }) {
  return (
    <View><T size="cap" tone="text2">{label}</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 8, rowGap: 4 }}>
        <Tick value={value} from={from}><T size="xl" style={{ fontSize: 32, lineHeight: 39 }}>{money(value)}</T></Tick>
        {gain !== null && <Change v={gain} from={from}>{`${signedMoney(gain)} · ${pctOf(gain, base)}`}</Change>}</View></View>
  );
}

/** A multi-day holding. With `live` every figure is at the account's price now; without it, at the close mark. */
export function BookSheet({ o, b, exp, exits, prices, live, go }: { o: Extract<Open, { kind: "book" }>; b: Book; exp: Experiment | null; exits?: Record<string, string>; prices?: boolean; live: LiveMark | null; go: Go }) {
  const { p } = o, v = holdingView(p, b, live), stop = stopWords(p, v.stopBelowPct, exits, prices), more = holdingFacts(p, v), sells = sellWhen(p.sellWhen), asOf = readingsAsOf(sells), near = nearestSell(p.sellWhen), small = (x: string) => <T size="sm" tone="text2">{x}</T>;
  return (
    <>
      <Worth value={v.value} gain={v.gain} base={p.qty * p.avgCost} from={live ? "live" : "close"} label={worthWords(!!live, v.note)} />
      <Box>
        <PaidNow at={paidAndNow(p.avgCost, live ? v.price : p.mark)} paid={px(p.avgCost)} now={live ? px(v.price) : `${px(p.mark)}${p.priced ? "" : " (last known)"}`} nowLabel={live ? "Price now" : "At the close"} />
        <PriceChartBlock symbol={o.symbol} mark={p.opened ? { session: p.opened, price: p.avgCost } : null} />
      </Box>
      <ListCard>
        <FactRow icon={TONE_ICON.stocks} tone="violet" k="Shares">{shares(p.qty)}</FactRow>
        {live && v.day !== null && v.dayPct !== null && <FactRow icon="gauge" tone="blue" k="Today"><Tick end value={v.day}><Figure v={v.day} size="sm">{`${signedMoney(v.day)} · ${pct(v.dayPct)}`}</Figure></Tick></FactRow>}
        {/* a stop that is not in place is never folded away */}
        {!stop.folded && <ListRow icon="warn" tone={stop.bad ? "red" : "amber"} title={HOLDING_STOP} sub={<T size="cap" tone={stop.bad ? "down" : "text2"}>{stop.text}</T>} />}
        {(sells.length > 0 || prices) && <FoldRow icon="out" tone="amber" title="Sells when" sub={sellsLine(near, prices)}>
          {asOf && small(asOf)}
          {sells.map((r) => <View key={r.code} accessible style={{ flexDirection: "row", gap: 8 }}><T size="sm" tone={r.met ? "amber" : "text2"}>{"\u2022"}</T><T size="sm" tone={r.met ? "amber" : "text2"} style={{ flex: 1 }}>{r.met && <T size="sm" weight="600" tone="amber">{"Met: sells at the next close. "}</T>}{r.text}</T></View>)}
          {prices && <View accessible style={{ flexDirection: "row", gap: 8 }}><T size="sm" tone="text2">{"\u2022"}</T><T size="sm" tone="text2" style={{ flex: 1 }}>{OWN_EXITS_MORE}</T></View>}
        </FoldRow>}
        {exp && <ExperimentRow e={exp} />}
        <FoldRow icon="list" tone="blue" title="More about the holding" sub="Sector, weight, how it leaves">
          <View><KV first k="Held">{more.held}</KV><KV k="Weight">{more.weight}</KV><KV k="Sector">{more.sector}</KV>
            {stop.folded && <KV k={HOLDING_STOP}>{stop.text}</KV>}{more.dividends && <KV k="Dividends">{more.dividends}</KV>}</View>
          {RULE_WHAT[p.rule] && small(ruleAndPrices(p.rule, !!live))}{small(PRICE_SOURCE)}
        </FoldRow>
        <ListRow icon={TONE_ICON.doc} tone="cyan" title={`Orders for ${o.symbol}`} sub="Every buy and sell" label={`Orders for ${o.symbol}`} onPress={() => go(`/activity?symbol=${encodeURIComponent(o.symbol)}`)} />
      </ListCard>
      <StockSummary symbol={o.symbol} hideEmpty />
    </>
  );
}

/** A day position: where the price is between stop and target, what it costs if the stop is hit, the rule. */
export function DaySheet({ o, exps, go }: { o: Extract<Open, { kind: "day" }>; exps: Experiment[]; go: Go }) {
  const t = useTheme(), { p } = o, q = useQuery({ queryKey: ["trade", String(p.trade_id)], queryFn: () => api.trade(p.trade_id) }), rule = q.data?.trade.strategy, now = p.last ?? p.fill ?? p.stop;
  const at = Math.max(0, Math.min(1, (now - p.stop) / (p.target - p.stop || 1))), exp = rule ? findExperiment(rule, exps) : null;
  return (
    <>
      <Worth value={o.value} gain={o.gain} base={(p.fill ?? now) * p.qty} label={p.last === null ? "Worth at the price paid" : "Worth now"} />
      <Box><View accessible accessibilityRole="image" accessibilityLabel={`Price ${px(now)} between stop ${px(p.stop)} and target ${px(p.target)}`} style={{ gap: t.space[2] }}>
        <View style={{ height: 10, justifyContent: "center" }}>
          <View style={{ height: 6, borderRadius: 3, flexDirection: "row", overflow: "hidden" }}><View style={{ flex: 1, backgroundColor: t.c.lossTint }} /><View style={{ flex: 1, backgroundColor: t.c.surface2 }} /><View style={{ flex: 1, backgroundColor: t.c.gainTint }} /></View>
          <View style={{ position: "absolute", left: `${at * 100}%`, marginLeft: -5, width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.text }} />
        </View>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[2] }}><T size="cap" tone="text2">{`Stop ${px(p.stop)}`}</T><T size="cap" tone="text2">{`Now ${px(now)}`}</T><T size="cap" tone="text2">{`Target ${px(p.target)}`}</T></View>
      </View>
      <T size="sm" tone="text2">{DAY_STOPS}</T></Box>
      <ListCard>
        <FactRow icon={TONE_ICON.buy} tone="blue" k="Bought" sub={q.data ? `${dateEt(q.data.trade.entry_ts)} ${clock(q.data.trade.entry_ts)}` : undefined}>{px(p.fill)}</FactRow>
        <FactRow icon={TONE_ICON.stocks} tone="violet" k="Shares">{shares(p.qty)}</FactRow>
        {p.fill !== null && <FactRow icon="safety" tone="red" k="If it hits the stop"><T size="sm" weight="600" tone="down">{signedMoney((p.stop - p.fill) * p.qty)}</T></FactRow>}
        {rule && <ListRow icon="sliders" tone="cyan" title={ruleName(rule)} sub={RULE_WHAT[rule] ? `It ${RULE_WHAT[rule]}` : undefined} />}
        {exp && <ExperimentRow e={exp} />}
        <Details go={go} id={p.trade_id} />
      </ListCard>
      <StockSummary symbol={o.symbol} hideEmpty />
    </>
  );
}

export function ClosedSheet({ t: x, exp, go }: { t: Trade; exp: Experiment | null; go: Go }) {
  return (
    <>
      <View><T size="cap" tone="text2">Result</T><View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8 }}><Figure v={x.pnl_usd} size="xl" weight="700">{signedMoney(x.pnl_usd)}</Figure><T weight="600" tone="text2">{R(x.pnl_usd, x.risk_usd)}</T></View></View>
      <ListCard>
        <FactRow icon={TONE_ICON.buy} tone="blue" k="Bought" sub={`${dateEt(x.entry_ts)} ${clock(x.entry_ts)}`}>{px(x.entry_px)}</FactRow>
        <FactRow icon="out" tone="violet" k="Sold" sub={x.exit_ts ? `${dateEt(x.exit_ts)} ${clock(x.exit_ts)}` : undefined}>{x.exit_ts ? px(x.exit_px) : "still open"}</FactRow>
        <FactRow icon={TONE_ICON.stocks} tone="violet" k="Shares">{shares(x.qty)}</FactRow>
        <ListRow icon="clock" tone="amber" title="Why it closed" sub={exitText(x.exit_reason)} />
        {x.verdict && <FactRow icon="eye" tone="cyan" k="News check">{x.verdict}</FactRow>}
        {exp && <ExperimentRow e={exp} />}
        <Details go={go} id={x.id} />
      </ListCard>
      <StockSummary symbol={x.symbol} hideEmpty />
    </>
  );
}
const Details = ({ go, id }: { go: Go; id: number }) => <ListRow icon="trend" tone="blue" title="Full trade details" sub="The prices, the checks, the fills" label="Full trade details" onPress={() => go(`/positions/${id}`)} />;
