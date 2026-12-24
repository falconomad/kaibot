// The Custom draft and its save (#1913), shared by the wizard and the dashboard. Nothing is saved until "Save": a net
// switched off only changes the draft. A save with any net off goes through the typed confirmation first; the server
// checks the same words (KB428) and writes the events (profile_saved, safety_net_off / on).
import { useMemo, useRef, useState } from "react";
import { newKey } from "../../lib/intentkey";
import { NOT_SENT, refusedBy } from "../../lib/writes";
import type { Capabilities, Json, ProfileDetail, ProfileField, SaveResult, Settings } from "./contract";
import { changed, crossErrors, customKeys, defaultFor, effective, fieldMap, levelOf, netsOff, payload, refusal } from "./model";
import { profilesRpc } from "./profilesRpc";

export type SaveState =
  | { kind: "idle" } | { kind: "confirm" } | { kind: "saving" }
  | { kind: "saved"; version: number; changed: boolean }
  | { kind: "refused"; text: string; key: string | null };

/** A save on its way or without an answer: its key and what it held. Kept with a draft, so a reload sends the same save. */
export interface Sent { key: string; what: string; name: string; settings: Settings; confirm: string | null; /** what later saves on top of it held whose answers were lost too */ also?: Settings[] }
/** The answer to a save was lost: it may be stored. The next press is the same save, so it can never be a second version. */
export const NO_ANSWER_SAVE = "No answer came: the profile may already be saved. Press Save again; the same save is never stored twice.";
/** The retry was answered: this save is stored, and another device saved a newer version after it. */
export const savedAfter = (version: number) => `Your save is stored, but version ${version} was saved after it on another device. Reload to see that one.`;
/** The same for a new rule: its draft cannot go on top of what another device made of it. */
export const wentOn = (version: number) => `Your first save is stored, but version ${version} was saved after it on another device. Open that rule under My rules and make this change there.`;
export const DELETED_SINCE = "The rule was saved, and deleted since. Press Save again to save this as a new rule.";
export const NOT_YET = "Saving a profile needs a database update that isn't applied yet. Nothing was saved.";

