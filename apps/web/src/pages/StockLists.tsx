// Stock lists, in the Rule area (owner, 14 Dec 2026: "when would our strategy builder and our themes and custom list
// section be back? those were really good"). The same list editor as the retired Strategy page's My lists (create,
// rename, add or remove tickers, the ticker check, the 10-year history download #1015) and the themes, which are saved
// as lists. A list or a theme only picks which stocks a rule may buy: nothing trades until a rule passes its test and
// the owner confirms it. This is the one copy: the retired Strategy page's My lists was removed (#1602, owner 17 Dec 2026).
// Addresses: /rule/lists (the lists), ?list=<name> (that list's editor, its own step since 22 Dec 2026), ?new=1 (an empty
// editor), ?themes=1 (the themes).
// Page map v6 (#1601): the Lists segment of the Rules tab, the one place for My lists and Themes.
import { useEffect, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ThemeLists } from "../components/ThemePick";
import { ListEditorPage, ListsPage } from "./MyLists";
import { useListEditor } from "../lib/webLists";
import { RulesHead } from "../components/RulesHead";
import { UnderTabs } from "../components/UnderTabs";
import { LISTS_INTRO, THEMES_INTRO } from "../lib/ruleWords";
import "./rule.css";
import "./rules.css";
import "./ruleview.css";


const TABS = [{ key: "lists", to: "/rule/lists", label: "My lists" }, { key: "themes", to: "/rule/lists?themes=1", label: "Themes" }];

export function StockLists() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const want = params.get("list"), fresh = params.get("new") === "1", themes = params.get("themes") === "1" && !want && !fresh;
  const ed = useListEditor();
  // the address says what is open. The list it names is picked once the saved lists have it, and once only: what is typed
  // in it stays while the owner looks at the other lists and comes back.
  const opened = useRef<string | null>(null);
  useEffect(() => {
    const at = fresh ? "" : want;
    if (at === null) { if (ed.landed !== null) { opened.current = ed.save.kind === "saved" ? null : ed.sel; ed.left(); } return; } // saved under a name while away; changed since: its editor holds the list of that name
    if (opened.current === at) return;
    if (fresh) { opened.current = ""; ed.pick(null); return; }
    const l = ed.saved.find((x) => x.name === want);
    if (l) { opened.current = want; if (ed.sel !== want) ed.pick(l); }
  }, [want, fresh, ed.saved, ed.landed]); // eslint-disable-line react-hooks/exhaustive-deps
  // a save gives the list its name, a delete takes it away: the address follows
  const sel = ed.isNew ? null : ed.sel;
  useEffect(() => {
    if (ed.landed === sel && sel && sel !== want && (want !== null || fresh)) { opened.current = sel; nav(`/rule/lists?list=${encodeURIComponent(sel)}`, { replace: true }); }
  }, [ed.landed, sel]); // eslint-disable-line react-hooks/exhaustive-deps

  if (want !== null || fresh) return <ListEditorPage ed={ed} name={want} onGone={() => { opened.current = null; nav("/rule/lists", { replace: true }); }} />;
  return (
    <>
      <RulesHead at="lists" />
      <UnderTabs label="Lists" items={TABS} current={themes ? "themes" : "lists"} />
      {themes ? (
        <section className="lists-card" aria-labelledby="th-h">
          <h2 id="th-h" className="sr-only">Themes</h2>
          <p className="muted lists-intro">{THEMES_INTRO}</p>
          <ThemeLists idPrefix="sl-th" preview onSaved={(nm) => { opened.current = null; nav(`/rule/lists?list=${encodeURIComponent(nm)}`); }} />
        </section>
      ) : <ListsPage ed={ed} />}
      <p className="muted lists-intro lists-foot">{LISTS_INTRO}</p>
    </>
  );
}
