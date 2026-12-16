// R9 "Describe an idea" (decision 25 section 2 point 7; #1457; audit5 6.7): a text box in a sheet. The answer is the
// rule card filled in as a DRAFT (each filled field tagged "suggested" in the builder), or one sentence: "That needs
// something kaibo does not have: ...". No Run button and no figure here; a draft costs nothing and is tested only
// when the owner freezes it (one of the month's three tests, as for any rule).
// Loaded on demand (React.lazy from pages/Rules.tsx and pages/RuleBuilder.tsx), so it is never in the first load.
import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Sheet } from "./Sheet";
import { rulesRpc } from "../lib/rulesRpc";
import { CANNOT_SET, DRAFTER_OFF, DRAFT_COSTS, IDEA_MAX, NOT_A_CARD, draftError, draftFrom, refusalWords, type Draft, type DraftAnswer } from "../lib/ruleDraft";
import { NAME } from "../brand/brand";

type Answer = DraftAnswer | { kind: "off" };

export default function DescribeIdea({ open, onClose, onDraft, lists }: { open: boolean; onClose: () => void;
  onDraft: (d: Draft) => void; lists: { id: number; name: string }[] }) {
  const [text, setText] = useState("");
  const ask = useMutation({
    mutationFn: async (t: string): Promise<Answer> => {
      const raw = await rulesRpc.draftRule(t);
      return raw === null ? { kind: "off" } : draftFrom(raw, t, lists);
    },
    onSuccess: (a) => { if (a.kind === "draft") { onDraft(a.draft); onClose(); } },
  });
  useEffect(() => { if (open) ask.reset(); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const a = ask.data;
  const t = text.trim();
  return (
    <Sheet open={open} onClose={onClose} title="Describe an idea">
      <p style={{ marginTop: 0 }}>Write the idea in a sentence or two. {NAME} fills in the rule card as a draft for you to check and change.</p>
      <p className="muted rules-note">{CANNOT_SET}</p>
      <label className="rules-label" htmlFor="idea-text">Your idea</label>
      <textarea id="idea-text" className="rules-why-input" rows={3} maxLength={IDEA_MAX} value={text} data-autofocus=""
        placeholder="e.g. Buy the steadiest risers in the S&P 500, look once a month, and stay out when the market is weak."
        onChange={(e) => { setText(e.target.value); if (ask.data || ask.isError) ask.reset(); }} />
      <span className="muted rules-note num">{text.length} of {IDEA_MAX}</span>
      {a?.kind === "refused" && <p className="banner rules-banner" role="status">{refusalWords(a.text)}</p>}
      {a?.kind === "invalid" && <p className="banner rules-banner" role="status">{NOT_A_CARD}</p>}
      {a?.kind === "off" && <p className="banner rules-banner" role="status">{DRAFTER_OFF}</p>}
      {ask.isError && <p className="loss" role="alert">Couldn't draft this: {draftError(ask.error)}. Nothing was saved.</p>}
      <p className="muted rules-note">{DRAFT_COSTS}</p>
      <div className="rule-sheet-actions">
        <button type="button" onClick={onClose}>Cancel</button>
        <button type="button" className="primary" disabled={!t || ask.isPending} onClick={() => ask.mutate(t)}>
          {ask.isPending ? "Drafting…" : "Draft the rule"}</button>
      </div>
    </Sheet>
  );
}
