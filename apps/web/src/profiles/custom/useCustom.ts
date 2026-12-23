// The Custom draft and its save (#1913), shared by the wizard and the dashboard. Nothing is saved until "Save": a net
// switched off only changes the draft. A save with any net off goes through the typed confirmation first; the server
// checks the same words (KB428) and writes the events (profile_saved, safety_net_off / on).
import { useMemo, useRef, useState } from "react";
import { newKey } from "../../lib/intentkey";
import { NOT_SENT, refusedBy } from "../../lib/writes";
import type { Capabilities, Json, ProfileField, SaveResult, Settings } from "./contract";
import { crossErrors, customKeys, defaultFor, effective, fieldMap, levelOf, netsOff, payload, refusal } from "./model";
import { profilesRpc } from "./profilesRpc";

export type SaveState =
  | { kind: "idle" } | { kind: "confirm" } | { kind: "saving" }
  | { kind: "saved"; version: number; changed: boolean }
  | { kind: "refused"; text: string; key: string | null };

/** The answer to a save was lost: it may be stored. The next press is the same save, so it can never be a second version. */
export const NO_ANSWER_SAVE = "No answer came: the profile may already be saved. Press Save again; the same save is never stored twice.";
export const NOT_YET = "Saving a profile needs a database update that isn't applied yet. Nothing was saved.";

export function useCustom(caps: Capabilities, start: Settings, opts: { id: number | null; name: string; baseVersion: number | null; onSaved: (r: SaveResult) => void }) {
  const [draft, setDraft] = useState<Settings>(start);
  const [bad, setBad] = useState<Record<string, boolean>>({});
  const [state, setState] = useState<SaveState>({ kind: "idle" });
  /** the save that got no answer yet, and what it held: an edit makes the next one another save (W10-2) */
  const idem = useRef<{ key: string; what: string } | null>(null);
  const eff = useMemo(() => effective(caps, draft), [caps, draft]);
  const off = useMemo(() => netsOff(caps, eff), [caps, eff]);
  const map = useMemo(() => fieldMap(caps), [caps]);
  const cross = crossErrors(eff);
  const server: Record<string, string> = state.kind === "refused" && state.key ? { [state.key]: state.text } : {};
  const errors: Record<string, string> = { ...cross, ...server };
  const blocked = Object.values(bad).some(Boolean) || Object.keys(cross).length > 0;

  const set = (key: string, v: Json) => {
    setDraft((d) => ({ ...d, [key]: v }));
    if (state.kind !== "saving") setState({ kind: "idle" });
  };
  const setMany = (vals: Settings) => {
    setDraft((d) => ({ ...d, ...vals }));
    if (state.kind !== "saving") setState({ kind: "idle" });
  };
  const invalid = (key: string, b: boolean) => setBad((x) => (x[key] === b ? x : { ...x, [key]: b }));
  /** "Keep the nets on": every net that is off goes back to Kaibo default's value. */
  const netsBackOn = () => setDraft((d) => {
    const lv = levelOf(effective(caps, d)), next = { ...d };
    for (const k of off) { const f = map.get(k)!; next[k] = defaultFor(f, lv); }
    return next;
  });

  async function submit(confirm: string | null) {
    setState({ kind: "saving" });
    const settings = payload(caps, draft, customKeys(caps)), name = opts.name.trim(), what = JSON.stringify([opts.id, name, settings]);
    // one key per save: a retry after a lost answer is not a second version
    if (idem.current?.what !== what) idem.current = { key: newKey(), what };
    try {
      const r = await profilesRpc.save({ p_id: opts.id, p_kind: "custom", p_name: name, p_settings: settings,
        p_idem: idem.current.key, p_base_version: opts.baseVersion, p_confirm: confirm });
      idem.current = null;
      if (!r) { setState({ kind: "refused", text: NOT_YET, key: null }); return; }
      setState({ kind: "saved", version: r.version, changed: r.saved || r.version > (opts.baseVersion ?? 0) }); // the answer to a retry says saved: false
      opts.onSaved(r);
    } catch (e) {
      if (!refusedBy(e)) { setState({ kind: "refused", text: (e as { message?: string })?.message === NOT_SENT ? NOT_SENT : NO_ANSWER_SAVE, key: null }); return; }
      idem.current = null;
      const x = e as { code?: string };
      if (x?.code === "KB428") { setState({ kind: "confirm" }); return; }
      setState({ kind: "refused", ...refusal(e, caps) });
    }
  }

  return {
    draft, setDraft, eff, off, offFields: off.map((k) => map.get(k)).filter((f): f is ProfileField => !!f), errors, blocked, state,
    set, setMany, invalid, netsBackOn,
    /** Save pressed: with a net off, the typed confirmation first; else straight to the server. */
    save: () => { if (blocked || state.kind === "saving") return; if (off.length) setState({ kind: "confirm" }); else void submit(null); },
    confirm: (typed: string) => void submit(typed),
    cancel: () => setState({ kind: "idle" }),
    keepOn: () => { netsBackOn(); setState({ kind: "idle" }); },
    /** the save whose answer was lost is stored: the profile was read again and holds it */
    arrived: (version: number) => setState({ kind: "saved", version, changed: true }),
    reset: (s: Settings) => { setDraft(s); setBad({}); },
  };
}
