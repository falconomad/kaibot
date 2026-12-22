// #1943, step 4: when the rule decides and when its orders go out. Weekly: five days to choose from, with the two moments under
// them. Monthly: next month's real calendar (lib/nyse.ts), kaibo sets the day.
import type { CSSProperties } from "react";
import { RadioGroup } from "../ConfigControls";
import { HueIcon } from "../HueIcon";
import { dateWord } from "../../lib/fmt";
import { COVERED_UNTIL, addDays, isTradingDay, tradingDayFrom } from "../../lib/nyse";
import { WEEKDAYS, type Weekday } from "../../lib/rules";

const Moments = ({ first, then }: { first: string; then: string }) => (
  <ul className="rb-moments">
    <li><i aria-hidden="true"><HueIcon name="moon" size={16} /></i><span><b>{first}</b> it ranks and decides</span></li>
    <li className="hue-XLB"><i aria-hidden="true"><HueIcon name="send" size={16} /></i><span><b>{then}</b> orders go out</span></li>
  </ul>
);

export function WeekStrip({ day, onChange }: { day: Weekday; onChange: (d: Weekday) => void }) {
  const i = day - 1;
  return (
    <div className="rb-week">
      <div className="rb-days">
        <RadioGroup label="After the close of" className="rules-days" optClass="rules-day" value={day} onChange={(v) => onChange(v as Weekday)}
          options={WEEKDAYS.map((d) => ({ value: d.day, label: d.long, content: <><span>{d.short}</span><i className="rb-sun" aria-hidden="true" /></> }))} />
        <span className="rb-nextday" aria-hidden="true">Mon</span>
      </div>
      <div className="rb-marks" aria-hidden="true">
        <span style={{ "--i": i } as CSSProperties}><i><HueIcon name="moon" /></i></span>
        <span className="hue-XLB" style={{ "--i": i + 1 } as CSSProperties}><i><HueIcon name="send" /></i></span>
      </div>
      <Moments first={`After ${WEEKDAYS[i].long}'s close`} then={`Near ${i === 4 ? "Monday" : WEEKDAYS[i + 1].long}'s close`} />
    </div>
  );
}

/** Next month as the rule would see it: its first two sessions and its weekdays; null past the calendar kaibo knows. */
export function nextMonth(today: string): { first: string; then: string; title: string; days: { d: string; open: boolean }[]; lead: number } | null {
  const [y, m] = today.split("-").map(Number);
  const start = `${m === 12 ? y + 1 : y}-${String((m % 12) + 1).padStart(2, "0")}-01`;
  const days: { d: string; open: boolean }[] = [];
  const wd = (d: string) => new Date(`${d}T12:00:00Z`).getUTCDay();
  for (let d = start; d.slice(0, 7) === start.slice(0, 7); d = addDays(d, 1)) if (wd(d) >= 1 && wd(d) <= 5) days.push({ d, open: isTradingDay(d) });
  if (days.at(-1)!.d > COVERED_UNTIL) return null;
  const first = tradingDayFrom(start), then = tradingDayFrom(addDays(first, 1));
  return { first, then, days, lead: wd(days[0].d) - 1, title: new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${start}T12:00:00Z`)) };
}

export function MonthCard({ today }: { today: string }) {
  const m = nextMonth(today);
  return (
    <div className="rb-week">
      {m && <>
        <p className="rb-month"><b>{m.title}</b></p>
        <div className="rb-cal" aria-hidden="true">
          {WEEKDAYS.map((d) => <span key={d.day} className="muted">{d.short}</span>)}
          {Array.from({ length: m.lead }, (_, i) => <i key={i} />)}
          {m.days.map((x) => <b key={x.d} className={x.d === m.first ? "dec" : x.d === m.then ? "ord hue-XLB" : x.open ? undefined : "shut"}>{Number(x.d.slice(8))}</b>)}
        </div>
      </>}
      <Moments first={m ? `After the close of ${dateWord(m.first)}` : "After the first session's close"} then={m ? `Near the close of ${dateWord(m.then)}` : "Near the next session's close"} />
    </div>
  );
}
