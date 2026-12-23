// The builder's building blocks (the web's profiles/builder/Parts.tsx): a card with a heading, the rows of custom/rows.tsx in
// it, choices as cards with an icon, and a switch that carries its own controls. A step's colour is in its icon, its slider
// and its picture; cards and rows stay neutral.
import { type ReactNode, createContext, useContext } from "react";
import { View, useWindowDimensions } from "react-native";
import Animated, { ZoomIn } from "react-native-reanimated";
import { ICONS, type StepId } from "@kaibot/shared/profiles/builder/model";
import type { B } from "@kaibot/shared/profiles/builder/useBuilder";
import type { ProfileField } from "@kaibot/shared/profiles/custom/contract";
import { WORDS, fieldMap, label, optionLabel, sentence } from "@kaibot/shared/profiles/custom/model";
import { SOON } from "@kaibot/shared/profiles/custom/rowstate";
import { shortName } from "@kaibot/shared/companies";
import { Choices, RiskBox, SettingRow, WordToggle } from "../custom/rows";
import { type Theme, useTheme } from "../theme";
import { CompanyTile } from "../ui/CompanyTile";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { buzz } from "../ui/platform";

const hidden = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;
export const stepHue = (t: Theme, id: StepId): string => ({ stocks: t.c.seaInk, signals: t.hue("XLI").h, checks: t.hue("XLF").h, market: t.hue("XLB").h, buying: t.c.pGuided, size: t.c.gLimits, stop: t.c.loss, profit: t.c.ai,
  loss: t.c.warn, nets: t.c.gain, test: t.hue("XLK").h, review: t.c.pCustom })[id];
/** The colours of the first, second and third signal. */
export const signalHues = (t: Theme) => [t.hue("XLI").h, t.hue("XLF").h, t.c.ai];
const Hue = createContext<string | null>(null);
export const HueOf = Hue.Provider;
export const useHue = () => { const t = useTheme(); return useContext(Hue) ?? t.c.sea; };

export function Mark({ d, size = 40, colour }: { d: string; size?: number; colour?: string }) {
  const t = useTheme(), hue = useHue();
  return <View {...hidden} style={{ width: size, height: size, borderRadius: t.radius.input, borderWidth: 1, borderColor: t.c.lineStrong, alignItems: "center", justifyContent: "center" }}><Icon d={d} size={Math.round(size * 0.5)} color={colour ?? hue} /></View>;
}
export function Tick() {
  const t = useTheme(), still = useStill();
  return <Animated.View {...hidden} entering={still ? undefined : ZoomIn.duration(t.duration.slow)} style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: t.c.sea, alignItems: "center", justifyContent: "center" }}><Icon d={ICONS.check} size={15} stroke={3} color={t.c.onSea} /></Animated.View>;
}
export const companyWord = (s: string) => shortName(s) ?? s;
export const Cap = ({ children, mid = false, live = false }: { children: ReactNode; mid?: boolean; /** said when it changes */ live?: boolean }) => <T size="cap" tone="text2" accessibilityLiveRegion={live ? "polite" : "none"} style={mid ? { textAlign: "center" } : undefined}>{children}</T>;
export const Soon = ({ children = SOON }: { children?: string }) => <T size="cap" weight="600" tone="text2">{children}</T>;
/** A name and one small line under it. */
export function Words({ title, sub, soon = false, off = false }: { title: string; sub?: string | null; soon?: boolean; off?: boolean }) {
  return <View style={{ flex: 1, minWidth: 0, gap: 2 }}><T weight="600" tone={off ? "text3" : "text"}>{title}</T>{sub ? <T size="cap" tone={off ? "text3" : "text2"}>{sub}</T> : null}{soon && <Soon />}</View>;
}

