// The bodies of steps 2 to 11 (approved designs, 23 Dec 2026). Every value goes through the same rows, ranges and refusals as
// before (custom/controls.tsx, model.ts); a setting the engine does not read yet is drawn and closed.
import { RadioGroup } from "../../components/ConfigControls";
import { NAME } from "../../brand/brand";
import { money } from "../../lib/fmt";
import type { ProfileField } from "../custom/contract";
import { SOON } from "../custom/controls";
import { Icon, ICON } from "../custom/icons";
import { Slider } from "../custom/inputs";
import { PastTestSwitch, TEST_KEY, hasTest, testOn } from "../custom/PastTest";
import { label, onValue, levelOf, risk } from "../custom/model";
import { count, fromSettings } from "../custom/universe";
import { CHECKS, ICONS, MAX_SIGNALS, SIGNALS, checkOn, lines, ownRuleLive, picked, reshared, signalOf, toggled, withPicked, type Picked } from "./model";
import { Card, Choice, Mark, Rows, Segment, Switched, Tick, field, isLive, type B } from "./Parts";
import { Band, Bars, CurvePic, MarketPic, ProfitPic, StopPic, potRows } from "./Pics";

const HUES = ["s1", "s2", "s3"];
/** The stocks the rule may buy from; a list whose size is not known yet counts as the S&P 500's 500 in the examples. */
const many = (b: B) => count(fromSettings(b.c.eff), b.lists) || 500;

export function SignalsStep({ b, add }: { b: B; add: () => void }) {
  const xs = picked(b.c.eff), own = ownRuleLive(b.caps), w = field(b, "own_weight");
  const put = (next: Picked[]) => b.c.setMany(withPicked(b.c.eff, next));
  return (
    <>
      <Card title="What makes a stock good?" sub="Every stock gets a score from these. The best scores are bought first. Bigger share, more say.">
        <div className="bld-shares" aria-hidden="true">{xs.map((x, i) => <span key={x.id} className={HUES[i]} style={{ flexGrow: x.share }}><b className="num">{x.share}%</b></span>)}</div>
      </Card>
      <div className="bld-cols">
        <div><Card title="Your signals">
          <ul className="bld-sigs">{xs.map((x, i) => { const s = signalOf(x.id); return (
            <li key={x.id} className={HUES[i]}>
              <div className="bld-line"><Mark d={s.icon} /><span className="bld-words"><b id={`sig-${x.id}`}>{s.title}</b><span className="muted">{s.sub}</span></span>
                {xs.length > 1 && <button type="button" className="bld-x" aria-label={`Remove ${s.title}`} disabled={b.busy} onClick={() => put(toggled(xs, x.id))}><Icon d={ICONS.x} size={18} /></button>}</div>
              {xs.length > 1 && w && <Slider f={{ ...w, label: s.title, min: 1, max: 101 - xs.length } as ProfileField} value={x.share} disabled={b.busy || !own} labelId={`sig-${x.id}`} onBad={() => {}} onValue={(n) => put(reshared(xs, i, n))} />}
            </li>); })}</ul>
          <button type="button" disabled={!own || b.busy} onClick={add}><Icon d={ICONS.plus} size={18} /> {xs.length < MAX_SIGNALS ? "Add a signal" : "Change the signals"}</button>
          {!own && <p className="cp-soon">More signals: {SOON}.</p>}
        </Card>
        {!own && <Card><Rows b={b} keys={["rule"]} /></Card>}</div>
        <div><Card title="How scores are added up">{xs.length > 1 || !own ? <Choice b={b} k="own_score" icons={{ place: ICONS.list, distance: ICONS.size }} /> : <p className="muted">With one signal there is nothing to add up. Add a second one to choose.</p>}</Card>
          {b.editing && own && <p className="muted bld-cap">A run that holds stocks keeps the signals that bought them. After a change here it buys nothing more: start a new run to use the new ones.</p>}</div>
      </div>
    </>
  );
}

