// The builder's capability list as the tests read it: every setting live, as the server has it once 0113 to 0120 are applied.
// `spare_in_spy` is on no server. Not a test file itself.
import type { Capabilities } from "../custom/contract";
import { capsWith } from "../custom/testkit-custom";
import { withBuilder } from "./fields";

export function builderCaps(): Capabilities {
  const c = withBuilder(capsWith("all")), more: Record<string, string[]> = { rule: ["trend_momentum", "mom_12_1_band", "own_rule"], schedule: ["weekly", "two_weeks", "monthly", "quarterly"] };
  return { ...c, kinds: c.kinds.map((k) => (k.kind === "custom" ? { ...k, editable: c.fields.map((f) => f.key) } : k)), fields: c.fields.map((f) => ({ ...f, live: f.key !== "spare_in_spy", options: more[f.key] ?? f.options })) };
}
