// R5, lock the rule and run its test (the web's LockSheet): the rule read back, two ticks, then a hold of 0.9 s, or the same
// lock by a plain tap. The lock is sent once; only the server's answer seals it. While it is being sent nothing closes the
// sheet, so Android's back never leaves it half sent.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import Animated, { ZoomIn } from "react-native-reanimated";
import { HUE_ICONS } from "@kaibot/shared/hueIcons";
import { type Budget, type RuleFields, editable, sentence } from "@kaibot/shared/rules";
import { freeze, freezeError, getRule } from "@kaibot/shared/rulesApi";
import { HOLD_MS, LOCK } from "@kaibot/shared/ruleWords";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { TickLine } from "../ui/Picked";
import { HoldButton } from "../ui/HoldButton";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { Alert, Disclosure, HueIcon, Label, Note, type ViewRef, focusOn } from "./parts";
import { hand, ruleHref, toRules } from "./nav";
import { said } from "@kaibot/shared/writes";

export function LockSheet({ open, onClose, id, name, planSha, planText, fields, why, blocker, budget, ideasTested }: { open: boolean; onClose: () => void; id: string; name: string; planSha: string | null; planText: string | null;
  fields: RuleFields; why: string; blocker: string | null; budget: Budget | null; ideasTested: number | null }) {
  const t = useTheme(), still = useStill(), hue = t.hue("why"), qc = useQueryClient();
  const [a, setA] = useState(false), [b, setB] = useState(false), sent = useRef(false), sealed = useRef<ViewRef>(null);
  const go = useMutation({
    mutationFn: async () => {
      try { return await freeze(id, planSha); }
      catch (e) {
        // "no longer a draft" after a lost answer: the first press locked it. Read it again and go there.
        if ((e as { code?: string })?.code === "55000") {
          const now = await getRule(id).catch(() => null);
          if (now && !editable(now)) return { rule: now, budget: null, already: true as const };
        }
        throw e;
      }
    },
    onSuccess: (r) => { if (r && "already" in r) leave(r, true); },
    onSettled: (r) => { if (!r) sent.current = false; }, // refused or no storage: nothing was used, it may be tried again
  });
  const done = go.data && !("already" in go.data) ? go.data : null;
  /** The locked rule goes into the cache only now: with it the builder gives way to the rule's own page. */
  function leave(r: NonNullable<typeof go.data>, already = false, back = false) {
    onClose();
    const to = r.rule?.id ?? id;
    if (r.rule) qc.setQueryData(["rule", to], r.rule);
    void qc.invalidateQueries({ queryKey: ["rules"] });
    void qc.invalidateQueries({ queryKey: ["rule", id] });
    if (back) { toRules(); return; }
    hand(already ? { alreadyLocked: true } : {});
    router.replace(ruleHref(to) as never);
  }
  const [was, setWas] = useState(open);
  if (open !== was) { setWas(open); if (open) { setA(false); setB(false); } }
  // the message takes the reader's focus, not a button
  useEffect(() => { if (done) focusOn(sealed); }, [done]);
  const ready = a && b && !blocker && !go.isPending && !done;
  const lock = () => { if (!ready || sent.current) return; sent.current = true; go.mutate(); };
  return (
    <Sheet open={open} busy={go.isPending} onClose={() => (done ? leave(done) : onClose())} title={done ? "Locked" : LOCK.title}>
      <View style={{ borderWidth: 1, borderColor: hue.hl, borderRadius: t.radius.row, paddingVertical: t.space[3], paddingHorizontal: t.space[4], marginBottom: done ? t.space[8] : 0 }}>
        <T weight="600">{name}</T><T size="sm">{sentence(fields)}</T>
        {done && <Animated.View entering={still ? undefined : ZoomIn.duration(t.duration.slow)} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
          style={{ position: "absolute", right: -4, bottom: -24, width: 72, height: 72, borderRadius: 36, backgroundColor: hue.h, alignItems: "center", justifyContent: "center" }}><HueIcon name="lock" size={30} color={t.c.bg} /></Animated.View>}
      </View>
      {done ? <>
        <View ref={sealed} accessible accessibilityLiveRegion="polite" style={{ gap: t.space[2] }}><T size="lg" weight="600">{LOCK.done}</T><Note>{LOCK.doneNote(done.budget)}</Note></View>
        <Button full primary label={LOCK.follow} onPress={() => leave(done)} />
        <Button full label={LOCK.back} onPress={() => leave(done, false, true)} />
      </> : <>
        <Note><T size="sm" weight="600">The idea:</T>{` “${why.trim()}”`}</Note>
        {planText && <Disclosure title={LOCK.plan}><Note>{planText}</Note></Disclosure>}
        <Note>{LOCK.judged}</Note>
        <Label>{LOCK.agree}</Label>
        <TickLine on={a} onChange={setA} disabled={go.isPending}>{LOCK.tick1}</TickLine>
        <TickLine on={b} onChange={setB} disabled={go.isPending}>{LOCK.tick2(budget, ideasTested)}</TickLine>
        {go.isError && <Alert>{said(go.error, LOCK.refused(freezeError(go.error)))}</Alert>}
        {go.data === null && <Alert>{LOCK.noStorage}</Alert>}
        {blocker && <Note>{blocker}</Note>}
        <HoldButton ms={HOLD_MS} onHeld={lock} disabled={!ready} label={LOCK.holdLabel} words={go.isPending ? LOCK.busy : LOCK.hold} holding={LOCK.holding} icon={HUE_ICONS.lock} hue={hue} />
        <Button full primary={ready} label={go.isPending ? LOCK.busy : LOCK.without} disabled={!ready} onPress={lock} />
        <Button full label={LOCK.keep} disabled={go.isPending} onPress={onClose} />
        {(!a || !b) && !blocker && <Note>{LOCK.tickBoth}</Note>}
      </>}
    </Sheet>
  );
}