/** "Add a signal": up to three, tapped in or out. */
export function AddSignal({ b, done }: { b: B; done: () => void }) {
  const xs = picked(b.c.eff), full = xs.length >= MAX_SIGNALS;
  const part = (p: string) => (
    <div className="bld-part"><h2>{p}</h2><div className="bld-picks" role="group" aria-label={p}>{SIGNALS.filter((s) => s.part === p).map((s) => { const on = xs.some((x) => x.id === s.id); return (
      <button key={s.id} type="button" className="bld-pick" aria-pressed={on} aria-label={`${s.title}. ${s.sub}`} disabled={b.busy || (full && !on) || (on && xs.length === 1)} onClick={() => b.c.setMany(withPicked(b.c.eff, toggled(xs, s.id)))}>
        <Mark d={s.icon} /><span className="bld-words"><b>{s.title}</b><span className="muted">{s.sub}</span></span>{on && <Tick />}</button>); })}</div></div>);
  return (
    <>
      <p className="muted" role="status">{full ? "Three is the most. Take one out to add another." : `Pick up to ${MAX_SIGNALS}.`}</p>
      <div className="bld-cols"><div>{part("Rising")}<button type="button" className="primary bld-wideonly" onClick={done}>Use {xs.length} signal{xs.length === 1 ? "" : "s"}</button></div><div>{part("Price level")}{part("Behaviour")}</div></div>
      <button type="button" className="primary bld-phoneonly" onClick={done}>Use {xs.length} signal{xs.length === 1 ? "" : "s"}</button>
    </>
  );
}

/** A made-up share of stocks that pass each check, only for the example bars. */
const PASS: Record<string, number> = { check_price_min: 0.98, check_traded_min: 0.94, check_jump_max: 0.96, check_average: 0.72, check_near_high: 0.86, check_rsi_max: 0.95, check_rise_6m: 0.68 };
export function ChecksStep({ b }: { b: B }) {
  const eff = b.c.eff, of = many(b), on = CHECKS.filter((k) => checkOn(eff, k)), one = on.reduce((p, k) => p * PASS[k], 1);
  const pass = eff.checks_needed === "all" ? one : Math.min(1, one * (eff.checks_needed === "any_3" ? 1.6 : 1.25)), left = Math.round(of * pass), buy = Math.round((left * Number(eff.enter_top_pct ?? 20)) / 100);
  const avg = eff.check_average !== "none" && eff.check_average != null;
  return (
    <div className="bld-cols">
      <div>
        <Card title="What is left"><Bars rows={[{ name: "In your stocks", value: String(of), share: 100, tone: "h" }, { name: "Pass the checks", value: String(left), share: (left / of) * 100, tone: "h" }, { name: "Good enough to buy", value: String(buy), share: (buy / of) * 100, tone: "h" }]} foot={<p className="muted bld-cap">Example numbers.</p>} /></Card>
        <Card title="How many must pass"><Segment b={b} k="checks_needed" />{!isLive(b, "checks_needed") && <p className="cp-soon">{SOON}</p>}</Card>
        <Card title="Basics"><Rows b={b} keys={["check_price_min", "check_traded_min", "check_jump_max"]} /></Card>
      </div>
      <div><Card title="Trend">
        <Switched b={b} k="check_average" on={avg} onChange={(x) => b.c.set("check_average", x ? "200" : "none")}><Segment b={b} k="check_average" name="Average length" /></Switched>
        <Rows b={b} keys={["check_near_high", "check_rsi_max", "check_rise_6m"]} />
      </Card></div>
    </div>
  );
}

export function MarketStep({ b }: { b: B }) {
  const eff = b.c.eff, on = eff.market_filter !== false, any = on || eff.market_fall_pct != null, l = lines(b.caps, eff, b.lists).market, wait = Number(eff.market_wait_days) || 1, mf = field(b, "market_filter");
  const act = isLive(b, "market_action");
  return (
    <>
      <Card title="The whole market first" sub="Most stocks fall when the market falls. Made-up line."><MarketPic on={any} does={`${l.long}.`} /></Card>
      <div className="bld-cols">
        <div><Card title="When is the market weak?">
          <Switched b={b} k="market_filter" on={on} name="Below its average" sub="The S&P 500 fund (SPY) closes under its own average." risk={mf ? risk(mf) : undefined} onChange={(x) => b.c.set("market_filter", x)}><Segment b={b} k="market_avg_days" />{!isLive(b, "market_avg_days") && <p className="cp-soon">Other lengths: {SOON}.</p>}</Switched>
          <Rows b={b} keys={["market_fall_pct"]} />
          <div className={`cp-row${isLive(b, "market_wait_days") ? "" : " is-soon"}`}><span className="cp-row-name"><b>Wait to be sure</b><span className="muted cp-sent">It must stay weak this many days before anything happens.{!isLive(b, "market_wait_days") && <> <span className="cp-soon">{SOON}</span></>}</span></span>
            <Segment b={b} k="market_wait_days" name="Days to wait" values={[...new Set([1, 3, 5, wait])].sort((x, y) => x - y).map((n) => ({ value: n, label: `${n} day${n === 1 ? "" : "s"}` }))} /></div>
        </Card></div>
        <div><Card title="Then do this">{any || !act ? <Choice b={b} k="market_action" icons={{ stop_buying: ICONS.minus, hold_half: ICONS.half, sell_all: ICONS.sell }} /> : <p className="muted">Nothing counts as weak now, so it always buys.</p>}</Card>
          <Card><Rows b={b} keys={["market_come_back"]} /></Card></div>
      </div>
    </>
  );
}

