// R16-APP-2: three events have one label for their type (engine/event_names.py) that names the wrong cause for some of what they
// carry. Their words by what the event itself says, as the push says them (0126 kaibot.notify_safety_text), for "Since you last
// looked" (lib/sincelast.ts) and Safety's log (lib/safetyview.ts eventText). Pure and small: it loads with either.
import { ruleName } from "./explain";
type P = Record<string, unknown> | null | undefined;
const kinds = (p: P) => (Array.isArray(p?.diffs) ? p.diffs.map((d) => (d && typeof d === "object" ? (d as { kind?: unknown }).kind : null)) : []);

/** Null: the type's own label is right. `found: false`: nothing wrong was found, so the line is no alarm. */
export function causeText(type: string, p: P): { text: string; found: boolean } | null {
  // the broker could not be read for the comparison: no difference was seen (engine/reconcile.py kind "unavailable")
  if (type === "reconcile_blocked" && kinds(p).length > 0 && kinds(p).every((k) => k === "unavailable") && !p?.more)
    return { text: "The broker could not be read: new buys wait", found: false };
  if (type === "multi_day_error") {
    const n = Number(p?.count);
    const text = p?.step === "send_window_over" ? "The send window ended before every order went out"
      : p?.step === "sale_unsent" ? `${Number.isFinite(n) && n > 0 ? n : "A"} due sale${n === 1 || !(n > 0) ? "" : "s"} not sent in the window`
      : p?.step === "pass_cap" ? "Some buys were held back: the send reached its cap"
      : p?.step === "presend_quotes" ? "Some prices could not be read before the send" : null;
    return text ? { text, found: true } : null;
  }
  // R17-APP-2: said each morning of a run on a retired rule (engine/live_daily.py say_retired); every other "no decision" keeps its label
  if (type === "multi_day_no_decision" && typeof p?.reenable === "string")
    return { text: `${typeof p.strategy === "string" ? ruleName(p.strategy) : "The rule"} is retired: it buys nothing until you switch it back on`, found: true };
  // the send holds its buys while it does not know that shorting is off: here it could not ask (engine/live_daily.py `why`)
  if (type === "multi_day_shorting_on" && typeof p?.why === "string" && /could not be read/.test(p.why))
    return { text: "The paper account could not be read at the send: buys held back", found: false };
  return null;
}
