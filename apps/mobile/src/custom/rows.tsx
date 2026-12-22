// One row per setting of a Custom profile (the web's profiles/custom/controls.tsx, inputs.tsx; the row as data: rowstate.ts):
// a switch for a net or a limit that can be off, a slider with its buttons and its number, choices. A setting the engine
// does not read yet is greyed with its reason, never hidden and never live.
import { type ReactNode, useEffect, useState } from "react";
import { TextInput, View } from "react-native";
import type { AlwaysOn, Json, ProfileField } from "@kaibot/shared/profiles/custom/contract";
import { type Group, checkTyped, fieldMap, hasSwitch, is, label, onValue, optionLabel, risk, sentence, show, stepOf, universeWords } from "@kaibot/shared/profiles/custom/model";
import { RULE_NOTE, type RowCtx, SOON, optionSentence, riskTail, rowState, uniCount } from "@kaibot/shared/profiles/custom/rowstate";
import { LOCK } from "../profiles/NetRows";
import { useTheme } from "../theme";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Slider, StepButton } from "../ui/Slider";
import { MAX_SCALE, T } from "../ui/Text";
import { IconChip } from "../ui/Tile";
import { Toggle } from "../ui/Toggle";
import { buzz, face, fontBox } from "../ui/platform";

const SHIELD = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z";
export const NetChip = ({ on, small = false }: { on: boolean; small?: boolean }) => <IconChip icon={`${SHIELD} ${on ? "M8.5 12 L11 14.5 L15.5 9.5" : "M4 4 L20 20"}`} tone={on ? "green" : "amber"} size={small ? "s" : undefined} tinted />;
export function RiskBox({ children }: { children: ReactNode }) {
  const t = useTheme();
  return <View accessible accessibilityLiveRegion="polite" style={{ paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 1, borderColor: t.c.lineStrong, borderRadius: t.radius.row, backgroundColor: t.c.surface2 }}><T size="sm">{children}</T></View>;
}
/** Choices side by side that wrap onto a second line when they must. */
function Choices({ name, options, value, pick, disabled }: { name: string; options: { v: string; label: string }[]; value: Json; pick: (v: string) => void; disabled: boolean }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={name} style={{ flexDirection: "row", flexWrap: "wrap", alignSelf: "flex-start", gap: t.space[1], padding: t.space[1], borderWidth: 1, borderColor: t.c.line, borderRadius: 27, backgroundColor: t.c.surface }}>
      {options.map((o) => { const on = value === o.v; return (
        <Press key={o.v} disabled={disabled} accessibilityRole="radio" accessibilityLabel={o.label} accessibilityState={{ checked: on, selected: on, disabled }} onPress={() => { if (!on) { buzz("tick"); pick(o.v); } }}
          style={{ minHeight: t.size.tap, paddingHorizontal: t.space[4], borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center", backgroundColor: on ? t.c.text : "transparent" }}><T size="sm" weight="600" style={{ color: on ? t.c.bg : t.c.text2 }}>{o.label}</T></Press>); })}
    </View>
  );
}
/** The rules as cards: neutral, a blue border and a tick when picked. */
function RuleCards({ f, value, pick, disabled }: { f: ProfileField; value: Json; pick: (v: string) => void; disabled: boolean }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label(f)} style={{ gap: t.space[2] }}>
      {(f.options ?? []).map((o) => { const on = value === o, say = optionSentence(f, o); return (
        <Press key={o} disabled={disabled} scale={0.99} accessibilityRole="radio" accessibilityLabel={`${optionLabel(f, o)}${say ? `. ${say}` : ""}`} accessibilityState={{ checked: on, selected: on, disabled }} onPress={() => { if (!on) { buzz("tick"); pick(o); } }}
          style={{ gap: t.space[1], paddingVertical: t.space[3] - (on ? 1 : 0), paddingLeft: t.space[4] - (on ? 1 : 0), paddingRight: t.space[8], borderWidth: on ? 2 : 1, borderColor: on ? t.c.sea : t.c.lineStrong, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
          <T weight="600">{optionLabel(f, o)}</T>{say && <T tone="text2">{say}</T>}
          {on && <View style={{ position: "absolute", top: t.space[3], right: t.space[3], width: 24, height: 24, borderRadius: 12, backgroundColor: t.c.sea, alignItems: "center", justifyContent: "center" }}><Icon d="check" size={14} stroke={3} color={t.c.onSea} /></View>}
        </Press>); })}
    </View>
  );
}
/** A value: less, the slider, more, and the number itself. Typing out of range says the range and never clamps. */
export function ValueSlider({ f, value, disabled, put, bad: setInvalid, error, colour }: { f: ProfileField; value: number; disabled: boolean; put: (n: number) => void; bad: (b: boolean) => void; error?: string; colour: string }) {
  const t = useTheme(), [text, setText] = useState(String(value)), [seen, setSeen] = useState(value), [bad, setBad] = useState<string | null>(null);
  if (seen !== value) { setSeen(value); setText(String(value)); setBad(null); }
  const lo = f.min ?? 0, hi = f.max ?? 100, st = stepOf(f), name = label(f), round = (n: number) => Math.round(Math.min(hi, Math.max(lo, n)) * 100) / 100, say = bad ?? error ?? null;
  const move = (n: number) => { setBad(null); setInvalid(false); put(round(n)); };
  const nudge = (d: 1 | -1) => move(Math.round(value / st) * st + d * st), words = f.unit === "%" ? `${show(f, value)} of the pot` : `${show(f, value)} ${f.unit ?? ""}`.trim();
  return (
    <View style={{ gap: t.space[1] }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
        <StepButton by={-1} label={`${name}: less`} disabled={disabled || value <= lo} onPress={() => nudge(-1)} />
        <View style={{ flex: 1, minWidth: 72 }}><Slider label={name} value={Math.round((value - lo) / st)} min={0} max={Math.round((hi - lo) / st)} say={words} onChange={(i) => move(lo + i * st)} disabled={disabled} colour={colour} /></View>
        <StepButton by={1} label={`${name}: more`} disabled={disabled || value >= hi} onPress={() => nudge(1)} />
        <TextInput value={text} editable={!disabled} accessibilityLabel={`${name}, the number`} accessibilityHint={say ?? undefined} keyboardType="decimal-pad" returnKeyType="done" selectTextOnFocus maxFontSizeMultiplier={MAX_SCALE} keyboardAppearance={t.scheme} selectionColor={t.c.accent}
          onChangeText={(x) => { setText(x); const r = checkTyped(f, x.replace(",", ".")); if ("error" in r) { setBad(r.error); setInvalid(true); } else { setBad(null); setInvalid(false); put(r.value); } }}
          style={[fontBox, { width: 64, minHeight: t.size.tap, paddingVertical: 0, paddingHorizontal: t.space[2], textAlign: "right", borderWidth: 1, borderRadius: t.radius.input, borderColor: say ? t.c.loss : t.c.control, backgroundColor: t.c.bg, color: t.c.text, fontSize: t.type.lg, fontFamily: face("700"), fontVariant: ["tabular-nums"] }]} />
        {f.unit === "%" && <T tone="text2" accessibilityElementsHidden importantForAccessibility="no" style={{ marginLeft: -t.space[1] }}>%</T>}
      </View>
      {say && <T size="cap" tone="down" accessibilityRole="alert">{say}</T>}
    </View>
  );
}
export function SettingRow({ f, ctx, first = false, colour }: { f: ProfileField; ctx: RowCtx; first?: boolean; colour?: string }) {
  const t = useTheme(), s = rowState(f, ctx), { v, unused, live, lock, lv, was, off, warnOff } = s, err = ctx.errors[f.key], hue = colour ?? t.c.sea;
  const set = (x: Json) => { if (!lock) ctx.set(f.key, x); }, number = is(f, "number") || is(f, "int");
  // a typed number that was out of range is forgotten with its row
  const { invalid } = ctx;
  useEffect(() => () => invalid(f.key, false), []); // eslint-disable-line react-hooks/exhaustive-deps
  const note = !live ? (unused ? `${unused}.` : SOON) : null;
  return (
    <View style={{ gap: t.space[2], paddingVertical: t.space[3], paddingLeft: was !== null ? t.space[3] : 0, borderTopWidth: first ? 0 : 1, borderTopColor: t.c.line }}>
      {was !== null && <View style={{ position: "absolute", left: 0, top: t.space[3], bottom: t.space[3], width: 3, borderRadius: 2, backgroundColor: t.c.pCustom }} />}
      <View style={{ gap: t.space[2] }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}>
          {f.is_net && !unused && <NetChip on={!off} small />}
          <View style={{ flex: 1, gap: 2 }}><T weight="600" tone={live ? "text" : "text3"}>{label(f)}</T><T size="cap" tone={live ? "text2" : "text3"}>{sentence(f)}</T>{note && <T size="cap" weight="600" tone="text2">{note}</T>}</View>
          {is(f, "bool") ? <Toggle name={label(f)} on={v !== false} disabled={lock} onChange={set} /> : number && f.off_ok ? <Toggle name={`${label(f)} on`} on={!off} disabled={lock} onChange={(on) => { ctx.invalid(f.key, false); set(on ? onValue(f, lv) : null); }} /> : null}
        </View>
        {number ? (off ? <T tone="text2">off</T> : <ValueSlider f={f} value={typeof v === "number" ? v : onValue(f, lv)} disabled={lock} error={err} colour={hue} put={set} bad={(b) => ctx.invalid(f.key, b)} />)
          : is(f, "enum") && f.key === "rule" ? <><RuleCards f={f} value={v} pick={set} disabled={lock} /><T size="cap" tone="text2">{RULE_NOTE}</T></>
          : is(f, "enum") && f.key === "universe" ? (
            <Press scale={0.99} disabled={lock || !ctx.openUniverse} onPress={() => ctx.openUniverse?.()} accessibilityLabel={`${label(f)}: ${universeWords(ctx.eff)}, ${uniCount(ctx.eff)}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 1, borderColor: t.c.control, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
              <View style={{ flex: 1 }}><T weight="600">{universeWords(ctx.eff)}</T><T tone="text2">{uniCount(ctx.eff)}</T></View><Icon d="chevron" size={18} /></Press>)
          : is(f, "enum") ? <Choices name={label(f)} value={v} disabled={lock} pick={set} options={(f.options ?? []).map((o) => ({ v: o, label: optionLabel(f, o) }))} /> : null}
      </View>
      {was !== null && <T size="cap" tone="text2">{`was ${was}`}</T>}
      {err && (off || !number) ? <T size="cap" tone="down" accessibilityRole="alert">{err}</T> : null}
      {warnOff && <RiskBox><T size="sm" weight="600" tone="amber">Net off. </T>{`${risk(f)}${riskTail(ctx, was)}`}</RiskBox>}
    </View>
  );
}
/** A group's settings in the server's order; a list of stocks is edited in the picker, not here. */
export const groupFields = (g: Group, ctx: RowCtx) => { const map = fieldMap(ctx.caps); return g.keys.map((k) => map.get(k)).filter((f): f is ProfileField => !!f && (hasSwitch(f) || f.type !== "symbols")); };
export function AlwaysOnList({ items }: { items: AlwaysOn[] }) {
  const t = useTheme();
  return (
    <View>{items.map((a, i) => (
      <View key={a.key} accessible style={{ gap: 2, paddingVertical: t.space[2], borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>
        <View style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: t.space[1], paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.pill, borderWidth: 1, borderColor: t.c.gainLine, backgroundColor: t.c.gainTint }}><Icon d={LOCK} size={14} color={t.c.gain} /><T size="cap" weight="600" style={{ color: t.c.gain }}>Always on</T></View>
        <T size="sm" weight="600">{a.label}</T><T size="sm" tone="text2">{a.help}</T>
      </View>))}</View>
  );
}
