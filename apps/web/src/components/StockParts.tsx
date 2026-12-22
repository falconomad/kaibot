// What Portfolio, a stock's sheet, a trade and Activity share in the clean-up (cleanup.md 4, 22 Dec 2026): a stock's row,
// its result as a small chip, a row that opens in place, and the bar from the price paid to the price now.
import type { ReactNode } from "react";
import { tone } from "../lib/fmt";
import { CARD_ICON, type CardIcon } from "../lib/cardicons";
import { TILE_ICON, type TileIcon, type Tone } from "./Tiles";
import { ListRow } from "./Cards";
import { StockBadge } from "./StockBadge";
import { Tick } from "./Tick";
import "./stockparts.css";

export const FLASK = "M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7.5 15h9";
/** The experiment's mark after a rule's name; `text` is what a screen reader hears. */
export const Flask = ({ text }: { text?: string }) => <span className="sp-flask" title={text}><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d={FLASK} /></svg>{text && <span className="sr-only">{text}</span>}</span>;

/** A gain or a loss as a chip; its sign and arrow say it too. */
export const Change = ({ v, from, children }: { v: number | null | undefined; from?: string; children: ReactNode }) => <Tick value={v ?? null} from={from} className={`sp-chg num ${tone(v)}`}>{children}</Tick>;

/** One stock: its tile, its name, one grey line, what stands at the right. */
export function StockRow({ symbol, name, lead, sub, more, end, onPress }: { symbol: string; name: string; /** another tile: with an order's side */ lead?: ReactNode; sub: ReactNode; /** further small lines */ more?: ReactNode; end: ReactNode; onPress?: () => void }) {
  return <ListRow lead={lead ?? <StockBadge symbol={symbol} size={40} />} title={name} sub={<><span className="sp-one">{sub}</span>{more}</>} end={<span className="sp-end num">{end}</span>} onPress={onPress} chevron={false} />;
}

/** A row that opens in place. */
export function FoldRow({ icon, tone: t, title, sub, open, id, children }: { icon: TileIcon | CardIcon | (string & {}); tone: Tone; title: string; sub?: ReactNode; open?: boolean; id?: string; children: ReactNode }) {
  const d = ({ ...TILE_ICON, ...CARD_ICON } as Record<string, string>)[icon] ?? icon;
  return (
    <li><details className="sp-fold" open={open} id={id}>
      <summary className="lc-row"><span className={`lc-chip tn-${t}`} aria-hidden="true"><svg className="lc-ic" width="20" height="20" viewBox="0 0 24 24"><path d={d} /></svg></span>
        <span className="lc-words"><b>{title}</b>{sub && <span className="lc-sub">{sub}</span>}</span>
        <svg className="lc-ic lc-chev" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg></summary>
      <div className="sp-fold-body">{children}</div>
    </details></li>
  );
}

/** The price paid and the price now, on one bar. */
export function PaidNow({ at, paid, now, nowLabel }: { at: { paid: number; now: number; up: boolean } | null; paid: string; now: ReactNode; nowLabel: string }) {
  return (
    <div className="sp-paid num">
      <div><span><small>Bought</small><b>{paid}</b></span><span><small>{nowLabel}</small><b className={at ? (at.up ? "up" : "down") : undefined}>{now}</b></span></div>
      {at && <div className={`sp-track ${at.up ? "up" : "down"}`} aria-hidden="true"><i style={{ left: `${Math.min(at.paid, at.now) * 100}%`, right: `${(1 - Math.max(at.paid, at.now)) * 100}%` }} /><b style={{ left: `${at.paid * 100}%` }} /><b className="now" style={{ left: `${at.now * 100}%` }} /></div>}
    </div>
  );
}
