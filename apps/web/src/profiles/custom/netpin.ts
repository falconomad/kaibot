// The shields pinned over the Custom wizard, as data for both apps.
import { rowOf } from "../../lib/safetynets";
import type { Capabilities, Settings } from "./contract";
import { defaultFor, isOff, label } from "./model";

/** The switchable protections shown as shields: the market filter and the nets that are on in kaibo default. */
export function shieldKeys(caps: Capabilities): string[] {
  return caps.fields.filter((f) => (f.is_net || f.key === "market_filter") && !rowOf(f.key)?.unused && f.off_ok && !isOff(f, defaultFor(f, "balanced"))).map((f) => f.key);
}
export function netPin(caps: Capabilities, eff: Settings) {
  const map = new Map(caps.fields.map((f) => [f.key, f]));
  const shields = shieldKeys(caps).map((k) => { const f = map.get(k)!; return { k, name: label(f), on: !isOff(f, eff[k]) }; });
  const on = shields.filter((x) => x.on).length;
  return { shields, say: `${on} of ${shields.length} nets on`, warn: on < shields.length };
}
