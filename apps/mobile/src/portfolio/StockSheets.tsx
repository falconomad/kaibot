// The stock sheet (the web's BookSheet, DaySheet and ClosedSheet in pages/Positions.tsx): first what the owner looks for,
// the value and its result, the chart, the price bought at and now, when it sells; the rest under "More about the holding".
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { View } from "react-native";
import { type Book, type LiveMark, holdingView } from "@kaibot/shared/book";
import { companyName } from "@kaibot/shared/companies";
import { type Experiment, experimentView, findExperiment } from "@kaibot/shared/experiment";
import { exitText, ruleName } from "@kaibot/shared/explain";
import { R, clock, dateEt, money, pct, px, shares, signedMoney } from "@kaibot/shared/fmt";
import { readingsAsOf, sellWhen } from "@kaibot/shared/multiday";
import { PRICE_SOURCE } from "@kaibot/shared/ownernotes";
import { DAY_STOPS, type Open, holdingFacts, pctOf, ruleAndPrices, stopWords } from "@kaibot/shared/portfolioview";
import { RULE_WHAT } from "@kaibot/shared/rulewhat";
import { HOLDING_STOP } from "@kaibot/shared/stopfacts";
import { TONE_ICON } from "@kaibot/shared/toneicons";
import type { Trade } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Accordion } from "../ui/Accordion";
import { Button } from "../ui/Button";
import { Fact, FillCard } from "../ui/Card";
import { ExpTag } from "../ui/Experiment";
import { KV } from "../ui/KV";
import { Pill } from "../ui/Pill";
import { PriceChartBlock } from "../ui/PriceChart";
import { Figure, T } from "../ui/Text";
import { Tick } from "../ui/Tick";
import { api } from "../webapi";
import { StockSummary } from "./StockSummary";

/** Closes the sheet, then goes: two pages never stand on top of each other. */
export type Go = (to: string) => void;
const Lead = ({ children }: { children: string }) => <T tone="text2">{children}</T>;
const Facts = ({ children }: { children: ReactNode }) => <FillCard tone="violet" style={{ padding: 0, gap: 0 }}>{children}</FillCard>;

export function ExperimentInfo({ e }: { e: Experiment }) {
  const v = experimentView(e), more = [v.cap, v.stop].filter(Boolean).join(" · ");
  return <View style={{ gap: 8 }}><ExpTag>{v.text}</ExpTag>{more ? <T size="sm" tone="text2">{more}</T> : null}</View>;
}
function BigFigure({ value, gain, base, from }: { value: number; gain: number | null; base: number; from?: string }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 8, rowGap: 4 }}>
      <Tick value={value} from={from}><T weight="700">{money(value)}</T></Tick>
      {gain !== null && <Tick value={gain} from={from}><Pill v={gain} size="md">{`${signedMoney(gain)} · ${pctOf(gain, base)}`}</Pill></Tick>}
    </View>
  );
}

/** A multi-day holding. With `live` every figure is at the account's price now; without it, at the close mark. */
export function BookSheet({ o, b, exp, exits, live, go }: { o: Extract<Open, { kind: "book" }>; b: Book; exp: Experiment | null; exits?: Record<string, string>; live: LiveMark | null; go: Go }) {
  const t = useTheme(), { p } = o, v = holdingView(p, b, live), stop = stopWords(p, v.stopBelowPct, exits), more = holdingFacts(p, v), sells = sellWhen(p.sellWhen), asOf = readingsAsOf(sells);
  return (
    <>
      <Lead>{`${companyName(o.symbol)} · ${shares(p.qty)} · ${ruleName(p.rule)}`}</Lead>
      <BigFigure value={v.value} gain={v.gain} base={p.qty * p.avgCost} from={live ? "live" : "close"} />
      {exp && <ExperimentInfo e={exp} />}
      <PriceChartBlock symbol={o.symbol} mark={p.opened ? { session: p.opened, label: "Bought", price: p.avgCost } : null} />
      <Facts>
        <Fact first tone="violet" d={TONE_ICON.stocks} k="Shares">{shares(p.qty)}</Fact>
        <Fact tone="violet" d={TONE_ICON.buy} k="Bought at">{`${px(p.avgCost)} a share`}</Fact>
        {live ? <Fact tone="violet" d={TONE_ICON.clock} k="Price now"><Tick end value={v.price}><T size="sm" weight="600">{px(v.price)}</T></Tick></Fact>
          : <Fact tone="violet" d={TONE_ICON.clock} k="Price at the close">{`${px(p.mark)}${p.priced ? "" : " (last known)"}`}</Fact>}
        {live && v.day !== null && v.dayPct !== null && <Fact tone="violet" d={TONE_ICON.gauge} k="Today"><Tick end value={v.day}><Figure v={v.day} size="sm">{`${signedMoney(v.day)} · ${pct(v.dayPct)}`}</Figure></Tick></Fact>}
        {!stop.folded && <Fact tone="violet" d={TONE_ICON.shield} k={HOLDING_STOP}><T size="sm" weight="600" tone={stop.bad ? "down" : "text"} style={{ textAlign: "right" }}>{stop.text}</T></Fact>}
      </Facts>
      {sells.length > 0 && (
        <View style={{ gap: t.space[2] }}>
          <T weight="600" accessibilityRole="header">Sells when</T>
          {asOf && <T size="sm" tone="text2">{asOf}</T>}
          {sells.map((r) => <View key={r.code} accessible style={{ flexDirection: "row", gap: t.space[2], paddingLeft: t.space[1] }}><T size="sm" tone={r.met ? "amber" : "text2"}>{"\u2022"}</T><T size="sm" tone={r.met ? "amber" : "text2"} style={{ flex: 1 }}>{r.met && <T size="sm" weight="600" tone="amber">{"Met: sells at the next close. "}</T>}{r.text}</T></View>)}
        </View>
      )}
      <Accordion title="More about the holding">
        <View>
          <KV first k="Held">{more.held}</KV><KV k="Weight">{more.weight}</KV><KV k="Sector">{more.sector}</KV>
          {stop.folded && <KV k={HOLDING_STOP}>{stop.text}</KV>}
          {more.dividends && <KV k="Dividends">{more.dividends}</KV>}
        </View>
        {RULE_WHAT[p.rule] && <T size="sm" tone="text2">{ruleAndPrices(p.rule, !!live)}</T>}
        <T size="sm" tone="text2">{PRICE_SOURCE}</T>
        <StockSummary symbol={o.symbol} hideEmpty />
      </Accordion>
      <Button full label={`Orders for ${o.symbol}`} onPress={() => go(`/activity?symbol=${encodeURIComponent(o.symbol)}`)} />
    </>
  );
}

