// The bodies of steps 2 to 11 (the web's profiles/builder/Steps.tsx). Every value goes through the same rows, ranges and
// refusals; a setting the engine does not read yet is drawn and closed.
import { View } from "react-native";
import { ICONS, MAX_SIGNALS, type Picked, SIGNALS, isBand, lines, ownRuleLive, picked, reshared, signalOf, toggled, withPicked } from "@kaibot/shared/profiles/builder/model";
import { STOP_KINDS, type StopKind, checkRows, many, potRows, stopAs, waitOptions } from "@kaibot/shared/profiles/builder/pictures";
import type { B } from "@kaibot/shared/profiles/builder/useBuilder";
import { ALWAYS, BAND_CHECKS, DAILY, SWINGS, jumpNote, resizeNote, trendExitWords } from "@kaibot/shared/profiles/builder/words";
import type { ProfileField } from "@kaibot/shared/profiles/custom/contract";
import { ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import { label, risk } from "@kaibot/shared/profiles/custom/model";
import { SOON } from "@kaibot/shared/profiles/custom/rowstate";
import { TEST_KEY, hasTest, sectorNote, testOn } from "@kaibot/shared/profiles/custom/usePastTest";
import { PastTestSwitch } from "../custom/parts";
import { Choices, ValueSlider } from "../custom/rows";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { Part } from "./Frame";
import { Cap, Card, Choice, Lined, Mark, PickCard, Rows, Segment, Soon, Switched, Words, field, isLive, signalHues } from "./Parts";
import { Band, Bars, CurvePic, MarketPic, PotRows, ProfitPic, StopPic } from "./Pics";

function Rule() { const t = useTheme(); return <View style={{ height: 1, backgroundColor: t.c.line }} />; }

export function SignalsStep({ b, add }: { b: B; add: () => void }) {
  const t = useTheme(), hues = signalHues(t), xs = picked(b.c.eff), own = ownRuleLive(b.caps), w = field(b, "own_weight"), put = (next: Picked[]) => b.c.setMany(withPicked(b.c.eff, next));
  return (
    <>
      <Card title="What makes a stock good?" sub="Every stock gets a score from these. The best scores are bought first. Bigger share, more say.">
        <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", gap: 2, height: 40, borderRadius: t.radius.input, overflow: "hidden" }}>{xs.map((x, i) => (
          <View key={x.id} style={{ flexGrow: x.share, flexBasis: 0, alignItems: "center", justifyContent: "center", backgroundColor: hues[i] }}><T size="sm" weight="600" numberOfLines={1} maxFontSizeMultiplier={1.1} style={{ color: t.c.bg }}>{x.share >= 9 ? `${x.share}%` : ""}</T></View>))}</View>
      </Card>
      <Card title="Your signals">
        <Lined pad={t.space[3]}>{xs.map((x, i) => { const s = signalOf(x.id); return (
          <View key={x.id} style={{ gap: t.space[2] }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><Mark d={s.icon} colour={hues[i]} /><View accessible style={{ flex: 1 }}><Words title={s.title} sub={s.sub} /></View>
              {xs.length > 1 && <Press accessibilityLabel={`Remove ${s.title}`} disabled={b.busy} onPress={() => put(toggled(xs, x.id))} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}><Icon d={ICONS.x} size={18} /></Press>}</View>
            {xs.length > 1 && w && <ValueSlider f={{ ...w, label: s.title, min: 1, max: 101 - xs.length } as ProfileField} name={s.title} value={x.share} disabled={b.busy || !own} colour={hues[i]} bad={() => {}} put={(n) => put(reshared(xs, i, n))} />}
          </View>); })}</Lined>
        <Button full disabled={!own || b.busy} icon={<Icon d={ICONS.plus} size={18} color={t.c.text} />} label={xs.length < MAX_SIGNALS ? "Add a signal" : "Change the signals"} onPress={add} />
        {!own && <Soon>{`More signals: ${SOON}.`}</Soon>}
      </Card>
      {!own && <Card><Rows b={b} keys={["rule"]} /></Card>}
      <Card title="How scores are added up">{xs.length > 1 || !own ? <Choice b={b} k="own_score" icons={{ place: ICONS.list, distance: ICONS.size }} /> : <T tone="text2">With one signal there is nothing to add up. Add a second one to choose.</T>}</Card>
    </>
  );
}

