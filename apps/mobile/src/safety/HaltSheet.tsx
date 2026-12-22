// A halt as a chip that opens its reason (the web's components/HaltChip.tsx): the plain words, the engine's own, when it
// began and whether it is over. Activity's halt rows use the body.
import { useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { haltText } from "@kaibot/shared/derive";
import { engineWords } from "@kaibot/shared/enginewords";
import { haltTone } from "@kaibot/shared/experiment";
import { dateEt, timeBoth } from "@kaibot/shared/fmt";
import { holdingsLine } from "@kaibot/shared/stopfacts";
import type { Halt } from "@kaibot/shared/types";
import { useRunCtx } from "../run";
import type { Tone } from "../theme";
import { KV } from "../ui/KV";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";

const TAG: Record<string, Tone> = { breach: "red", ended: "amber", note: "blue", info: "blue" };

export function HaltBody({ h, cleared, resolved }: { h: Halt; cleared?: string | null; resolved?: boolean }) {
  const { stops } = useRunCtx(), words = haltText(h), said = engineWords(h.reason);
  const over = cleared ? `Over: the engine cleared it at ${timeBoth(cleared)}.` : resolved ? "Over: the engine's heartbeat came back after it." : null;
  return (
    <>
      <T>{words}</T>
      {said && said !== words ? <T><T tone="text2">{"In the engine's words: "}</T>{said}</T> : null}
      <View>
        <KV k="Began" first>{`${dateEt(h.ts)} · ${timeBoth(h.ts)}`}</KV>
        <KV k="Now">{over ? "over" : haltTone(h.kind) === "breach" ? "in force" : "noted"}</KV>
        <KV k="Code">{h.kind}</KV>
      </View>
      {over && <T tone="text2">{over}</T>}
      <T tone="text2">{`${NAME} applies its limits by itself. ${stops ? holdingsLine(stops) : ""}`}</T>
    </>
  );
}
export function HaltChip({ h, label, cleared, resolved }: { h: Halt; label?: string; cleared?: string | null; resolved?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Press onPress={() => setOpen(true)} accessibilityLabel={label ?? haltText(h)} accessibilityHint="Opens the reason" style={{ minHeight: 44, justifyContent: "center", alignSelf: "flex-start" }}>
        <Tag tone={cleared || resolved ? "green" : TAG[haltTone(h.kind)]}>{label ?? haltText(h)}</Tag>
      </Press>
      <Sheet open={open} onClose={() => setOpen(false)} title="Halt"><HaltBody h={h} cleared={cleared} resolved={resolved} /></Sheet>
    </>
  );
}