export function BuyingStep({ b }: { b: B }) {
  const s = b.c.eff.schedule, days = isLive(b, "trade_day");
  return (
    <div className="bld-cols">
      <div><Card title="Every stock, best to worst"><Band eff={b.c.eff} of={many(b)} /><Rows b={b} keys={["enter_top_pct", "new_names_max"]} /></Card></div>
      <div><Card title="When it decides"><Rows b={b} keys={["schedule"]} />{(!days || s === "weekly" || s === "two_weeks") && <Rows b={b} keys={["trade_day"]} />}</Card>
        <Card><Rows b={b} keys={["rebuy_wait_days"]} /></Card></div>
    </div>
  );
}

export function SizeStep({ b }: { b: B }) {
  const eff = b.c.eff;
  return (
    <>
      <Card title="Your pot, at most"><Bars rows={potRows(eff)} /></Card>
      <div className="bld-cols">
        <div><Card title="How much of each stock"><Rows b={b} keys={["max_names"]} /><Choice b={b} k="size_by" icons={{ same: ICONS.grid, swings: ICONS.calm, score: ICONS.trend }} />{(eff.size_by ?? "swings") === "swings" && <Rows b={b} keys={["atr_risk_pct"]} />}</Card>
          <Card title="As prices move"><Rows b={b} keys={["resize_off_pct"]} /></Card></div>
        <div><Card title="Upper limits"><Rows b={b} keys={["max_exposure_pct", "max_name_pct", "max_sector_pct", "min_cash_pct", "spare_in_spy"]} /></Card>
          <Card title="Risk of one buy"><Rows b={b} keys={["max_traded_pct", "max_gap_loss_pct"]} /></Card></div>
      </div>
    </>
  );
}

const DAILY = "Checked every trading day on the closing price, sold near the next close. After a sudden drop the loss can be bigger than the number you set.";
const KINDS = [{ value: "fixed", label: "A fixed %" }, { value: "swings", label: "By its own swings" }];
export function StopStep({ b }: { b: B }) {
  const eff = b.c.eff, swings = eff.stop_swings != null, on = eff.stop_loss_pct != null || swings, lv = levelOf(eff);
  const put = (kind: "fixed" | "swings" | null) => { const a = field(b, "stop_loss_pct")!, s = field(b, "stop_swings")!; b.c.setMany({ stop_loss_pct: kind === "fixed" ? (eff.stop_loss_pct ?? onValue(a, lv)) : null, stop_swings: kind === "swings" ? (eff.stop_swings ?? onValue(s, lv)) : null }); };
  const cur = swings ? "swings" : "fixed", f = field(b, swings ? "stop_swings" : "stop_loss_pct");
  return (
    <>
      <Card title="How it protects each stock" sub="Made-up prices. The dot is where it is sold."><StopPic eff={eff} /></Card>
      <div className="bld-cols">
        <div><Card><Switched b={b} k="stop_loss_pct" on={on} onChange={(x) => put(x ? "fixed" : null)}>
          <RadioGroup<string> label="Kind of stop" className="seg cp-seg" value={cur} onChange={(v) => put(v as "fixed" | "swings")} options={KINDS.map((k) => ({ ...k, disabled: b.busy || !isLive(b, "stop_swings") }))} />
          {f && <><span className="sr-only" id="bld-stop-l">{label(f)}</span><Slider f={f} value={Number(eff[f.key])} disabled={b.busy} labelId="bld-stop-l" error={b.ctx.errors[f.key]} onBad={(x) => b.ctx.invalid(f.key, x)} onValue={(n) => b.c.set(f.key, n)} /></>}
          <p className="muted bld-cap">{swings ? "In normal days' moves of that stock: a jumpy one gets more room, a calm one less." : "“By its own swings” gives a jumpy stock more room and a calm one less."}</p>
        </Switched></Card>
        <Card><Rows b={b} keys={["break_even_pct"]} /></Card></div>
        <div><Card><Rows b={b} keys={["trailing_stop_pct"]} /></Card><Card><Rows b={b} keys={["stop_sell_part"]} /></Card>
          <Card><p className="bld-note muted"><Icon d={ICONS.clock} size={20} /><span>{DAILY}</span></p></Card></div>
      </div>
    </>
  );
}

