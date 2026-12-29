// New rule (approved designs, 23 Dec 2026): say the idea in a sentence, or start from an empty rule, the standard rule,
// an old rule card or an example. Every way makes a draft on this device; nothing is saved or started here.
import "../profiles.css";
import "../custom/custom.css";
import "./builder.css";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Back } from "../../components/Back";
import { IDEA_MAX } from "../../lib/ruleDraft";
import { discarded } from "../../lib/rules";
import { library } from "../../lib/rulesApi";
import { TEMPLATES } from "../../lib/ruleTemplates";
import { exampleRow } from "../../lib/rulesview";
import type { Settings } from "../custom/contract";
import { Icon } from "../custom/icons";
import { useBuilderCaps } from "./Builder";
import { IDEA, cardOn, ideaError, ideaToStart, onList, ownList, startDraft, type Start, NO_LIST, noListYet } from "./idea";
import { ICONS, fromCard } from "./model";
import { useWhileOpen } from "../useStart";
import { RULES_HOME } from "./paths";
import { Card, Mark } from "./Parts";

export function useStartRule() {
  const nav = useNavigate(), caps = useBuilderCaps();
  return { wait: caps.wait, caps: caps.data, start: (settings: Settings, name: string | null, replace = false, left?: string[], card = false) => {
    if (caps.data) nav(startDraft(caps.data, settings, name, left, card), { replace });
  } };
}

export function NewRule() {
  const go = useStartRule(), [sp] = useSearchParams(), [text, setText] = useState(""), [open, setOpen] = useState<"card" | "example" | null>(null);
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const old = (lib.data?.rules ?? []).filter((r) => !discarded(r)), lists = lib.data?.lists ?? [], from = lists.find((l) => l.name === sp.get("list")), card = old.find((r) => r.id === sp.get("card"));
  // "Use" on an old rule card (the Rules page): the card is turned into steps at once
  const used = useRef(false);
  useEffect(() => { if (card && go.caps && !used.current) { used.current = true; go.start(fromCard(card.fields), card.name, true, undefined, true); } }, [card, go.caps]); // eslint-disable-line react-hooks/exhaustive-deps
  const asked = sp.get("list"), noList = noListYet(asked, from, lib);
  const filled = useWhileOpen((r: Start) => go.start(onList(r.settings, from?.id), r.name, false, r.left));
  const ask = useMutation({
    mutationFn: (t: string) => ideaToStart(t, lists),
    onSuccess: (r) => { if (typeof r !== "string") filled(r); },
  });
  if (go.wait) return <><Back to={RULES_HOME} label="Rules"><h1 className="page-title">New rule</h1></Back>{go.wait}</>;
  if (noList) return <><Back to={RULES_HOME} label="Rules"><h1 className="page-title">New rule</h1></Back>
    {noList === "wait" ? <p className="muted" role="status">{NO_LIST.wait(asked!)}</p>
      : <p className="banner" role="alert">{NO_LIST[noList](asked!)}{" "}{noList === "failed" && <button type="button" className="linkbtn" onClick={() => { void lib.refetch(); }}>Try again</button>}</p>}</>;
  const t = text.trim(), answer = typeof ask.data === "string" ? ask.data : ask.isError ? ideaError(ask.error) : null;
  const way = (icon: string, title: string, sub: string, press: () => void, expanded?: boolean, key?: string) => (
    <button key={key} type="button" className="bld-pick" aria-expanded={expanded} onClick={press}><Mark d={icon} /><span className="bld-words"><b>{title}</b><span className="muted">{sub}</span></span><Icon d={ICONS.go} size={18} className="bld-go" /></button>);
  return (
    <div className="bld bld-page">
      <Back to={RULES_HOME} label="Rules"><h1 className="page-title">New rule</h1></Back>
      <div className="bld-cols">
        <div><Card>
          <label className="bld-lab big" htmlFor="bld-idea">{IDEA.label}</label>
          <textarea id="bld-idea" className="bld-area" rows={4} maxLength={IDEA_MAX} value={text} placeholder={IDEA.hint} onChange={(e) => { setText(e.currentTarget.value); if (!ask.isPending) ask.reset(); }} />
          <button type="button" className="primary" disabled={!t || ask.isPending} onClick={() => ask.mutate(t)}><Icon d={ICONS.spark} size={18} /> {ask.isPending ? IDEA.busy : IDEA.go}</button>
          {answer && <p role="status">{answer}</p>}
          <p className="muted bld-cap">{IDEA.note}</p>
        </Card></div>
        <div className="bld-part"><h2>{from ? `Start with your list ${from.name}` : "Or start from"}</h2><div className="bld-picks">
          {way(ICONS.plus, "An empty rule", "Go through the 12 steps yourself", () => go.start(onList({}, from?.id), null))}
          {way(ICONS.trend, "Trend momentum", "The standard rule, yours to change", () => go.start(onList({}, from?.id), "My trend momentum"))}
          {old.length > 0 && way(ICONS.doc, "One of my old rule cards", `${old.length} saved`, () => setOpen(open === "card" ? null : "card"), open === "card")}
          {open === "card" && <div className="bld-picks bld-in">{old.map((r) => way(ICONS.doc, r.name, `${r.fields.signals.length} signal${r.fields.signals.length === 1 ? "" : "s"}, ${r.fields.cadence}${from && ownList(r.fields) ? ", its own list" : ""}`, () => go.start(cardOn(r.fields, from?.id), r.name, false, undefined, true), undefined, r.id))}</div>}
          {way(ICONS.calm, "A ready example", "Calm stocks, strong year, steady rise and more", () => setOpen(open === "example" ? null : "example"), open === "example")}
          {open === "example" && <div className="bld-picks bld-in">{TEMPLATES.slice(1).map((x) => way(ICONS.trend, x.title, exampleRow(x).sub, () => go.start(cardOn(x.fields, from?.id), x.title), undefined, x.id))}</div>}
        </div><p className="muted bld-cap">{IDEA.start}</p></div>
      </div>
    </div>
  );
}