export function Card({ title, sub, children, warn = false }: { title?: string; sub?: string; children?: ReactNode; warn?: boolean }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[3], padding: t.space[4], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface }}>
      {title && <View style={{ gap: t.space[1] }}><T weight="600" tone={warn ? "amber" : "text"} accessibilityRole="header">{title}</T>{sub && <Cap>{sub}</Cap>}</View>}
      {children}
    </View>
  );
}
/** Rows with a line between any two. */
export function Lined({ children, pad = 0 }: { children: ReactNode[]; pad?: number }) {
  const t = useTheme();
  return <View>{children.map((c, i) => <View key={i} style={{ paddingTop: i ? pad : 0, paddingBottom: i < children.length - 1 ? pad : 0, borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>{c}</View>)}</View>;
}

export const field = (b: B, key: string): ProfileField | undefined => fieldMap(b.caps).get(key);
export const isLive = (b: B, key: string) => !!field(b, key)?.live;
/** `first`: nothing stands above them in the card (its heading apart). */
export function Rows({ b, keys, first = true }: { b: B; keys: string[]; first?: boolean }) {
  const hue = useHue(), t = useTheme();
  return <View style={{ marginVertical: -t.space[3] }}>{keys.map((k) => field(b, k)).filter((f): f is ProfileField => !!f).map((f, i) => <SettingRow key={f.key} f={f} ctx={b.ctx} first={first && !i} colour={hue} />)}</View>;
}

export interface PickOpt { value: string; icon: string; title: string; sub?: string; disabled?: boolean; soon?: boolean }
/** One card that is picked as a whole: a border and a tick when it is. */
export function PickCard({ icon, title, sub, on, onPress, disabled = false, soon = false, role = "radio", end }: { icon: string; title: string; sub?: string; on?: boolean; onPress: () => void; disabled?: boolean; soon?: boolean; role?: "radio" | "checkbox" | "button"; end?: ReactNode }) {
  const t = useTheme(), off = disabled || soon;
  return (
    <Press disabled={off} scale={0.99} onPress={onPress} accessibilityRole={role} accessibilityLabel={`${title}${sub ? `. ${sub}` : ""}${soon ? `. ${SOON}` : ""}`} accessibilityState={role === "button" ? { disabled: off } : { checked: !!on, selected: !!on, disabled: off }}
      style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 64, padding: t.space[3] - (on ? 1 : 0), borderWidth: on ? 2 : 1, borderColor: on ? t.c.sea : t.c.lineStrong, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
      <Mark d={icon} /><Words title={title} sub={sub} soon={soon} />{on && role !== "button" ? <Tick /> : end}
    </Press>
  );
}
/** One choice out of a few, each a card with an icon. */
export function Picks({ name, value, options, onPick }: { name: string; value: string | null; options: PickOpt[]; onPick: (v: string) => void }) {
  const t = useTheme();
  return <View accessibilityRole="radiogroup" accessibilityLabel={name} style={{ gap: t.space[2] }}>{options.map(({ value: v, ...o }) => <PickCard key={v} {...o} on={v === value} onPress={() => { if (v !== value) { buzz("tick"); onPick(v); } }} />)}</View>;
}
/** A setting that is one of a few, drawn as cards. */
export function Choice({ b, k, icons }: { b: B; k: string; icons: Record<string, string> }) {
  const t = useTheme(), f = field(b, k);
  if (!f) return null;
  return (
    <View style={{ gap: t.space[2] }}>
      <Picks name={label(f)} value={typeof b.ctx.eff[k] === "string" ? b.ctx.eff[k] as string : null} onPick={(v) => { if (f.live && !b.busy) b.ctx.set(k, v); }}
        options={(f.options ?? []).map((o) => ({ value: o, icon: icons[o] ?? ICONS.check, title: optionLabel(f, o), sub: WORDS[k]?.options?.[o]?.sentence, disabled: !f.live || b.busy }))} />
      {!f.live && <Soon />}
    </View>
  );
}
/** One of a few as a row of words, for a setting whose name stands above it already. */
export function Segment({ b, k, name, values }: { b: B; k: string; name?: string; values?: { value: string | number; label: string }[] }) {
  const f = field(b, k);
  if (!f) return null;
  return <Choices name={name ?? label(f)} value={b.ctx.eff[k] ?? null} disabled={!f.live || b.busy} pick={(v) => { if (f.live && !b.busy) b.ctx.set(k, v); }}
    options={values?.map((o) => ({ v: o.value, label: o.label })) ?? (f.options ?? []).filter((o) => o !== "none").map((o) => ({ v: o, label: optionLabel(f, o) }))} />;
}
/** A row with a switch of its own and, while it is on, what belongs to it. `k`: the setting it stands for. */
export function Switched({ b, k, on, onChange, name, sub, risk, children }: { b: B; k: string; on: boolean; onChange: (on: boolean) => void; name?: string; sub?: string; risk?: string; children?: ReactNode }) {
  const t = useTheme(), f = field(b, k);
  if (!f) return null;
  return (
    <View style={{ gap: t.space[3] }}>
      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: t.space[3] }}><Words title={name ?? label(f)} sub={sub ?? sentence(f)} soon={!f.live} off={!f.live} /><WordToggle name={name ?? label(f)} on={on} disabled={!f.live || b.busy} onChange={onChange} /></View>
      {on && children}
      {!on && risk ? <RiskBox>{risk}</RiskBox> : null}
    </View>
  );
}

