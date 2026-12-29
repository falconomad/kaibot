// The level of a run and how it is changed (R1, R2 of the Rule page), for the web and the native app alike: which way the
// change goes (the run's profile or the set_level command), one key per intent, and the receipt from "sent" to "applied".
// React only; `./api` is each app's own client. No component here.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { PK, profilesRpc } from "../profiles/rpc";
import { profileRefusal } from "../profiles/errors";
import { levelChangeVia } from "../profiles/levelchange";
import { useOutcome } from "./commandresult";
import { forRun, runRefused } from "./runname";
import { whyRefused } from "./runrefusal";
import { api, type Level, type Overview, type Run } from "./api";
import { levelPlan } from "./derive";
import { couldNot, refusal, writeFailed } from "./errorwords";
import { clock } from "./fmt";
import { intentKeys } from "./intentkey";
import { NOT_APPLIED_AFTER_MS, receiptText, scheduledText, type ReceiptStep } from "./rule";

type Sent = { level: Level; at: number; doneAt: number | null; /** the queued command's key; null: none is known */ key: string | null };

export function useLevelChange({ run, overview, offline, lost = false, onSent }: { run: Run; overview: Overview; offline: boolean; /** nothing newer than the last answer is known here: neither "not running" nor "refused" */ lost?: boolean; /** the command was accepted: the sheet and the undo question close */ onSent: () => void }) {
  const qc = useQueryClient();
  const plan = levelPlan(run, overview.segments);
  const current: Level = plan.current ?? run.level ?? "balanced";
  const [sent, setSent] = useState<Sent | null>(null);
  const keys = useRef(intentKeys()).current, asked = useRef<Level | null>(null);
  // F2 (#1912): a run started from a profile changes its level by saving the profile (kb_profile_save, which queues the
  // set_level for the run); a run from before profiles keeps the set_level command. kaibo default keeps Balanced.
  const rp = useQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), retry: false, staleTime: 60_000 });
  const via = levelChangeVia(rp.data);
  const reload = () => { for (const queryKey of [PK.run(run.id), ["overview"], ["runs"]]) void qc.invalidateQueries({ queryKey }); };
  // the engine looks at the run again when it takes the command: its no takes the place of the receipt
  const { no } = useOutcome(sent && sent.key && sent.doneAt === null ? { key: sent.key, at: sent.at } : null, run.id);
  /** The save queued no level change (R1-DATABASE-2). Its key when an earlier try of the same press did, null when the run
   *  is at the level or a change to it waits; otherwise a no: the profile has the level, the run does not. */
  const waiting = async (level: Level, idem: string): Promise<string | null> => {
    const key = `profile:${idem}`, before = await api.commandResult(key).catch(() => null);
    if (before && before.state !== "unknown") return key;
    const o = await api.overview(run.id).catch(() => overview), at = levelPlan(run, o.segments);
    if ((at.next?.level ?? at.current) === level || o.pending_commands.some((p) => p.kind === "set_level" && p.payload?.level === level)) return null;
    throw refusal("this level is saved in the rule, but the run is not at it. Choose another level first, then this one again");
  };
  useEffect(() => { keys.clear(); }, [current]); // eslint-disable-line react-hooks/exhaustive-deps -- the run is at another level: what was asked before is over
  const cmd = useMutation({
    mutationFn: async (level: Level) => {
      if (asked.current !== level) keys.clear(); // another level since: the same level later is a new change (R44-WEB-1)
      asked.current = level;
      // the run's profile may still be loading: ask before choosing the way, never send set_level past a profile
      const way = levelChangeVia(rp.data !== undefined ? rp.data : await qc.fetchQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), retry: false, networkMode: "always" }));
      if (way.kind === "locked" || way.kind === "settings") throw refusal("this run's level is set by its profile");
      if (way.kind === "profile") {
        const p = way.profile;
        // the server names the run that plays the profile now (0111): it must be the one on this screen
        const all = await qc.fetchQuery({ queryKey: PK.list, queryFn: profilesRpc.list, retry: false, staleTime: 0, networkMode: "always" }).catch(() => []);
        const now = all?.find((x) => x.id === p.id);
        if (all && now?.active_run_id !== run.id) throw refusal(whyRefused(now ? "run_changed" : "run_unreadable"));
        const r = await profilesRpc.save({ id: p.id, kind: p.kind, name: p.name, settings: { ...p.current.settings, level },
          idem: keys.key("set_level", { level, profile: p.id }), baseVersion: p.current_version })
          .catch((e: unknown) => { throw profileRefusal(e); });
        if (!r) throw refusal("the profiles are not in the database yet");
        // nothing was queued by this save: only say "sent" when it is on its way all the same, or the run is at the level
        if (r.level_change_queued === false && !r.level_command) return waiting(level, keys.key("set_level", { level, profile: p.id })).catch((e: unknown) => { keys.done("set_level", { level, profile: p.id }); throw e; });
        return r.level_command ?? null;
      }
      const intent = { level, run: run.id }, key = keys.key("set_level", intent);
      await api.command("set_level", { level, ...forRun(run.id) }, key).catch((e: unknown) => { if (!runRefused(e)) throw e; keys.done("set_level", intent); throw profileRefusal(e); });
      return key;
    },
    onMutate: () => { if (no) setSent(null); }, // the engine's no belongs to the change before this one
    onSuccess: (key, level) => {
      keys.done("set_level", { level, run: run.id }); if (rp.data?.profile) keys.done("set_level", { level, profile: rp.data.profile.id });
      void qc.invalidateQueries({ queryKey: PK.run(run.id) });
      setSent({ level, at: Date.now(), doneAt: null, key });
      onSent();
      void qc.invalidateQueries({ queryKey: ["overview"] });
    },
    // it may be on its way all the same, or it was refused because another run is in progress: read what is true now
    onError: () => { reload(); },
  });
  useEffect(() => { if (no) { void qc.invalidateQueries({ queryKey: ["overview"] }); void qc.invalidateQueries({ queryKey: ["runs"] }); } }, [no, qc]);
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
  const refused = !lost && !!sent && sent.doneAt === null && !pending && !cmd.isPending && !shows && Date.now() - sent.at > NOT_APPLIED_AFTER_MS;
  const step: ReceiptStep | null = !sent || no ? null : sent.doneAt !== null ? "applied" : refused ? "not_applied" : offline && !lost ? "offline" : "sent";
  const scheduled = plan.next ? scheduledText(current, plan.next) : null;
  const receipt = step ? receiptText(step, clock(new Date(step === "applied" ? sent!.doneAt! : sent!.at)), scheduled) : null;
  return { plan, current, via, cmd, pending, sent, step, scheduled, receipt,
    failed: cmd.isError ? writeFailed(cmd.error, couldNot("Not sent", cmd.error)) : no };
}
