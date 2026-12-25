// Settings, "Notifications" (the web's components/PushCard.tsx, the same kinds and words). In the native app only an
// installed Android app can get them for free (src/notify.ts); an iPhone and Expo Go say where they do come: the web app
// on the Home Screen. Every device can be taken off the list from here, whichever phone this is.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Linking, TextInput, View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { couldNot } from "@kaibot/shared/errorwords";
import { clock, dateWord } from "@kaibot/shared/fmt";
import { CATEGORIES, DEFAULT_CATEGORIES, MANY_ORDERS, OFF_REMOVED, PUSH_DRY_RUN, PUSH_NOTE, PUSH_NOT_SET_UP, QUIET_NOTE, SENT_WORDS, pushService, quietLabel, quietProblem, savedWords } from "@kaibot/shared/pushkinds";
import { type Prefs, type Where, save, saved, turnOff, turnOn, where } from "../notify";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { MAX_SCALE, T } from "../ui/Text";
import { CardHead } from "../ui/Tile";
import { ToggleRow } from "../ui/Toggle";
import { face, fontBox } from "../ui/platform";
import { api } from "../webapi";

export const WHY_NOT: Record<Exclude<Where, "ok">, string> = {
  iphone: `On an iPhone, notifications come from the web app of ${NAME}, not from this one: Apple delivers them to an app like this only for a paid developer account. Open ${NAME} in Safari, add it to the Home Screen, open it from that icon, and turn them on there under Settings. This app works the same without them.`,
  "expo-go": `In Expo Go an Android phone gets no notifications. They work in the installed app (the APK), or in the web app of ${NAME}.`,
  "no-project": `This copy of the app was made without a notification service, so it cannot get any. The web app of ${NAME} can. How to add it: apps/mobile/README.md.`,
};
const DENIED = `Notifications are blocked for this app. On this phone: Settings > Apps > ${NAME} > Notifications. Then come back here.`;
const when = (iso: string) => `${dateWord(iso)}, ${clock(iso)}`;

