// Starting a paper run from a profile (F1 #1911, F2 #1912): find or save the profile of that kind
// (kb_profile_save, always a new profile: see profileFor), then queue the run with it (kb_new_run with p_profile). On an older server without profiles
// (kb_profile_capabilities missing) only kaibo default can start, through the 3-argument kb_new_run at Balanced, as
// before profiles: that is exactly what kaibo default is. One idempotency key per intent (W6-2, #1576).
import { NAME } from "../brand/brand";
import { mayHaveArrived, refusal } from "../lib/errorwords";
import { keyUsed, runRefused } from "../lib/runname";
import { whyRefused } from "../lib/runrefusal";
import { serverNow } from "../lib/serverclock";
import { refusedBy } from "../lib/writes";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type Level, type Overview } from "../lib/api";
import { lastingKeys } from "../lib/intentkey";
import { askHeld, pendingNewRun, replacesOf, runInProgress } from "../lib/startrun";
import { PK, profilesRpc } from "./rpc";
import type { Capabilities, Profile, ProfileKind, Settings, SideRun } from "./types";
import { CARD } from "./cards";
import { profileErrorWords } from "./errors";
import { sideKnown } from "./side";

export type RunRole = "main" | "side";
export interface StartIntent { kind: ProfileKind; settings: Settings; amount: number; role: RunRole;
  /** a profile already saved (the Custom wizard's Review, its dashboard): start it as it is, nothing is saved again */
  profileId?: number }

/** The settings a kind may send: exactly the keys it exposes (contract: default sends {}). */
export const ALLOWED: Record<ProfileKind, string[] | null> = { default: [], guided: ["level"], flexible: ["level", "market_filter"], custom: null };

/** Only the whitelisted keys of a kind (Custom: every key). */
export function onlyAllowed(kind: ProfileKind, s: Settings): Settings {
  const keys = ALLOWED[kind];
  if (!keys) return { ...s };
  return Object.fromEntries(Object.entries(s).filter(([k]) => keys.includes(k)));
}

const same = (a: Settings, b: Settings) => {
  const ka = Object.keys(a).sort(), kb = Object.keys(b).sort();
  return ka.length === kb.length && ka.every((k, i) => k === kb[i] && JSON.stringify(a[k]) === JSON.stringify(b[k]));
};

/** The saved profile a start may use as it is, or null (then a new one is saved). A start NEVER saves settings onto an
 *  existing profile: a run plays its profile's newest version, and kb_profile_save queues a level change for the run
 *  that uses it (0103), so trying Guided at Hunter as a side run would have changed the main run's level. Only a profile
 *  with exactly these settings is reused, and never one that another run is playing. */
export function profileFor(list: readonly Profile[], kind: ProfileKind, settings: Settings, role: RunRole, sides: readonly SideRun[] = []): Profile | null {
  const onSide = new Set(sides.filter((s) => s.status === "active").map((s) => s.profile.id));
  return list.find((p) => p.kind === kind && same(p.settings, settings) && !onSide.has(p.id) && (role === "main" || p.active_run_id === null)) ?? null;
}

/** A name no saved profile has yet: "Guided", then "Guided 2" (names are unique, case ignored: 23505). */
export function freeName(base: string, list: readonly Profile[]): string {
  const taken = new Set(list.map((p) => p.name.trim().toLowerCase()));
  let name = base;
  for (let n = 2; taken.has(name.toLowerCase()); n++) name = `${base} ${n}`;
  return name;
}

/** Whether side runs exist on this server (#1910 sets `side_runs: true`). */
export const sideRunsLive = (caps: Capabilities | null | undefined) => caps?.side_runs === true;

/** `go`, but only while the page is still open: a late answer never takes the owner away from where they went meanwhile. It
 *  is the page's latest `go`, not the one of the press. */
export function useWhileOpen<A extends unknown[]>(go: (...a: A) => void) {
  const open = useRef(true), now = useRef(go);
  now.current = go;
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);
  return (...a: A) => { if (open.current) now.current(...a); };
}

/** A main run sent from here ({@link SentRun}), for the page that says so while there is no run yet (useFirstRun.ts). */
export const SENT_KEY = ["newRunSent"];
/** `ts` on the server's clock, for words; `at` on this device's, against the answers' times */
export interface SentRun { ts: string; at: number }

/** The starts whose answer never came. Outside the page, like `lastingKeys`: leaving the page does not settle them. */
const unanswered = new Set<string>();