export function ProfitStep({ b }: { b: B }) {
  const eff = b.c.eff, tf = field(b, "trend_exit");
  return (
    <>
      <Card title="How it takes a gain" sub="Made-up prices. The dot is where it sells."><ProfitPic eff={eff} /></Card>
      <div className="bld-cols">
        <div><Card><Rows b={b} keys={["take_profit_pct"]} />{(eff.take_profit_pct != null || !isLive(b, "profit_sell_part")) && <Rows b={b} keys={["profit_sell_part"]} />}</Card>
          <Card title="By time"><Rows b={b} keys={["min_hold_days", "max_hold_days"]} /></Card></div>
        <div><Card title="When the rule no longer likes it"><Rows b={b} keys={["exit_top_pct"]} />
          <Switched b={b} k="trend_exit" on={eff.trend_exit !== false} sub="Sells a stock that falls below its average price." risk={tf ? risk(tf) : undefined} onChange={(x) => b.c.set("trend_exit", x)}><Segment b={b} k="trend_exit_days" />{!isLive(b, "trend_exit_days") && <p className="cp-soon">Other lengths: {SOON}.</p>}</Switched></Card></div>
      </div>
    </>
  );
}

const POT = 100_000;
export function LossStep({ b }: { b: B }) {
  const eff = b.c.eff, at = (k: string) => (typeof eff[k] === "number" ? money(POT * (1 - (eff[k] as number) / 100)) : null);
  const rows = ([["Peak", money(POT), "gain"], ["No buys today", at("daily_loss_pct"), "warn"], ["No buys this week", at("week_loss_pct"), "warn"], ["No buys this month", at("month_loss_pct"), "warn"], ["Run ends", at("run_end_pct"), "loss"]] as const).filter((r) => r[1] !== null);
  return (
    <div className="bld-cols">
      <div><Card title="With a $100,000 pot"><dl className="bld-pot">{rows.map(([t, v, tone]) => <div key={t}><i className={tone} aria-hidden="true" /><dt>{t}</dt><dd className="num">{v}</dd></div>)}</dl></Card>
        <Card title="The whole pot loses"><Rows b={b} keys={["daily_loss_pct", "week_loss_pct", "month_loss_pct"]} /></Card></div>
      <div><Card><Rows b={b} keys={["run_end_pct"]} /></Card><Card><Rows b={b} keys={["losing_sales_max"]} /></Card><Card><Rows b={b} keys={["orders_max", "pass_cap"]} /></Card></div>
    </div>
  );
}

const ALWAYS = ["Paper money only", `One ${NAME} at a time`, "No AI sets a price, a size, a stop or an exit", "No borrowing, no betting on falls", "Your Stop and sell button"];
export function NetsStep({ b }: { b: B }) {
  return (
    <>
      <p className="muted bld-lead">All start on. You can switch each one off, on paper only.</p>
      <div className="bld-cols">
        <div><Card><Rows b={b} keys={["net_watchdog", "net_deadman", "net_auto_halts", "preopen_review"]} /></Card></div>
        <div>{b.c.offFields.length > 0 && <NetsOffCard b={b} />}
          <Card title="Always on" sub="No rule can switch these off."><ul className="bld-always">{ALWAYS.map((a) => <li key={a}><Icon d={ICONS.lock} size={18} />{a}</li>)}</ul></Card></div>
      </div>
    </>
  );
}
export function NetsOffCard({ b }: { b: B }) {
  return <Card title={`Safety nets off: ${b.c.offFields.length}`} className="is-warn"><ul className="bld-off">{b.c.offFields.map((f) => <li key={f.key}><Icon d={ICON.shieldoff} size={20} /><span className="bld-words"><b>{label(f)}</b><span className="muted">{risk(f)}</span></span></li>)}</ul></Card>;
}

export function TestStep({ b }: { b: B }) {
  const on = testOn(b.caps, b.c.eff);
  return (
    <>
      <Card title="What you get back" sub="Made-up lines. The test shows the growth a year beside the S&P 500 fund."><CurvePic /></Card>
      <div className="bld-cols">
        <div><Card>{hasTest(b.caps) && <PastTestSwitch on={on} busy={b.busy} onChange={(v) => b.c.set(TEST_KEY, v)} />}{on && <Rows b={b} keys={["test_years", "test_pot"]} />}</Card>
          {on && <Card><Rows b={b} keys={["test_nearby"]} /></Card>}</div>
        <div>{on && <Card title="Trading costs in the test"><Choice b={b} k="test_costs" icons={{ low: ICONS.minus, normal: ICONS.size, high: ICONS.plus }} /></Card>}</div>
      </div>
    </>
  );
}
