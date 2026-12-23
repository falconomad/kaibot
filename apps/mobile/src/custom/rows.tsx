// One row per setting of a Custom profile (the web's profiles/custom/controls.tsx, inputs.tsx; the row as data: rowstate.ts):
// a switch for a net or a limit that can be off, a slider with its buttons and its number, choices. A setting the engine
// does not read yet is greyed with its reason, never hidden and never live.
import { type ReactNode, useEffect, useRef, useState } from "react";
import { TextInput, View } from "react-native";
import type { Json, ProfileField } from "@kaibot/shared/profiles/custom/contract";
import { AFFIX, NEW_KEYS } from "@kaibot/shared/profiles/builder/fields";
import { checkTyped, is, label, onValue, optionLabel, risk, sentence, show, stepOf } from "@kaibot/shared/profiles/custom/model";
import { RULE_NOTE, type RowCtx, SOON, optionSentence, riskTail, rowState } from "@kaibot/shared/profiles/custom/rowstate";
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
/** One of a few words in a row, over the whole width; larger text or a narrow phone puts some on a second line. */
export function Choices({ name, options, value, pick, disabled }: { name: string; options: { v: string | number; label: string }[]; value: Json; pick: (v: string | number) => void; disabled: boolean }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={name} style={{ flexDirection: "row", flexWrap: "wrap", padding: t.space[1], borderWidth: 1, borderColor: t.c.line, borderRadius: 27, backgroundColor: t.c.surface }}>
      {options.map((o) => { const on = value === o.v; return (
        <Press key={o.v} disabled={disabled} accessibilityRole="radio" accessibilityLabel={o.label} accessibilityState={{ checked: on, selected: on, disabled }} onPress={() => { if (!on) { buzz("tick"); pick(o.v); } }}
          style={{ flexGrow: 1, minHeight: t.size.tap, minWidth: t.size.tap, paddingHorizontal: t.space[2], borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center", backgroundColor: on ? t.c.text : "transparent" }}><T size="sm" weight="600" style={{ color: on ? t.c.bg : t.c.text2 }}>{o.label}</T></Press>); })}
    </View>
  );
}
/** The switch with its state in a word before it. */
export function WordToggle(p: { on: boolean; onChange: (on: boolean) => void; name: string; disabled?: boolean }) {
  const t = useTheme();
  return <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], marginTop: -t.space[1] }}><T size="cap" weight="600" tone={p.disabled ? "text3" : p.on ? "text" : "text2"} accessibilityElementsHidden importantForAccessibility="no">{p.on ? "On" : "Off"}</T><Toggle {...p} /></View>;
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
export function ValueSlider({ f, name = label(f), value, disabled, put, bad: setInvalid, error, colour }: { f: ProfileField; /** when it is not the setting's own */ name?: string; value: number; disabled: boolean; put: (n: number) => void; bad: (b: boolean) => void; error?: string; colour: string }) {
  const t = useTheme(), [text, setText] = useState(String(value)), [seen, setSeen] = useState(value), [bad, setBad] = useState<string | null>(null);
  if (seen !== value) { setSeen(value); setText(String(value)); setBad(null); }
  // a typed number out of range goes with its field: Save must never wait for a value nobody can see
  useEffect(() => () => setInvalid(false), []); // eslint-disable-line react-hooks/exhaustive-deps
  /** the value before typing began: 9 on the way to 900 is not what was meant, so a number out of range puts it back */
  const before = useRef<number | null>(null);
  const lo = f.min ?? 0, hi = f.max ?? 100, st = stepOf(f), round = (n: number) => Math.round(Math.min(hi, Math.max(lo, n)) * 100) / 100, say = bad ?? error ?? null;
  const move = (n: number) => { before.current = null; setBad(null); setInvalid(false); put(round(n)); };
  const nudge = (d: 1 | -1) => move(Math.round(value / st) * st + d * st), unit = f.unit === "%" ? "%" : AFFIX[f.key]?.[1].trim() ?? "", wide = f.key === "test_pot" || f.key === "check_traded_min", words = f.unit === "%" && !NEW_KEYS.has(f.key) ? `${show(f, value)} of the pot` : `${show(f, value)} ${f.unit ?? ""}`.trim();
  return (
    <View style={{ gap: t.space[1] }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
        <StepButton by={-1} label={`${name}: less`} disabled={disabled || value <= lo} onPress={() => nudge(-1)} />
        <View style={{ flex: 1, minWidth: 72, marginHorizontal: -t.space[2] }}><Slider label={name} value={Math.round((value - lo) / st)} min={0} max={Math.round((hi - lo) / st)} say={words} onChange={(i) => move(lo + i * st)} disabled={disabled} colour={colour} /></View>
        <StepButton by={1} label={`${name}: more`} disabled={disabled || value >= hi} onPress={() => nudge(1)} />
        <View style={{ justifyContent: "center" }}>
        <TextInput value={text} editable={!disabled} accessibilityLabel={`${name}, the number`} accessibilityHint={say ?? undefined} keyboardType="decimal-pad" returnKeyType="done" selectTextOnFocus maxFontSizeMultiplier={MAX_SCALE} keyboardAppearance={t.scheme} selectionColor={t.c.accent}
          onBlur={() => { before.current = null; }}
          onChangeText={(x) => { setText(x); const from = before.current ??= value; const r = checkTyped(f, x.replace(",", ".")); if ("error" in r) { setBad(r.error); setInvalid(true); if (value !== from) { setSeen(from); put(from); } } else { setBad(null); setInvalid(false); put(r.value); } }}
          style={[fontBox, { width: wide ? 112 : 80, minHeight: t.size.tap, paddingVertical: 0, paddingLeft: t.space[2], paddingRight: unit ? t.space[6] + t.space[1] : t.space[2], textAlign: "right", borderWidth: 1, borderRadius: t.radius.input, borderColor: say ? t.c.loss : t.c.control, backgroundColor: t.c.bg, color: disabled ? t.c.text3 : t.c.text, fontSize: t.type.lg, fontFamily: face("700"), fontVariant: ["tabular-nums"] }]} />
        {unit !== "" && <View pointerEvents="none" style={{ position: "absolute", right: t.space[2], width: t.space[5], alignItems: "center" }}><T tone={disabled ? "text3" : "text2"} maxFontSizeMultiplier={1} accessibilityElementsHidden importantForAccessibility="no">{unit}</T></View>}
        </View>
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
        <View style={{ flexDirection: "row", alignItems: "flex-start", gap: t.space[3] }}>
          {f.is_net && !unused && <NetChip on={!off} small />}
          <View style={{ flex: 1, gap: 2 }}><T weight="600" tone={live ? "text" : "text3"}>{label(f)}</T><T size="cap" tone={live ? "text2" : "text3"}>{sentence(f)}</T>{note && <T size="cap" weight="600" tone="text2">{note}</T>}</View>
          {is(f, "bool") ? <WordToggle name={label(f)} on={v !== false} disabled={lock} onChange={set} /> : number && f.off_ok ? <WordToggle name={`${label(f)} on`} on={!off} disabled={lock} onChange={(on) => { ctx.invalid(f.key, false); set(on ? onValue(f, lv) : null); }} /> : null}
        </View>
        {number ? (off ? null : <ValueSlider f={f} value={typeof v === "number" ? v : onValue(f, lv)} disabled={lock} error={err} colour={hue} put={set} bad={(b) => ctx.invalid(f.key, b)} />)
          : is(f, "enum") && f.key === "rule" ? <><RuleCards f={f} value={v} pick={set} disabled={lock} /><T size="cap" tone="text2">{RULE_NOTE}</T></>
          : is(f, "enum") ? <Choices name={label(f)} value={v} disabled={lock} pick={set} options={(f.options ?? []).map((o) => ({ v: o, label: optionLabel(f, o) }))} /> : null}
      </View>
      {was !== null && <T size="cap" tone="text2">{`was ${was}`}</T>}
      {err && (off || !number) ? <T size="cap" tone="down" accessibilityRole="alert">{err}</T> : null}
      {warnOff && <RiskBox><T size="sm" weight="600" tone="amber">Net off. </T>{`${risk(f)}${riskTail(ctx, was)}`}</RiskBox>}
    </View>
  );
}