/** A stock in a list: its logo, ticker and name, and one button or figure. */
export function StockRow({ s, end, size = 40 }: { s: string; end?: ReactNode; size?: number }) {
  const t = useTheme();
  return <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 56, paddingVertical: t.space[1] }}><CompanyTile symbol={s} size={size} /><View style={{ flex: 1, minWidth: 0 }}><T weight="600">{s}</T><T size="cap" tone="text2" numberOfLines={1}>{companyWord(s)}</T></View>{end}</View>;
}
/** As many logos of 44 beside each other as the card holds. */
function useCols() { const w = useWindowDimensions().width; return Math.max(5, Math.min(9, Math.floor((w - 66 + 8) / 52))); }
/** Logos next to each other, never over each other. With `press` a tap does something with one. */
export function Wall({ symbols, size = 40, press, disabled = false }: { symbols: string[]; size?: number; press?: { say: (s: string) => string; go: (s: string) => void }; disabled?: boolean }) {
  const t = useTheme(), cols = useCols(), cell = { width: `${100 / cols}%`, alignItems: "center", paddingVertical: t.space[1] } as const;
  return (
    <View accessible={!press} accessibilityLabel={press ? undefined : symbols.join(", ")} style={{ flexDirection: "row", flexWrap: "wrap" }}>{symbols.map((s) => (
      <View key={s} style={cell}>{press ? <Press disabled={disabled} accessibilityLabel={press.say(s)} accessibilityHint={companyWord(s)} onPress={() => press.go(s)} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}><CompanyTile symbol={s} size={size} /></Press> : <CompanyTile symbol={s} size={size} />}</View>))}</View>
  );
}
/** Logos that a tap takes out; a new one pops in. */
export function Tiles({ name, symbols, remove, disabled, verb = "Take out", note }: { name: string; symbols: string[]; remove: (s: string) => void; disabled?: boolean; verb?: string; note?: (s: string) => string | null }) {
  const t = useTheme(), still = useStill();
  return (
    <View accessibilityLabel={name} style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[2], rowGap: t.space[3] }}>
      {symbols.map((s) => { const n = note?.(s); return (
        <Animated.View key={s} entering={still ? undefined : ZoomIn.duration(t.duration.slow)}>
          <Press disabled={disabled} accessibilityLabel={`${verb} ${s}${n ? `, ${n}` : ""}`} onPress={() => remove(s)} style={{ width: 58, alignItems: "center", gap: t.space[1], padding: t.space[1] }}>
            <CompanyTile symbol={s} size={48} /><T size="cap" weight="600" tone={n ? "text2" : "text"} numberOfLines={1} maxFontSizeMultiplier={1.1}>{s}</T>
            <View style={{ position: "absolute", right: 0, top: 0, width: 20, height: 20, borderRadius: 10, alignItems: "center", justifyContent: "center", backgroundColor: t.c.ink }}><Icon d={ICONS.x} size={12} stroke={3} color={t.c.paper} /></View>
          </Press>
        </Animated.View>); })}
    </View>
  );
}
