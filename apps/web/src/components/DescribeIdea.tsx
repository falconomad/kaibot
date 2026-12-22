// R9 "Describe an idea" (decision 25 section 2 point 7; #1457; audit5 6.7): a text box in a sheet. The answer is the
// rule card filled in as a DRAFT (each filled field tagged "suggested" in the builder), or one sentence: "That needs
// something kaibo does not have: ...". No Run button and no figure here; a draft costs nothing and is tested only
// when the owner freezes it (one of the month's three tests, as for any rule).
// C7-9 (#1617): a short conversation, not one shot. Example chips (built only from the six signals of the menu) fill
// the box; each answer that is not a draft stays in the sheet with what was asked, so the next try can build on it;
// and after a draft, `ChangeIdea` (in the builder) sends the current card in words plus "make it monthly" to the same
// drafter (the same Edge Function and shape: {text}). Still a draft, still "suggested" tags, still no figure and no
// size, stop or exit (the card has no such field), and each use is written into the test plan as before. A drafter
// that is off or out of allowance never blocks opening or editing a draft: the fields stay editable by hand.
// Loaded on demand (React.lazy from pages/Rules.tsx and pages/RuleBuilder.tsx), so it is never in the first load.
import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Sheet } from "./Sheet";
import { rulesRpc } from "../lib/rulesRpc";
import { CANNOT_SET, DRAFTER_OFF, DRAFT_COSTS, IDEA_EXAMPLES, IDEA_MAX, NOT_A_CARD, changeText, draftError, draftFrom, refusalWords,
  type Draft, type DraftAnswer } from "../lib/ruleDraft";
import type { RuleFields } from "../lib/rules";
import { NAME } from "../brand/brand";
import "./hues.css";
import { said as failedWords } from "../lib/writes";

type Answer = DraftAnswer | { kind: "off" };
type Lists = { id: number; name: string }[];

/** What the sheet says back for an answer that is not a draft (a draft closes the sheet and fills the card). */
function answerWords(a: Answer): string {
  return a.kind === "refused" ? refusalWords(a.text) : a.kind === "invalid" ? NOT_A_CARD : a.kind === "off" ? DRAFTER_OFF : "";
}

async function askDrafter(text: string, words: string, lists: Lists): Promise<Answer> {
  const raw = await rulesRpc.draftRule(text);
  return raw === null ? { kind: "off" } : draftFrom(raw, words, lists);
}

export default function DescribeIdea({ open, onClose, onDraft, lists }: { open: boolean; onClose: () => void;
  onDraft: (d: Draft) => void; lists: Lists }) {
  const [text, setText] = useState("");
  // the turns of this sheet: what was asked, and the drafter's answer in words (a draft ends the conversation here)
  const [turns, setTurns] = useState<{ asked: string; said: string }[]>([]);
  const ask = useMutation({
    mutationFn: (t: string) => askDrafter(t, t, lists),
    onSuccess: (a, t) => {
      if (a.kind === "draft") { onDraft(a.draft); onClose(); return; }
      setTurns((x) => [...x, { asked: t, said: answerWords(a) }]);
    },
    onError: (e, t) => setTurns((x) => [...x, { asked: t, said: failedWords(e, `Couldn't draft this: ${draftError(e)}. Nothing was saved.`) }]),
  });
  useEffect(() => { if (open) { ask.reset(); setTurns([]); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const t = text.trim();
  const off = ask.data?.kind === "off";
  return (
    <Sheet open={open} onClose={onClose} title="Describe an idea">
      <p style={{ marginTop: 0 }}>Write the idea in a sentence or two, or start from an example. {NAME} fills in the rule card as a draft for you to check and change.</p>
      <p className="idea-cannot">{CANNOT_SET}</p>
      {turns.length > 0 && (
        <ol className="idea-turns" aria-label="This conversation">
          {turns.map((x, i) => (
            <li key={i}>
              <p className="idea-you"><span className="sr-only">You: </span>{x.asked}</p>
              <p className="idea-said" role={i === turns.length - 1 ? "status" : undefined}><span className="sr-only">{NAME}: </span>{x.said}</p>
            </li>
          ))}
        </ol>
      )}
      {!off && (
        <div className="idea-chips" role="group" aria-label="Examples">
          {IDEA_EXAMPLES.map((e, i) => (
            <button key={e} type="button" className={`chip-btn idea-chip hue-${["look", "when", "hold"][i % 3]}`} aria-pressed={text === e} onClick={() => setText(e)}>{e}</button>
          ))}
        </div>
      )}
      <label className="rules-label" htmlFor="idea-text">{turns.length ? "Try again, or say it another way" : "Your idea"}</label>
      <textarea id="idea-text" className="rules-why-input" rows={3} maxLength={IDEA_MAX} value={text} data-autofocus=""
        placeholder="e.g. Buy the steadiest risers in the S&P 500, look once a month, and stay out when the market is weak."
        onChange={(e) => setText(e.target.value)} />
      <span className="muted rules-note num">{text.length} of {IDEA_MAX}</span>
      <p className="muted rules-note">{DRAFT_COSTS}</p>
      <div className="rule-sheet-actions">
        <button type="button" onClick={onClose}>{off ? "Fill in the fields myself" : "Cancel"}</button>
        <button type="button" className="primary" disabled={!t || ask.isPending || off} onClick={() => ask.mutate(t)}>
          {ask.isPending ? "Drafting…" : "Draft the rule"}</button>
      </div>
    </Sheet>
  );
}

/** C7-9: after a draft, one line in the builder: "Change something…". It sends the card as it is now, in words, and the
 *  owner's change to the same drafter; the answer is applied like any draft (only the fields it fills change, each
 *  marked suggested). Off or refused: said in one line, and the fields stay as they are. */
export function ChangeIdea({ fields, lists, onDraft, before }: { fields: RuleFields; lists: Lists; onDraft: (d: Draft) => void; before: string }) {
  const [text, setText] = useState("");
  const [said, setSaid] = useState<string | null>(null);
  const ask = useMutation({
    mutationFn: (t: string) => askDrafter(changeText(fields, t), `${before} · then: ${t}`, lists),
    onSuccess: (a) => {
      if (a.kind === "draft") { onDraft(a.draft); setText(""); setSaid("Changed. Check the fields marked suggested."); return; }
      setSaid(answerWords(a));
    },
    onError: (e) => setSaid(failedWords(e, `Couldn't change it: ${draftError(e)}. Nothing was changed.`)),
  });
  const t = text.trim();
  return (
    <form className="idea-change" onSubmit={(e) => { e.preventDefault(); if (t && !ask.isPending) ask.mutate(t); }}>
      <label className="sr-only" htmlFor="idea-change">Change something in this draft</label>
      <input id="idea-change" className="idea-change-input" type="text" value={text} maxLength={160} autoComplete="off" enterKeyHint="send"
        placeholder="Change something… e.g. make it monthly" onChange={(e) => { setText(e.target.value); setSaid(null); }} />
      <button type="submit" disabled={!t || ask.isPending}>{ask.isPending ? "Asking…" : "Ask"}</button>
      {said && <p className="muted rules-note idea-change-said" role="status">{said}</p>}
    </form>
  );
}
