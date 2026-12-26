// Accepting a difference between the books and the broker (the web's components/ReconcileAccept.tsx): the same hook
// (lib/useReconcile.ts) decides what may be sent and when; a reason and a tick for the numbers on screen come first.
import { View } from "react-native";
import { REASON_MAX, type ReconState, unreadText } from "@kaibot/shared/reconcile";
import { RECON_WORDS, useReconcile } from "@kaibot/shared/useReconcile";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { TickLine } from "../ui/Picked";
import { Field } from "../ui/Field";
import { KV } from "../ui/KV";
import { T } from "../ui/Text";

export function Reconcile({ state, unread = [], engineLive, lost = false, waiting }: { state: ReconState; /** this page has lost sight of the engine: not known, not off */ lost?: boolean; /** stocks with an order not read yet (lib/reconcile unreadIn) */ unread?: string[]; engineLive: boolean; waiting: boolean }) {
  const t = useTheme(), r = useReconcile(state, engineLive, waiting);
  if (state.ok) return <><T>{RECON_WORDS.agree(state.ts)}</T><T tone="text2">{RECON_WORDS.how}</T></>;
  return (
    <>
      <T><T weight="600">{RECON_WORDS.stopped[0]}</T>{RECON_WORDS.stopped[1]}</T>
      {r.refused && <T tone="down" accessibilityRole="alert">{r.refused}</T>}
      {r.views.map((v, i) => (
        <View key={`${v.head}-${i}`} style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, padding: t.space[4], gap: t.space[1] }}>
          <T weight="600">{v.head}</T>
          {v.rows.map(([k, x], j) => <KV key={k} k={k} first={!j}>{x}</KV>)}
          {v.note ? <T size="sm" tone="text2">{v.note}</T> : null}
        </View>
      ))}
      {r.more && <T tone="text2">{r.more}</T>}
      <T size="sm" tone="text2">{r.seen}</T>
      {unread.length ? <T tone="amber">{unreadText(unread)}</T> : null}
      {r.can && (
        <View style={{ gap: t.space[3] }}>
          <T size="lg" weight="600" accessibilityRole="header">{r.head}</T>
          {r.unbooked.length ? <T>{RECON_WORDS.decide}</T> : (
            <>
              <T>{RECON_WORDS.means(r.gaps)}<T weight="600">{RECON_WORDS.buying}</T>{RECON_WORDS.after(r.some)}</T>
              <T>{RECON_WORDS.only}</T>
            </>
          )}
          {r.unbooked.map((d) => (
            <View key={d.coid!} accessibilityRole="radiogroup" accessibilityLabel={d.symbol ?? undefined}>
              <T weight="600">{d.symbol}</T>
              {(["book", "accept"] as const).map((a) => <TickLine key={a} radio on={(r.choice[d.coid!] ?? "book") === a} disabled={r.sent} onChange={() => r.setChoice((c) => ({ ...c, [d.coid!]: a }))}>{RECON_WORDS[a]}</TickLine>)}
            </View>
          ))}
          <Field label={r.unbooked.length ? RECON_WORDS.whyBook : RECON_WORDS.whyDiffer} value={r.reason} onChangeText={r.setReason} maxLength={REASON_MAX} editable={!r.sent}
            placeholder={r.unbooked.length ? RECON_WORDS.egBook : RECON_WORDS.egDiffer} />
          <TickLine on={r.checked} disabled={r.sent} onChange={r.tick}>{RECON_WORDS.compared}</TickLine>
          {!engineLive && <T tone="text2">{lost ? RECON_WORDS.lost : RECON_WORDS.off}</T>}
          <Button full primary label={r.busy ? RECON_WORDS.sending : r.unbooked.length ? RECON_WORDS.sendBook : RECON_WORDS.sendAccept} disabled={!r.ready} busy={r.busy} onPress={r.send} />
          {r.error && <T tone="down" accessibilityRole="alert">{r.error}</T>}
          {r.sent && <T accessibilityLiveRegion="polite">{RECON_WORDS.sent}</T>}
        </View>
      )}
    </>
  );
}
