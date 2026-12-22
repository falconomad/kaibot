// The shields pinned over the wizard (INTERACTIONS.md, Custom wizard): the market filter and every net kaibo
// default has on. An off one drops and turns amber (transform; reduced motion swaps it). The words "11 of 12 nets on"
// are a status line; the shields are decorative.
import type { Capabilities, Settings } from "./contract";
import { Icon, ICON } from "./icons";
import { netPin } from "./netpin";

export function NetPin({ caps, eff }: { caps: Capabilities; eff: Settings }) {
  const { shields, say, warn } = netPin(caps, eff);
  return (
    <div className="cp-pin-sh">
      <span className="cp-shields" aria-hidden="true">
        {shields.map((x) => <span key={x.k} className={x.on ? "on" : "off"} title={x.name}><Icon d={x.on ? ICON.safety : ICON.shieldoff} size={17} /></span>)}
      </span>
      <b className={`cp-sh-say${warn ? " warn" : ""}`} role="status">{say}</b>
    </div>
  );
}
