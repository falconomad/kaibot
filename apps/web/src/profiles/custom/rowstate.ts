// One Custom setting's row as data (profiles_v1.md 3.6): greyed or live, changed or not, off with its risk. For both apps.
import { NAME } from "../../brand/brand";
import { rowOf } from "../../lib/safetynets";
import type { Capabilities, Json, Level, ProfileField, Settings } from "./contract";
import { WORDS, isOff, levelOf, netIsOff, risk, show } from "./model";
import { count, fromSettings, stocksWord } from "./universe";

export const SOON = `arrives with the next ${NAME} release`;

export interface RowCtx {
  caps: Capabilities;
  eff: Settings;                 // the draft, every key filled
  base: Settings | null;         // the saved values ("was X"); null in the wizard (everything starts at Kaibo default)
  busy: boolean;                 // saving: readable, not editable
  errors: Record<string, string>;
  set: (key: string, v: Json) => void;
  invalid: (key: string, bad: boolean) => void;
  openUniverse?: () => void;
}

/** "497 stocks" for the Which stocks row; a list's size is known only inside the picker. */
export const uniCount = (eff: Settings) => { const u = fromSettings(eff); return u.mode === "list" ? "Your checked list" : stocksWord(count(u, [])); };

export function rowState(f: ProfileField, ctx: RowCtx) {
  const v = ctx.eff[f.key];
  const unused = rowOf(f.key)?.unused;   // Emergency stops: neither rule uses stop orders, so it stays closed whatever the server says
  const live = f.live && !unused;
  const lock = !live || ctx.busy;
  const lv: Level = levelOf(ctx.eff);
  const was = ctx.base && JSON.stringify(ctx.base[f.key] ?? null) !== JSON.stringify(v ?? null) ? show(f, ctx.base[f.key]) : null;
  const off = isOff(f, v);
  const warnOff = (f.is_net ? netIsOff(f, v) : off && f.key === "market_filter") && !!risk(f);
  return { v, unused, live, lock, lv, was, off, warnOff };
}
/** What follows the risk while the change is only a draft. */
export const riskTail = (ctx: RowCtx, was: string | null) => (!ctx.base || was !== null ? " Nothing is saved yet." : "");
/** One sentence under a choice's name, when it has one. */
export const optionSentence = (f: ProfileField, o: string) => WORDS[f.key]?.options?.[o]?.sentence ?? null;
export const RULE_NOTE = "A run that holds stocks keeps the rule that bought them. Save another rule here and that run buys nothing more: start a new run to use it.";