/** "Add a signal": up to three, tapped in or out. */
export function AddSignal({ b, done }: { b: B; done: () => void }) {
  const t = useTheme(), xs = picked(b.c.eff), full = xs.length >= MAX_SIGNALS;
  return (
    <>
      <T tone="text2" accessibilityLiveRegion="polite">{full ? "Three is the most. Take one out to add another." : `Pick up to ${MAX_SIGNALS}.`}</T>
      {(["Rising", "Price level", "Behaviour"] as const).map((p) => <Part key={p} name={p}><View style={{ gap: t.space[2] }}>{SIGNALS.filter((s) => s.part === p).map((s) => { const on = xs.some((x) => x.id === s.id); return (
        <PickCard key={s.id} role="checkbox" icon={s.icon} title={s.title} sub={s.sub} on={on} disabled={b.busy || (full && !on) || (on && xs.length === 1)} onPress={() => { buzz("tick"); b.c.setMany(withPicked(b.c.eff, toggled(xs, s.id))); }} />); })}</View></Part>)}
      <Button full primary label={`Use ${xs.length} signal${xs.length === 1 ? "" : "s"}`} onPress={done} />
    </>
  );
}

export function ChecksStep({ b }: { b: B }) {
  const eff = b.c.eff, avg = eff.check_average !== "none" && eff.check_average != null;
  if (isBand(eff)) return <Card title="No checks with this ranking"><T tone="text2">{BAND_CHECKS}</T></Card>;
  return (
    <>
      <Card title="What is left"><Bars rows={checkRows(eff, many(eff, b.lists))} foot={<Cap>Example numbers.</Cap>} /></Card>
      <Card title="How many must pass"><Segment b={b} k="checks_needed" />{!isLive(b, "checks_needed") && <Soon />}</Card>
      <Card title="Basics"><Rows b={b} keys={["check_price_min", "check_traded_min", "check_jump_max"]} />{jumpNote(eff) && <Cap>{jumpNote(eff)!}</Cap>}</Card>
      <Card title="Trend">
        <Switched b={b} k="check_average" on={avg} onChange={(x) => b.c.set("check_average", x ? "200" : "none")}><Segment b={b} k="check_average" name="Average length" /></Switched><Rule />
        <Rows b={b} keys={["check_near_high", "check_rsi_max", "check_rise_6m"]} />
      </Card>
    </>
  );
}

export function MarketStep({ b }: { b: B }) {
  const t = useTheme(), eff = b.c.eff, on = eff.market_filter !== false, any = on || eff.market_fall_pct != null, mf = field(b, "market_filter"), waits = isLive(b, "market_wait_days");
  return (
    <>
      <Card title="The whole market first" sub="Most stocks fall when the market falls. Made-up line."><MarketPic on={any} does={`${lines(b.caps, eff, b.lists).market.long}.`} /></Card>
      <Card title="When is the market weak?">
        <Switched b={b} k="market_filter" on={on} name="Below its average" sub="The S&P 500 fund (SPY) closes under its own average." risk={mf ? risk(mf) : undefined} onChange={(x) => b.c.set("market_filter", x)}><Segment b={b} k="market_avg_days" />{!isLive(b, "market_avg_days") && <Soon>{`Other lengths: ${SOON}.`}</Soon>}</Switched><Rule />
        <Rows b={b} keys={["market_fall_pct"]} /><Rule />
        <View style={{ gap: t.space[2] }}><View style={{ flexDirection: "row" }}><Words title="Wait to be sure" sub="It must stay weak this many days before anything happens." soon={!waits} off={!waits} /></View><Segment b={b} k="market_wait_days" name="Days to wait" values={waitOptions(eff)} /></View>
      </Card>
      <Card title="Then do this">{any || !isLive(b, "market_action") ? <Choice b={b} k="market_action" icons={{ stop_buying: ICONS.minus, hold_half: ICONS.half, sell_all: ICONS.sell }} /> : <T tone="text2">Nothing counts as weak now, so it always buys.</T>}</Card>
      <Card><Rows b={b} keys={["market_come_back"]} /></Card>
    </>
  );
}

