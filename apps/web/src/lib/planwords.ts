// R8-APP-3: where an order of the plan stands, in words that stay true once its close is over, and why one was not sent
// (kb_multiday_plan's `held`, from 0124; an older database sends none).
import { etParts } from "../../api/_extsession";
import { type PlanOrder, STATE_TEXT } from "./multiday";
import { closeMin } from "./nyse";

/** The close these orders were for is over. */
export function closeOver(fillsAt: string | null | undefined, now: Date = new Date()): boolean {
  if (!fillsAt) return false;
  const et = etParts(+now);
  return fillsAt < et.date || (fillsAt === et.date && et.min >= closeMin(et.date));
}
/** The engine's reason in plain words; null for one that says nothing to a reader. */
export const heldWhy = (held: string) => (/no running run/.test(held) ? "paused" : /^(halted|daily stop)|kill/i.test(held) ? "stopped" : null);
export const notSent = (held: string, over = true) => { const w = heldWhy(held); return `not sent${over ? "" : " so far"}${w ? `: buying ${over ? "was" : "is"} ${w}` : ""}`; };
export function stateText(o: PlanOrder, fillsAt: string | null | undefined, now: Date = new Date()): string {
  const over = closeOver(fillsAt, now);
  if (o.held && ["planned", "deferred"].includes(o.state)) return notSent(o.held, over);
  // an order at the broker can still be booked in the minutes after the close: on its own day it is not called unfilled
  if (over && (["planned", "deferred"].includes(o.state) || (o.state === "working" && fillsAt! < etParts(+now).date))) return "not filled";
  return STATE_TEXT[o.state];
}
