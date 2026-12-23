// New rule (approved designs, 23 Dec 2026): say the idea in a sentence, or start from an empty rule, the rule that runs today,
// an old rule card or an example. Every way makes a draft on this device; nothing is saved or started here.
// The drafter (a language model) may name signals, stocks, the day and the market filter, never a number: how many stocks, a
// size, a stop or an exit come from the safe defaults or from the owner's own typed figures (model.ts exitsFromWords).
import "../profiles.css";
import "../custom/custom.css";
import "./builder.css";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Back } from "../../components/Back";
import { NAME } from "../../brand/brand";
import { newKey } from "../../lib/intentkey";
import { IDEA_MAX, DRAFTER_OFF, draftError, draftFrom, refusalWords } from "../../lib/ruleDraft";
import { DEFAULT_FIELDS, discarded, normalise } from "../../lib/rules";
import { library } from "../../lib/rulesApi";
import { TEMPLATES } from "../../lib/ruleTemplates";
import { rulesRpc } from "../../lib/rulesRpc";
import { exampleRow } from "../../lib/rulesview";
import { said } from "../../lib/writes";
import type { Settings } from "../custom/contract";
import { Icon } from "../custom/icons";
import { waysOpen } from "../custom/universe";
import { RULES_HOME, draftPath, useBuilderCaps } from "./Builder";
import { keepDraft } from "./drafts";
import { ICONS, exitsFromWords, fromCard, readable, withoutExits } from "./model";
import { Card, Mark } from "./Parts";

/** What an idea in words may set: never a count, a size, a stop or an exit from the drafter. */
const FROM_WORDS = ["rule", "own_signal", "own_signal_2", "own_signal_3", "own_weight", "own_weight_2", "own_weight_3", "universe", "universe_list_id", "schedule", "trade_day", "market_filter"];

export function useStartRule() {
  const nav = useNavigate(), caps = useBuilderCaps();
  return { wait: caps.wait, caps: caps.data, start: (settings: Settings, name: string | null, replace = false) => {
    if (!caps.data) return;
    const key = newKey(), s = readable(caps.data, settings);
    if (s.universe === "list" && !waysOpen(caps.data).list) { delete s.universe; delete s.universe_list_id; }
    keepDraft({ key, id: null, base: null, name, settings: s, step: "stocks", seen: 1 });
    nav(draftPath(key, "stocks"), { replace });
  } };
}

export function NewRule() {
  const go = useStartRule(), [sp] = useSearchParams(), [text, setText] = useState(""), [open, setOpen] = useState<"card" | "example" | null>(null);
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const old = (lib.data?.rules ?? []).filter((r) => !discarded(r)), lists = lib.data?.lists ?? [], from = lists.find((l) => l.name === sp.get("list")), card = old.find((r) => r.id === sp.get("card"));
  // "Use" on an old rule card (the Rules page): the card is turned into steps at once
  const used = useRef(false);
  useEffect(() => { if (card && go.caps && !used.current) { used.current = true; go.start(fromCard(card.fields), card.name, true); } }, [card, go.caps]); // eslint-disable-line react-hooks/exhaustive-deps
  const ask = useMutation({
    mutationFn: async (t: string): Promise<{ settings: Settings; name: string | null } | string> => {
      const exits = exitsFromWords(t), rest = withoutExits(t);
      if (!rest) return { settings: exits, name: null };
      const raw = await rulesRpc.draftRule(rest);
      if (raw === null) return Object.keys(exits).length ? { settings: exits, name: null } : DRAFTER_OFF.replace("the five fields", "the steps");
      const a = draftFrom(raw, rest, lists);
      if (a.kind !== "draft") return a.kind === "refused" ? refusalWords(a.text) : "That could not be turned into steps. Try other words, or start from an empty rule.";
      const card = fromCard(normalise({ ...DEFAULT_FIELDS, filter: "index_trend", ...a.draft.fields }));
      const some = Object.fromEntries(Object.entries(card).filter(([k]) => FROM_WORDS.includes(k)));
      return { settings: { ...some, ...exits }, name: a.draft.name };
    },
    onSuccess: (r) => { if (typeof r !== "string") go.start(r.settings, r.name); },
  });
  if (go.wait) return <><Back to={RULES_HOME} label="Rules"><h1 className="page-title">New rule</h1></Back>{go.wait}</>;
  const t = text.trim(), answer = typeof ask.data === "string" ? ask.data : ask.isError ? said(ask.error, `The steps could not be filled in: ${draftError(ask.error)}. Nothing was saved.`) : null;
  const way = (icon: string, title: string, sub: string, press: () => void, expanded?: boolean) => (
    <button type="button" className="bld-pick" aria-expanded={expanded} onClick={press}><Mark d={icon} /><span className="bld-words"><b>{title}</b><span className="muted">{sub}</span></span><Icon d={ICONS.go} size={18} className="bld-go" /></button>);
  return (
    <div className="bld bld-page">
      <Back to={RULES_HOME} label="Rules"><h1 className="page-title">New rule</h1></Back>
      <div className="bld-cols">
        <div><Card>
          <label className="bld-lab big" htmlFor="bld-idea">Say your idea in a sentence</label>
          <textarea id="bld-idea" className="bld-area" rows={4} maxLength={IDEA_MAX} value={text} placeholder="Calm stocks near their high, sell if one drops 8%" onChange={(e) => { setText(e.currentTarget.value); if (!ask.isPending) ask.reset(); }} />
          <button type="button" className="primary" disabled={!t || ask.isPending} onClick={() => ask.mutate(t)}><Icon d={ICONS.spark} size={18} /> {ask.isPending ? "Filling in the steps…" : "Fill in the steps for me"}</button>
          {answer && <p role="status">{answer}</p>}
          <p className="muted bld-cap">You check and change every step before anything is saved. {NAME} takes a stop or a gain only from the numbers you type.</p>
        </Card></div>
        <div className="bld-part"><h2>{from ? `Start with your list ${from.name}` : "Or start from"}</h2><div className="bld-picks">
          {way(ICONS.plus, "An empty rule", "Go through the 12 steps yourself", () => go.start(from ? { universe: "list", universe_list_id: from.id } : {}, null))}
          {way(ICONS.trend, "Trend momentum", "The rule that runs today, yours to change", () => go.start({}, "My trend momentum"))}
          {old.length > 0 && way(ICONS.doc, "One of my old rule cards", `${old.length} saved`, () => setOpen(open === "card" ? null : "card"), open === "card")}
          {open === "card" && <div className="bld-picks bld-in">{old.map((r) => way(ICONS.doc, r.name, `${r.fields.signals.length} signal${r.fields.signals.length === 1 ? "" : "s"}, ${r.fields.cadence}`, () => go.start(fromCard(r.fields), r.name)))}</div>}
          {way(ICONS.calm, "A ready example", "Calm stocks, strong year, steady rise and more", () => setOpen(open === "example" ? null : "example"), open === "example")}
          {open === "example" && <div className="bld-picks bld-in">{TEMPLATES.slice(1).map((x) => way(ICONS.trend, x.title, exampleRow(x).sub, () => go.start(fromCard(x.fields), x.title)))}</div>}
        </div><p className="muted bld-cap">Every step starts filled in with safe numbers. Change what you like, skip the rest.</p></div>
      </div>
    </div>
  );
}