export function BuyingStep({ b }: { b: B }) {
  const s = b.c.eff.schedule, days = isLive(b, "trade_day");
  return (
    <>
      <Card title="Every stock, best to worst"><Band eff={b.c.eff} of={many(b.c.eff, b.lists)} /><Rows b={b} keys={["enter_top_pct", "new_names_max"]} /></Card>
      <Card title="When it decides"><Rows b={b} keys={["schedule", ...(!days || s === "weekly" || s === "two_weeks" ? ["trade_day"] : [])]} /></Card>
      <Card><Rows b={b} keys={["rebuy_wait_days"]} /></Card>
    </>
  );
}

export function SizeStep({ b }: { b: B }) {
  const eff = b.c.eff;
  return (
    <>
      <Card title="Your pot, at most"><Bars rows={potRows(eff)} /></Card>
      <Card><Rows b={b} keys={["level"]} /></Card>
      <Card title="How much of each stock"><Rows b={b} keys={["max_names"]} /><Choice b={b} k="size_by" icons={{ same: ICONS.grid, swings: ICONS.calm, score: ICONS.trend }} />{(eff.size_by ?? "swings") === "swings" && <><Rule /><Rows b={b} keys={["atr_risk_pct"]} /></>}</Card>
      <Card title="As prices move"><Rows b={b} keys={["resize_off_pct"]} />{resizeNote(eff) && <Cap>{resizeNote(eff)!}</Cap>}</Card>
      <Card title="Upper limits"><Rows b={b} keys={["max_exposure_pct", "max_name_pct", "max_sector_pct", "min_cash_pct"]} /></Card>
      <Card title="Risk of one buy"><Rows b={b} keys={["max_traded_pct", "max_gap_loss_pct"]} /></Card>
    </>
  );
}

export function StopStep({ b }: { b: B }) {
  const t = useTheme(), eff = b.c.eff, swings = eff.stop_swings != null, on = eff.stop_loss_pct != null || swings, put = (kind: StopKind | null) => b.c.setMany(stopAs(b.caps, eff, kind)), f = field(b, swings ? "stop_swings" : "stop_loss_pct");
  return (
    <>
      <Card title="How it protects each stock" sub="Made-up prices. The dot is where it is sold."><StopPic eff={eff} /></Card>
      <Card><Switched b={b} k="stop_loss_pct" on={on} onChange={(x) => put(x ? "fixed" : null)}>
        <Choices name="Kind of stop" value={swings ? "swings" : "fixed"} disabled={b.busy || !isLive(b, "stop_swings")} pick={(v) => put(v as StopKind)} options={STOP_KINDS.map((k) => ({ v: k.value, label: k.label }))} />
        {f && <ValueSlider key={f.key} f={f} value={Number(eff[f.key])} disabled={b.busy} error={b.ctx.errors[f.key]} colour={t.c.loss} bad={(x) => b.ctx.invalid(f.key, x)} put={(n) => b.c.set(f.key, n)} />}
        <Cap>{swings ? SWINGS.on : SWINGS.off}</Cap>
      </Switched></Card>
      <Card><Rows b={b} keys={["break_even_pct"]} /></Card>
      <Card><Rows b={b} keys={["trailing_stop_pct"]} /></Card>
      <Card><Rows b={b} keys={["stop_sell_part"]} /></Card>
      <Card><View style={{ flexDirection: "row", gap: t.space[3] }}><Icon d={ICONS.clock} size={20} /><View style={{ flex: 1 }}><Cap>{DAILY}</Cap></View></View></Card>
    </>
  );
}

