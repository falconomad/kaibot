// The shields pinned over the wizard (INTERACTIONS.md, Custom wizard): the market filter and every net kaibo
// default has on. An off one drops and turns amber (transform; reduced motion swaps it). The words "11 of 12 nets on"
// are a status line; the shields are decorative.
import type { Capabilities, Settings } from "./contract";
import { rowOf } from "../../lib/safetynets";
import { Icon, ICON } from "./icons";
import { defaultFor, isOff, label } from "./model";

/** The switchable protections shown as shields: the market filter and the nets that are on in kaibo default. */
export function shieldKeys(caps: Capabilities): string[] {
  return caps.fields.filter((f) => (f.is_net || f.key === "market_filter") && !rowOf(f.key)?.unused && f.off_ok && !isOff(f, defaultFor(f, "balanced"))).map((f) => f.key);
}

export function NetPin({ caps, eff }: { caps: Capabilities; eff: Settings }) {
  const keys = shieldKeys(caps);
  const map = new Map(caps.fields.map((f) => [f.key, f]));
  const on = keys.map((k) => { const f = map.get(k)!; return { k, name: label(f), on: !isOff(f, eff[k]) }; });
  const n = on.filter((x) => x.on).length;
  return (
    <div className="cp-pin-sh">
      <span className="cp-shields" aria-hidden="true">
        {on.map((x) => <span key={x.k} className={x.on ? "on" : "off"} title={x.name}><Icon d={x.on ? ICON.safety : ICON.shieldoff} size={17} /></span>)}
      </span>
      <b className={`cp-sh-say${n < keys.length ? " warn" : ""}`} role="status">{n} of {keys.length} nets on</b>
    </div>
  );
}