export function useProfileStart(whenDone: () => void) {
  const onDone = useWhileOpen(whenDone);
  const qc = useQueryClient();
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 });
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, retry: false });
  const current = runInProgress(runs.data);
  /** the list answered: only then "no run in progress" is true, and a main run sells nothing */
  const runsKnown = !!runs.data && !runs.isError, replaces = replacesOf(runs.data, runs.isError);
  const book = useQuery({ queryKey: ["book", current?.id], queryFn: () => api.book(current!.id), enabled: !!current, retry: false });
  const { held, since, fresh } = askHeld(book.data, qc.getQueryData<Overview>(["overview", current?.id])?.ledger, new Date(serverNow()));
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: false, staleTime: 60_000 });
  const waiting = pendingNewRun(health.data?.pending_commands);
  const keys = lastingKeys; // the same start keeps its key when the page was left before an answer came

  /** the run in progress holds something this page can't read (a failed read, or no close booked yet) */
  const unread = !!current && !held && !book.isPending;

  // #1335 g: starting over, the pot starts from the current pot (rounded to $500). #1971: when that can't be read, from
  // the amount the run started with; with no run in progress the field is empty (null). Never an amount nobody chose,
  // and never over one that was typed.
  const [amount, setPot] = useState<number | null>(null);
  const [set, setSet] = useState(false);
  const setAmount = (v: number | null) => { setSet(true); setPot(v); };
  const from = held?.pot ? Math.round(held.pot / 500) * 500 : current && !book.isPending ? current.amount_usd : null;
  useEffect(() => {
    if (set || !from) return;
    setSet(true);
    setPot(Math.min(100000, Math.max(1000, from)));
  }, [from, set]);

  const start = useMutation({
    mutationFn: async (v: StartIntent) => {
      const settings = onlyAllowed(v.kind, v.settings);
      const intent = { kind: v.kind, settings, amount: v.amount, profile: v.profileId ?? null } as Record<string, unknown>;
      if (v.role === "side" && !sideRunsLive(caps.data)) throw new Error("side runs are not available yet");
      if (!caps.data && v.kind !== "default") throw new Error(`this profile arrives with the next ${NAME} release`);
      try {
        // 0111: the new main run names the one it replaces, as this page shows it. Not known is not "none"
        if (v.role === "main" && replaces === null) throw refusal(whyRefused("run_unreadable"));
        // a start without an answer that did start, and that run is over since: this press means a new one (R44-WEB-3). Should a run be in progress all the same, the server refuses it by its name
        if (v.role === "main" && replaces === "none" && unanswered.has(JSON.stringify([v.role, intent]))
          && (await Promise.resolve().then(() => api.commandResult(keys.key("new_run", intent))).catch(() => null))?.state === "done") keys.done("new_run", intent);
        const name = () => keys.named("new_run", intent, replaces!);
        if (!caps.data) { const [idem, was] = name(); return await api.newRun(v.amount, "balanced", idem, was); }
        let id = v.profileId ?? null;
        if (id === null) {
          // read now, not from the cache: a stale or missing list would pick a profile in use, or a name already taken
          const all = await qc.fetchQuery({ queryKey: PK.list, queryFn: profilesRpc.list, retry: false, staleTime: 0, networkMode: "always" });
          if (!all) throw new Error("the profiles are not in the database yet");
          const sides = sideKnown(caps.data) ? await qc.fetchQuery({ queryKey: PK.sides, queryFn: profilesRpc.sideList, retry: false, staleTime: 0, networkMode: "always" }) : [];
          const found = profileFor(all, v.kind, settings, v.role, sides ?? []);
          const p = found ?? await profilesRpc.save({ id: null, kind: v.kind, name: freeName(CARD[v.kind].title, all), settings, idem: keys.key("profile_save", { ...intent, role: v.role }) });
          if (!p) throw new Error("the profiles are not in the database yet");
          id = p.id;
        }
        // a side run is simulated each evening next to the main run, never sent to Alpaca; the main run stays as it is
        const [idem, was] = v.role === "side" ? [keys.key("side_start", intent), null] : name();
        const side = async (key: string) => profilesRpc.sideStart(id!, v.amount, key);
        // the key of a start whose answer was lost: that side run is over since, so this press means a new one
        const again = async (was: SideRun | null) => { if (!was?.status || was.status === "active") return was; keys.done("side_start", intent); return side(keys.key("side_start", intent)); };
        const r = was === null ? await again(await side(idem)) : await profilesRpc.newRun(v.amount, null, idem, id, was);
        if (!r) throw new Error(v.role === "side" ? "side runs are not in the database yet" : "starting a run with a profile is not in the database yet");
        return r;
      } catch (e) {
        // a press without an answer may have started the run: a later no for the same start does not say that it was not
        const no = refusedBy(e), k = JSON.stringify([v.role, intent]);
        if (mayHaveArrived(e)) unanswered.add(k);
        // refused for its run: nothing of this start was queued, an earlier press of it included (the server knows its key),
        // so the next press is a new one, for the run shown then
        if (runRefused(e)) { keys.done("new_run", intent); if (!keyUsed(e)) unanswered.delete(k); void qc.invalidateQueries({ queryKey: ["runs"] }); void qc.invalidateQueries({ queryKey: ["health"] }); }
        throw no && !unanswered.has(k) ? refusal(profileErrorWords(e)) : new Error(profileErrorWords(e));
      }
    },
    onSuccess: (_r, v) => {
      const intent = { kind: v.kind, settings: onlyAllowed(v.kind, v.settings), amount: v.amount, profile: v.profileId ?? null } as Record<string, unknown>;
      unanswered.delete(JSON.stringify([v.role, intent]));
      keys.done("new_run", intent); keys.done("profile_save", { ...intent, role: v.role }); keys.done("side_start", intent);
      if (v.role === "main") qc.setQueryData<SentRun>(SENT_KEY, { ts: new Date(serverNow()).toISOString(), at: Date.now() });
      void qc.invalidateQueries();
      onDone();
    },
  });

  /** Start a saved profile (main: kb_new_run with p_profile; side: kb_side_run_start). Save it, nets off confirmed with
   *  "turn off", through kb_profile_save first: kb_new_run takes no confirmation. */
  const startSaved = (profileId: number, kind: ProfileKind, role: RunRole) => { if (amount !== null) start.mutate({ kind, settings: {}, amount, role, profileId }); };
  return { startSaved, caps, runs, runsKnown, current, book, held, since, fresh, unread, health, waiting, amount, setAmount, start,
    /** the profiles API answered: every kind may be chosen */
    profilesLive: !!caps.data, sideLive: sideRunsLive(caps.data) };
}

export type ProfileStart = ReturnType<typeof useProfileStart>;
export type { Level };