export function useCustom(caps: Capabilities, start: Settings, opts: { id: number | null; /** a function when it follows from the settings */ name: string | ((eff: Settings) => string); /** a save from before a reload */ sent?: Sent | null; /** the save without an answer that is kept on the device now, maybe by another tab */ sentElsewhere?: () => Sent | null; onSent?: (s: Sent | null) => void; baseVersion: number | null; /** `mine` false: what came back is a newer version from another device */ onSaved: (r: SaveResult, mine: boolean) => void }) {
  const [draft, setDraft] = useState<Settings>(start);
  const [bad, setBad] = useState<Record<string, boolean>>({});
  const [state, setState] = useState<SaveState>({ kind: "idle" });
  /** the save that got no answer yet, and what it held: an edit makes the next one another save (W10-2) */
  const idem = useRef<Sent | null>(opts.sent ?? null), keep = (s: Sent | null) => { idem.current = s; opts.onSent?.(s); };
  /** what the saves without an answer held, until one is answered: a stored version with these settings is this page's own */
  const unsure = useRef<Settings[]>(opts.sent ? [opts.sent.settings] : []);
  // the stocks of a list are the server's copy, never what was sent: they do not tell two saves apart
  const alike = (a: Settings, b: Settings) => changed(caps, effective(caps, payload(caps, a)), effective(caps, payload(caps, b))).length === 0;
  const own = (stored: Settings) => unsure.current.some((s) => alike(s, stored));
  const eff = useMemo(() => effective(caps, draft), [caps, draft]);
  const title = typeof opts.name === "function" ? opts.name(eff) : opts.name;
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

  async function submit(confirm: string | null, base = opts.baseVersion) {
    setState({ kind: "saving" });
    const settings = payload(caps, draft, customKeys(caps)), name = title.trim(), what = JSON.stringify([opts.id, name, settings, base]);
    let id = opts.id, first = opts.id === null ? idem.current ?? opts.sentElsewhere?.() ?? null : null;
    if (first && first.what === what) { keep(first); first = null; }
    // a new rule whose first save got no answer, and it was changed since: that save goes again with its own key, and this one
    // on top of it as its next version, so one rule is never stored as two
    if (first) {
      try {
        const r = await profilesRpc.save({ p_id: null, p_kind: "custom", p_name: first.name, p_settings: first.settings, p_idem: first.key, p_base_version: null, p_confirm: first.confirm });
        if (!r) { setState({ kind: "refused", text: NOT_YET, key: null }); return; }
        if (alike(r.settings, settings) && r.name === name) { keep(null); unsure.current = []; setState({ kind: "saved", version: r.version, changed: true }); opts.onSaved(r, true); return; }
        // another device went on with it: that version is not put aside without a word
        if (!r.saved && ![first.settings, ...(first.also ?? [])].some((s) => alike(r.settings, s)) && !own(r.settings)) { setState({ kind: "refused", text: wentOn(r.version), key: null }); return; }
        id = r.id; base = r.version;
      } catch (e) {
        if (!refusedBy(e)) { setState({ kind: "refused", text: (e as { message?: string })?.message === NOT_SENT ? NOT_SENT : NO_ANSWER_SAVE, key: null }); return; }
        first = null; idem.current = null; // refused: it was never stored
      }
    }
    // one key per save: a retry after a lost answer is not a second version
    const sent = !first && idem.current?.what === what ? idem.current : { key: newKey(), what, name, settings, confirm };
    if (first) idem.current = first; else keep(sent); // until this one is answered, the first save is what a retry starts from
    try {
      const r = await profilesRpc.save({ p_id: id, p_kind: "custom", p_name: name, p_settings: settings,
        p_idem: sent.key, p_base_version: base, p_confirm: confirm });
      keep(null); unsure.current = [];
      if (!r) { setState({ kind: "refused", text: NOT_YET, key: null }); return; }
      // the answer to a retry says saved: false and holds the newest version, which may be another device's: the draft stays
      const mine = r.saved || alike(r.settings, settings);
      setState(mine ? { kind: "saved", version: r.version, changed: r.saved || r.version > (base ?? 0) } : { kind: "refused", text: savedAfter(r.version), key: null });
      if (mine || opts.id === null) opts.onSaved(r, mine);
    } catch (e) {
      if (!refusedBy(e)) {
        const offline = (e as { message?: string })?.message === NOT_SENT;
        if (!offline) { unsure.current.push(settings); if (first) keep({ ...first, also: [...(first.also ?? []), settings] }); }
        setState({ kind: "refused", text: offline ? NOT_SENT : NO_ANSWER_SAVE, key: null });
        return;
      }
      const x = e as { code?: string }, gone = !!first && x?.code === "P0002";
      if (!first || gone) keep(null);
      if (gone) { setState({ kind: "refused", text: DELETED_SINCE, key: null }); return; }
      // the version in between may be this page's own save whose answer was lost: then this one goes on top of it
      if (x?.code === "KB409" && opts.id !== null && unsure.current.length) {
        const now = await profilesRpc.profile(opts.id).catch(() => null);
        if (now && now.version !== base && own(now.settings)) return submit(confirm, now.version);
      }
      if (x?.code === "KB428") { setState({ kind: "confirm" }); return; }
      setState({ kind: "refused", ...refusal(e, caps) });
    }
  }

  return {
    draft, setDraft, eff, title, off, offFields: off.map((k) => map.get(k)).filter((f): f is ProfileField => !!f), errors, blocked, state,
    set, setMany, invalid, netsBackOn,
    /** Save pressed: with a net off, the typed confirmation first; else straight to the server. */
    save: () => { if (blocked || state.kind === "saving") return; if (off.length) setState({ kind: "confirm" }); else void submit(null); },
    confirm: (typed: string) => void submit(typed),
    cancel: () => setState({ kind: "idle" }),
    keepOn: () => { netsBackOn(); setState({ kind: "idle" }); },
    /** these stored settings are a save of this page whose answer was lost */ own,
    /** the save whose answer was lost is stored: the profile was read again and holds it */
    arrived: (version: number) => { idem.current = null; unsure.current = []; setState({ kind: "saved", version, changed: true }); },
    /** the draft is given up: no save of it is waiting any more */ forget: () => { idem.current = null; unsure.current = []; },
    /** a save with these settings is stored: its key is used up, or saving them again later would only get the old answer */
    stored: (s: Settings) => { if (idem.current && alike(idem.current.settings, s)) idem.current = null; },
    reset: (s: Settings) => { setDraft(s); setBad({}); },
  };
}

/** W10-2: the profile was read again and is newer than what the page has as saved: a save whose answer was lost, or one made
 *  elsewhere. What to take over, or null. Only when nothing here is lost by it: the draft is what was stored, or was not
 *  touched. This page's own lost save counts as the version below a draft that was edited since, and the draft stays. Else
 *  the page keeps its version, and the server refuses the next save (KB409) instead of putting older values back without a word. Called while drawing. */
export function takeNewer(caps: Capabilities, p: ProfileDetail, saved: { settings: Settings; version: number }, c: ReturnType<typeof useCustom>) {
  if (p.version <= saved.version || c.state.kind === "saving") return null;
  const same = (a: Settings) => changed(caps, effective(caps, c.draft), effective(caps, a)).length === 0, stored = same(p.settings);
  c.stored(p.settings);
  const next = { settings: p.settings, version: p.version, at: p.updated_at };
  if (!stored && c.own(p.settings)) return next;
  if (!stored && !same(saved.settings)) return null;
  if (stored && c.state.kind === "refused") c.arrived(p.version);
  c.reset(p.settings);
  return next;
}