export function ProfitStep({ b }: { b: B }) {
  const eff = b.c.eff, tf = field(b, "trend_exit");
  return (
    <>
      <Card title="How it takes a gain" sub="Made-up prices. The dot is where it sells."><ProfitPic eff={eff} /></Card>
      <Card><Rows b={b} keys={["take_profit_pct", ...(eff.take_profit_pct != null || !isLive(b, "profit_sell_part") ? ["profit_sell_part"] : [])]} /></Card>
      <Card title="By time"><Rows b={b} keys={["min_hold_days", "max_hold_days"]} /></Card>
      <Card title="When the rule no longer likes it"><Rows b={b} keys={["exit_top_pct"]} /><Rule />
        <Switched b={b} k="trend_exit" on={eff.trend_exit !== false} sub={trendExitWords(eff)} risk={tf ? risk(tf) : undefined} onChange={(x) => b.c.set("trend_exit", x)}><Segment b={b} k="trend_exit_days" />{!isLive(b, "trend_exit_days") && <Soon>{`Other lengths: ${SOON}.`}</Soon>}</Switched></Card>
    </>
  );
}

export function LossStep({ b }: { b: B }) {
  return (
    <>
      <Card title="With a $100,000 pot"><PotRows eff={b.c.eff} /></Card>
      <Card title="The whole pot loses"><Rows b={b} keys={["daily_loss_pct", "week_loss_pct", "month_loss_pct"]} /></Card>
      <Card><Rows b={b} keys={["run_end_pct"]} /></Card>
      <Card><Rows b={b} keys={["losing_sales_max"]} /></Card>
      <Card><Rows b={b} keys={["orders_max", "pass_cap"]} /></Card>
    </>
  );
}

export function NetsStep({ b }: { b: B }) {
  const t = useTheme();
  return (
    <>
      <T size="sm" tone="text2">All start on. You can switch each one off, on paper only.</T>
      <Card><Rows b={b} keys={["net_watchdog", "net_deadman", "net_auto_halts", "preopen_review"]} /></Card>
      {b.c.offFields.length > 0 && <NetsOffCard b={b} />}
      <Card title="Always on" sub="No rule can switch these off."><Lined>{ALWAYS.map((a) => <View key={a} accessible style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.tap }}><Icon d={ICONS.lock} size={18} color={t.c.gain} /><T size="sm" style={{ flex: 1 }}>{a}</T></View>)}</Lined></Card>
    </>
  );
}
export function NetsOffCard({ b }: { b: B }) {
  const t = useTheme();
  return <Card warn title={`Safety nets off: ${b.c.offFields.length}`}>{b.c.offFields.map((f) => <View key={f.key} accessible style={{ flexDirection: "row", gap: t.space[3] }}><Icon d={ICON.shieldoff} size={20} color={t.c.warnText} /><Words title={label(f)} sub={risk(f)} /></View>)}</Card>;
}

export function TestStep({ b }: { b: B }) {
  const on = testOn(b.caps, b.c.eff), has = hasTest(b.caps), sectors = on ? sectorNote(b.c.eff) : null;
  return (
    <>
      <Card title="What you get back" sub="Made-up lines. The test shows the growth a year beside the S&P 500 fund."><CurvePic /></Card>
      {(has || on) && <Card>{has && <PastTestSwitch on={on} busy={b.busy} onChange={(v) => b.c.set(TEST_KEY, v)} />}{on && <><Rule /><Rows b={b} keys={["test_years", "test_pot"]} />{sectors && <T size="sm" tone="text2">{sectors}</T>}</>}</Card>}
      {on && <Card><Rows b={b} keys={["test_nearby"]} /></Card>}
      {on && <Card title="Trading costs in the test"><Choice b={b} k="test_costs" icons={{ low: ICONS.minus, normal: ICONS.size, high: ICONS.plus }} /></Card>}
    </>
  );
}
