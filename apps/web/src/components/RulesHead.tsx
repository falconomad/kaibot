// The Rules tab's head (page map v6, #1600 and #1601; the owner's decision of 17 Dec 2026): the title, "New rule" as the
// page's main button with "Describe an idea" beside it, and the Rules · Lists segments. Shown on both segments, so the
// builder is two taps from anywhere on a phone: the Rules tab, then New rule.
import { useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { library } from "../lib/rulesApi";
import { RulesSeg } from "./SegLinks";

// R9 (#1457): the drafter's sheet loads only when opened
const DescribeIdea = lazy(() => import("./DescribeIdea"));

export function RulesHead({ at }: { at: "rules" | "lists" }) {
  // the same query as the library's (pages/Rules.tsx), so the lists the drafter offers come from one answer
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const [describe, setDescribe] = useState(false);
  const nav = useNavigate();
  return (
    <>
      <div className="rules-head">
        <h1 className="page-title">Rules</h1>
        <span className="rules-head-acts">
          <Link to="/rule/rules/new" className="btn rules-btn primary rules-new"><span aria-hidden="true">+</span>New rule</Link>
          <button type="button" className="rules-btn rules-describe-btn" aria-haspopup="dialog" onClick={() => setDescribe(true)}>Describe an idea</button>
        </span>
      </div>
      <RulesSeg at={at} />
      {describe && (
        <Suspense fallback={null}>
          <DescribeIdea open={describe} onClose={() => setDescribe(false)} lists={lib.data?.lists ?? []}
            onDraft={(draft) => nav("/rule/rules/new", { state: { draft } })} />
        </Suspense>
      )}
    </>
  );
}