export function NotificationsCard() {
  const t = useTheme(), qc = useQueryClient(), can = where(), [mine, setMine] = useState(() => saved());
  const status = useQuery({ queryKey: ["notify-status", mine?.endpoint ?? null], queryFn: () => api.notifyStatus(mine?.endpoint ?? null), retry: false });
  const [cats, setCats] = useState<string[]>(mine?.categories ?? [...DEFAULT_CATEGORIES]), [quiet, setQuiet] = useState(!!mine?.quietFrom);
  const [from, setFrom] = useState(mine?.quietFrom ?? "22:00"), [until, setUntil] = useState(mine?.quietUntil ?? "07:00");
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);
  const devices = status.data?.devices ?? [], on = !!mine && devices.some((d) => d.endpoint === mine.endpoint && d.active);
  const lost = !!mine && !on && status.isSuccess && !status.isFetching && !!status.data, listed = devices.some((d) => d.endpoint === mine?.endpoint), times = quietProblem(quiet, from, until);

  /** One action at a time; whatever it does, the list is read again. */
  const run = async (what: string, f: () => Promise<{ text: string; ok: boolean }>) => {
    if (busy) return;
    setBusy(true); setMsg(null);
    try { setMsg(await f()); } catch (e) { setMsg({ text: couldNot(`Couldn't ${what}`, e, "phone"), ok: false }); }
    setMine(saved()); setBusy(false);
    void qc.invalidateQueries({ queryKey: ["notify-status"] });
  };
  const prefs = (): Prefs => ({ categories: cats, quietFrom: quiet ? from : null, quietUntil: quiet ? until : null });
  const start = () => run("turn notifications on", async () => {
    const r = await turnOn(prefs());
    return r.ok ? { text: "Notifications are on for this device. Send a test to see one arrive.", ok: true }
      : { text: r.why === "denied" ? DENIED : r.why === "not-set-up" ? PUSH_NOT_SET_UP : couldNot("Couldn't turn notifications on", r.message ?? "the phone gave no address", "phone"), ok: false };
  });
  const remove = (endpoint: string) => run("remove it", async () => {
    if (endpoint === mine?.endpoint) { await turnOff(); return { text: "Notifications are off for this device.", ok: true }; }
    await api.notifyUnsubscribe(endpoint);
    return { text: "That device no longer gets notifications.", ok: true };
  });

  let body;
  if (status.isPending) body = <T tone="text2">Checking…</T>;
  else if (status.isError) body = <T tone="down" accessibilityRole="alert">{couldNot("Couldn't read the notification settings", status.error, "phone")}</T>;
  else if (!status.data) body = <T tone="text2">{PUSH_NOT_SET_UP}</T>;
  else body = (
    <>
      {can === "ok" ? (
        <>
          <T size="sm" tone="text2">{PUSH_NOTE}</T>
          {status.data.dry_run && <T size="sm" tone="text2">{PUSH_DRY_RUN}</T>}
          <T size="cap" caps tone="text3" accessibilityRole="header">Tell me</T>
          {CATEGORIES.map((c) => <ToggleRow key={c.id} label={c.label} sub={c.hint} on={cats.includes(c.id)} disabled={busy} onChange={() => setCats((x) => (x.includes(c.id) ? x.filter((y) => y !== c.id) : [...x, c.id]))} />)}
          {cats.includes("order") && <T size="cap" tone="text2">{MANY_ORDERS}</T>}
          <ToggleRow label={quietLabel(cats)} on={quiet} disabled={busy} onChange={setQuiet} />
          {quiet && <>
            <View style={{ flexDirection: "row", gap: t.space[3] }}><Time label="From" value={from} onChange={setFrom} /><Time label="until" value={until} onChange={setUntil} /></View>
            <T size="cap" tone={times ? "down" : "text2"}>{times ?? QUIET_NOTE}</T>
          </>}
          {lost && <T tone="amber" accessibilityRole="alert"><T weight="600" tone="amber">Notifications are off on this device.</T>{` They were on, but ${listed ? `the phone no longer accepts them for ${NAME}` : OFF_REMOVED}. Nothing arrives here until you turn them on again.`}</T>}
          {on ? <>
            <Button full primary label="Save" disabled={busy || !!times} onPress={() => void run("save", async () => { await save(prefs()); return { text: savedWords(cats), ok: true }; })} />
            <Button full label="Send test notification" disabled={busy} onPress={() => void run("send a test", async () => ((await api.notifyTest(mine!.endpoint))?.ok
              ? { text: "Test sent. It should arrive within a minute.", ok: true } : { text: "No device to send to: turn notifications on first.", ok: false }))} />
            <Button full label="Turn off on this device" disabled={busy} onPress={() => void remove(mine!.endpoint)} />
          </> : <Button full primary label={busy ? "Turning on…" : "Turn on for this device"} disabled={busy || !cats.length || !!times} onPress={() => void start()} />}
        </>
      ) : <T>{WHY_NOT[can]}</T>}
      {msg && <T tone={msg.ok ? "up" : "down"} accessibilityRole={msg.ok ? "text" : "alert"} accessibilityLiveRegion="polite">{msg.text}</T>}
      {msg?.text === DENIED && <Button small label="Open this phone's settings" onPress={() => void Linking.openSettings()} />}
      {devices.map((d) => {
        const via = pushService(d.endpoint, d.channel), name = d.device ?? "A device", here = d.endpoint === mine?.endpoint;
        return (
          <View key={d.endpoint} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: t.space[2] }}>
            <T size="sm" tone="text2" style={{ flex: 1, minWidth: 180 }}>
              <T size="sm" weight="600">{name}</T>{here ? " (this one)" : ""}{d.channel === "expo" ? " · app" : ""}{` · added ${when(d.created_at)}`}
              {!d.active ? " · off (the phone no longer accepts them)" : d.last_ok ? ` · last delivered ${when(d.last_ok)}` : " · nothing delivered yet"}
              {via.known ? ` · via ${via.name}` : <T size="sm" tone="down">{` · via ${via.name}: not a browser's push service. If you did not add this device, remove it.`}</T>}
            </T>
            {d.active && <Button small label="Remove" disabled={busy} accessibilityLabel={`Remove ${name}${here ? " (this one)" : ""}, via ${via.name}`} onPress={() => void remove(d.endpoint)} />}
          </View>
        );
      })}
      {on && status.data.recent.length > 0 && <>
        <T size="sm" tone="text2" accessibilityRole="header">Last notifications to this device</T>
        {status.data.recent.slice(0, 10).map((m, i) => <T key={i} size="cap">{m.title}<T size="cap" tone="text2">{` · ${when(m.created_at)} · ${(SENT_WORDS as Record<string, string>)[m.status] ?? m.status}`}</T></T>)}
      </>}
    </>
  );
  return (
    <Card style={{ gap: t.space[3] }}>
      <CardHead icon="bell" tone="violet">Notifications</CardHead>
      {body}
    </Card>
  );
}
function Time({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
      <T accessible={false} importantForAccessibility="no">{label}</T>
      <TextInput accessibilityLabel={`Quiet hours ${label.toLowerCase()}`} value={value} onChangeText={(v) => onChange(v.replace(/^(\d\d)(\d)$/, "$1:$2"))} keyboardType="numbers-and-punctuation" maxLength={5} maxFontSizeMultiplier={MAX_SCALE} keyboardAppearance={t.scheme}
        style={[fontBox, { minHeight: 48, minWidth: 88, paddingHorizontal: t.space[3], borderRadius: t.radius.input, borderWidth: 1, borderColor: t.c.control, backgroundColor: t.c.surface, color: t.c.text, fontSize: t.type.md, fontFamily: face("400"), textAlign: "center" }]} />
    </View>
  );
}
