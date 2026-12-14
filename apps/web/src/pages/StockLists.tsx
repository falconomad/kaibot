// Stock lists, in the Rule area (owner, 14 Dec 2026: "when would our strategy builder and our themes and custom list
// section be back? those were really good"). The same list editor as the retired Strategy page's My lists (create,
// rename, add or remove tickers, the ticker check, the 10-year history download #1015) and the themes, which are saved
// as lists. A list or a theme only picks which stocks a rule may buy: nothing trades until a rule passes its test and
// the owner confirms it. The retired page's My lists (/rule/retired?lists=1) keeps working and still carries its
// "do not affect trading" note.
// Addresses: /rule/lists, /rule/lists?list=<name> (opens that list), /rule/lists?themes=1 (opens the themes).
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { RadioGroup } from "../components/ConfigControls";
import { ThemeLists } from "../components/ThemePick";
import type { ConfigBody } from "../lib/config";
import { MyListsCard, useListEditor } from "./MyLists";
import { UNIVERSE } from "./StrategyShared";
import { RULES } from "./Rules";
import { NAME } from "../brand/brand";
import "./rule.css";
import "./rules.css";

// The editor was built for the retired day rules' draft; here no draft exists, so nothing is written anywhere but the
// owner's saved lists (kb_save_ticker_list, kb_delete_ticker_list).
const NO_DRAFT = { focus: { themes: [], symbols: [], exclude: [], mode: "all" } } as unknown as ConfigBody;
const ignore = () => undefined;

export function StockLists() {
  const [params, setParams] = useSearchParams();
  const want = params.get("list");
  const [tab, setTab] = useState<"lists" | "themes">(params.get("themes") === "1" && !want ? "themes" : "lists");
  const ed = useListEditor(NO_DRAFT, ignore, UNIVERSE, ignore);
  // open the list the address names (or the one a theme was just saved as) once the saved lists have it
  const [open, setOpen] = useState<string | null>(want);
  const opened = useRef<string | null>(null);
  useEffect(() => {
    if (!open || opened.current === open) return;
    const l = ed.saved.find((x) => x.name === open);
    if (!l) return;
    opened.current = open;
    ed.pick(l);
  }, [open, ed.saved]); // eslint-disable-line react-hooks/exhaustive-deps

  const show = (t: "lists" | "themes") => {
    setTab(t);
    setParams((p) => { const n = new URLSearchParams(p); n.delete("themes"); if (t === "themes") n.set("themes", "1"); return n; }, { replace: true });
  };

  return (
    <>
      <p className="rules-back"><Link to="/rule">‹ Rule</Link></p>
      <div className="rules-head">
        <h1 className="page-title">Stock lists</h1>
        <Link to={`${RULES}/new`} className="btn rules-btn">New rule</Link>
      </div>
      <p className="muted lists-intro">A list or a theme picks which stocks a rule may buy. Nothing trades from a list: a rule
        that picks from it must first pass its test, and {NAME} buys only after you confirm.</p>
      <RadioGroup label="Show" className="seg lists-tabs" value={tab} onChange={show}
        options={[{ value: "lists" as const, label: "My lists" }, { value: "themes" as const, label: "Themes" }]} />
      {tab === "lists" ? (
        <section className="lists-card" aria-label="My lists">
          <MyListsCard ed={ed} mode="all" place="rule" />
        </section>
      ) : (
        <section className="card lists-card" aria-labelledby="th-h">
          <h2 id="th-h">Themes</h2>
          <p className="muted rules-hint">Stocks grouped by theme. Pick one or more and save them as a list; it then works like
            any of your lists, and you can add or remove stocks.</p>
          <ThemeLists idPrefix="sl-th" onSaved={(nm) => { opened.current = null; setOpen(nm); show("lists"); }} />
        </section>
      )}
    </>
  );
}
