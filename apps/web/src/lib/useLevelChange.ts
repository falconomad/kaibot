// The level of a run and how it is changed (R1, R2 of the Rule page), for the web and the native app alike: which way the
// change goes (the run's profile or the set_level command), one key per intent, and the receipt from "sent" to "applied".
// React only; `./api` is each app's own client. No component here.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { PK, profilesRpc } from "../profiles/rpc";
import { profileRefusal } from "../profiles/errors";
import { levelChangeVia } from "../profiles/levelchange";
import { api, type Level, type Overview, type Run } from "./api";
import { levelPlan } from "./derive";
import { couldNot, mayHaveArrived, refusal, writeFailed } from "./errorwords";
import { clock } from "./fmt";
import { intentKeys } from "./intentkey";
import { NOT_APPLIED_AFTER_MS, receiptText, scheduledText, type ReceiptStep } from "./rule";

type Sent = { level: Level; at: number; doneAt: number | null };

export function useLevelChange({ run, overview, offline, onSent }: { run: Run; overview: Overview; offline: boolean; /** the command was accepted: the sheet and the undo question close */ onSent: () => void }) {
  const qc = useQueryClient();
  const plan = levelPlan(run, overview.segments);
  const current: Level = plan.current ?? run.level ?? "balanced";
  const [sent, setSent] = useState<Sent | null>(null);
  const keys = useRef(intentKeys()).current;
  // F2 (#1912): a run started from a profile changes its level by saving the profile (kb_profile_save, which queues the
  // set_level for the run); a run from before profiles keeps the set_level command. kaibo default keeps Balanced.
  const rp = useQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), retry: false, staleTime: 60_000 });
  const via = levelChangeVia(rp.data);
  const cmd = useMutation({
    mutationFn: async (level: Level) => {
      // the run's profile may still be loading: ask before choosing the way, never send set_level past a profile
      const way = levelChangeVia(rp.data !== undefined ? rp.data : await qc.fetchQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), retry: false, networkMode: "always" }));
      if (way.kind === "locked" || way.kind === "settings") throw refusal("this run's level is set by its profile");
      if (way.kind === "profile") {
        const p = way.profile;
        const r = await profilesRpc.save({ id: p.id, kind: p.kind, name: p.name, settings: { ...p.current.settings, level },
          idem: keys.key("set_level", { level, profile: p.id }), baseVersion: p.current_version })
          .catch((e: unknown) => { throw profileRefusal(e); });
        if (!r) throw refusal("the profiles are not in the database yet");
        return r;
      }
      return api.command("set_level", { level }, keys.key("set_level", { level }));
    },
    onSuccess: (_r, level) => {
      keys.done("set_level", { level }); if (rp.data?.profile) keys.done("set_level", { level, profile: rp.data.profile.id });
      void qc.invalidateQueries({ queryKey: PK.run(run.id) });
      setSent({ level, at: Date.now(), doneAt: null });
      onSent();
      void qc.invalidateQueries({ queryKey: ["overview"] });
    },
    // it may be on its way all the same: read the level again
    onError: (e) => { if (mayHaveArrived(e)) { void qc.invalidateQueries({ queryKey: PK.run(run.id) }); void qc.invalidateQueries({ queryKey: ["overview"] }); } },
  });
  const pending = overview.pending_commands.some((p) => p.kind === "set_level");
  // the receipt: sent -> applied once the engine has taken the command off the queue
  // applied: the engine took it off the queue and the run's segments show it (not merely "no answer yet" before the
  // overview is read again)
  const shows = sent !== null && (plan.next?.level ?? plan.current ?? run.level) === sent.level;
  useEffect(() => {
    if (sent && sent.doneAt === null && !pending && !cmd.isPending && shows) {
      const t = setTimeout(() => setSent((s) => (s && s.doneAt === null ? { ...s, doneAt: Date.now() } : s)), 0);
      return () => clearTimeout(t);
    }
  }, [sent, pending, cmd.isPending, shows]);
  // W6-12 (#1598): the engine took the command off its queue and, a minute on, the run's levels still do not show it
  const refused = !!sent && sent.doneAt === null && !pending && !cmd.isPending && !shows && Date.now() - sent.at > NOT_APPLIED_AFTER_MS;
  const step: ReceiptStep | null = !sent ? null : sent.doneAt !== null ? "applied" : refused ? "not_applied" : offline ? "offline" : "sent";
  const scheduled = plan.next ? scheduledText(current, plan.next) : null;
  const receipt = step ? receiptText(step, clock(new Date(step === "applied" ? sent!.doneAt! : sent!.at)), scheduled) : null;
  return { plan, current, via, cmd, pending, sent, step, scheduled, receipt,
    failed: cmd.isError ? writeFailed(cmd.error, couldNot("Not sent", cmd.error)) : null };
}
