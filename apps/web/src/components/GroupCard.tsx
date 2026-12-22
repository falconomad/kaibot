// #1943: one group of stocks as a card (a theme, a sector's ready list, a saved list): its name, its company tiles, its count
// and a tick when picked. The words carry the state; the hue only tells the groups apart (components/hues.css).
import type { ReactNode } from "react";
import { HueIcon, type IconName } from "./HueIcon";
import { TileStack } from "./TileStack";
import "./hues.css";
import "./groupcard.css";

export const Tick = ({ on }: { on: boolean }) => <span className={`gc-tick${on ? " on" : ""}`} aria-hidden="true">{on ? "✓" : ""}</span>;

export function GroupBody({ name, symbols, meta, on, icon, narrow = false, open = false }: { name: string; symbols: string[]; meta: ReactNode; on: boolean; icon?: IconName;
  /** two cards beside each other on a phone: three tiles and +N */ narrow?: boolean; /** picked: every tile, in rows */ open?: boolean }) {
  return (
    <span className={`gc-in${narrow ? " narrow" : ""}`}>
      <span className="gc-top">{icon && <span className="gc-icon"><HueIcon name={icon} /></span>}<b>{name}</b>{!narrow && <Tick on={on} />}</span>
      <TileStack symbols={symbols} full={narrow ? 3 : 5} show={narrow ? 3 : 4} open={open} />
      <span className="gc-foot"><span className="gc-meta">{meta}</span>{narrow && on && <Tick on />}</span>
    </span>
  );
}