/** A day position: where the price is between stop and target, what it costs if the stop is hit, the rule. */
export function DaySheet({ o, exps, go }: { o: Extract<Open, { kind: "day" }>; exps: Experiment[]; go: Go }) {
  const t = useTheme(), { p } = o, q = useQuery({ queryKey: ["trade", String(p.trade_id)], queryFn: () => api.trade(p.trade_id) }), rule = q.data?.trade.strategy, now = p.last ?? p.fill ?? p.stop;
  const at = Math.max(0, Math.min(1, (now - p.stop) / (p.target - p.stop || 1))), exp = rule ? findExperiment(rule, exps) : null;
  return (
    <>
      <Lead>{`${companyName(o.symbol)} · ${shares(p.qty)}`}</Lead>
      <BigFigure value={o.value} gain={o.gain} base={(p.fill ?? now) * p.qty} />
      <View accessible accessibilityRole="image" accessibilityLabel={`Price ${px(now)} between stop ${px(p.stop)} and target ${px(p.target)}`} style={{ gap: t.space[2] }}>
        <View style={{ height: 10, justifyContent: "center" }}>
          <View style={{ height: 6, borderRadius: 3, flexDirection: "row", overflow: "hidden" }}><View style={{ flex: 1, backgroundColor: t.c.lossTint }} /><View style={{ flex: 1, backgroundColor: t.c.surface2 }} /><View style={{ flex: 1, backgroundColor: t.c.gainTint }} /></View>
          <View style={{ position: "absolute", left: `${at * 100}%`, marginLeft: -5, width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.text }} />
        </View>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[2] }}><T size="cap" tone="text2">{`Stop ${px(p.stop)}`}</T><T size="cap" tone="text2">{`Now ${px(now)}`}</T><T size="cap" tone="text2">{`Target ${px(p.target)}`}</T></View>
      </View>
      {exp && <ExperimentInfo e={exp} />}
      <View>
        <KV first k="Bought">{`${q.data ? `${dateEt(q.data.trade.entry_ts)} ${clock(q.data.trade.entry_ts)} ` : ""}at ${px(p.fill)}`}</KV>
        {rule && <KV k="Rule">{ruleName(rule)}</KV>}
        {rule && RULE_WHAT[rule] && <KV k="Why">{`It ${RULE_WHAT[rule]}`}</KV>}
        {p.fill !== null && <KV k="If it hits the stop"><T size="sm" weight="500" tone="down">{signedMoney((p.stop - p.fill) * p.qty)}</T></KV>}
      </View>
      <T size="sm" tone="text2">{DAY_STOPS}</T>
      <StockSummary symbol={o.symbol} hideEmpty />
      <Button full label="Full trade details" onPress={() => go(`/positions/${p.trade_id}`)} />
    </>
  );
}

export function ClosedSheet({ t: x, exp, go }: { t: Trade; exp: Experiment | null; go: Go }) {
  return (
    <>
      <Lead>{`${companyName(x.symbol)} · ${shares(x.qty)} · ${ruleName(x.strategy)}`}</Lead>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8 }}><Figure v={x.pnl_usd} size="xl" weight="700">{signedMoney(x.pnl_usd)}</Figure><T weight="600" tone="text2">{R(x.pnl_usd, x.risk_usd)}</T></View>
      {exp && <ExperimentInfo e={exp} />}
      <Facts>
        <Fact first tone="violet" d={TONE_ICON.buy} k="In">{`${dateEt(x.entry_ts)} ${clock(x.entry_ts)} at ${px(x.entry_px)}`}</Fact>
        <Fact tone="violet" d={TONE_ICON.clock} k="Out">{x.exit_ts ? `${clock(x.exit_ts)} at ${px(x.exit_px)}` : "still open"}</Fact>
        <Fact tone="violet" d={TONE_ICON.warn} k="Why it closed">{exitText(x.exit_reason)}</Fact>
        {x.verdict && <Fact tone="violet" d={TONE_ICON.news} k="News check">{x.verdict}</Fact>}
      </Facts>
      <StockSummary symbol={x.symbol} hideEmpty />
      <Button full label="Full trade details" onPress={() => go(`/positions/${x.id}`)} />
    </>
  );
}
