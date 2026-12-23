// "Picks from: one of my lists" (R4 field 1, decision 25 section 2 point 1): the saved lists of My lists as cards, and
// the live ticker check of the chosen list, with each refused ticker's reason. Same check as My lists (kb_check_ticker,
// then the checker on Vercel, at most five at once; lib/tickers.ts): only an accepted ticker counts, and a list with a
// refused or unchecked ticker blocks freezing. Lists are edited in Stock lists (/rule/lists), not here (one place for
// one thing); the retired page's "My lists" address keeps working.
import { Link } from "react-router-dom";
import { Go } from "./Signs";
import { StockBadge } from "./StockBadge";
import { useAnnounce } from "../lib/a11y";
import { type Item } from "../lib/tickers";
import { LIST_MIN, type ListInfo } from "../lib/rules";
import "../pages/rules.css";

/** Stock lists in the Rule area (owner, 14 Dec 2026); `?list=<name>` opens that list. */
export const MY_LISTS = "/rule/lists";
export const listHref = (name?: string | null) => (name ? `${MY_LISTS}?list=${encodeURIComponent(name)}` : MY_LISTS);

/** The check of the chosen list: a tally, then the refused and still-checking tickers with their reason, then the rest. */
export function ListCheck({ items, info, retry, editLink = true, holds = null }: { items: Item[]; info: ListInfo; retry: (s: string) => void; editLink?: boolean;
  /** B7-4: the rule's "Buys from the top"; the list needs at least that many accepted stocks */
  holds?: number | null }) {
  const need = Math.max(LIST_MIN, holds ?? LIST_MIN);
  const said = useAnnounce(items, (changed) => changed.filter((i) => i.state !== "checking")
    .map((i) => (i.state === "accepted" ? `${i.symbol} accepted.` : `${i.symbol} refused: ${i.reason ?? ""}`)).join(" "));
  const order = (i: Item) => (i.state === "refused" || i.state === "error" ? 0 : i.state === "slow" || i.state === "checking" ? 1 : 2);
  return (
    <div className="rules-check">
      <p className="num rules-tally">{info.accepted} accepted{info.refused.length ? ` · ${info.refused.length} refused` : ""}{info.checking ? ` · ${info.checking} checking` : ""}
        {info.accepted < need && !info.checking ? (holds ? ` · the rule holds ${holds}, so it needs at least ${need}` : ` · a rule needs at least ${need}`) : ""}</p>
      <ul className="chips" aria-label={`Tickers in ${info.name}`}>
        {[...items].sort((a, b) => order(a) - order(b)).map((i) => (
          <li key={i.symbol} className={`chip rules-chip ${i.state}`}
            aria-label={i.state === "accepted" ? `${i.symbol}, accepted` : i.state === "checking" ? `${i.symbol}, checking` : i.state === "slow" ? `${i.symbol}, waiting for the checker` : `${i.symbol}, refused: ${i.reason ?? ""}`}>
            {i.state === "accepted" ? <StockBadge symbol={i.symbol} size={28} /> : null}
            <b className="num">{i.symbol}</b>
            {i.state === "checking" && <span className="muted">Checking</span>}
            {i.state === "slow" && <><span className="muted">Waiting for the checker</span><button type="button" className="linkbtn" onClick={() => retry(i.symbol)}>Retry</button></>}
            {(i.state === "refused" || i.state === "error") && <span className="rules-why">{i.state === "error" ? "Not checked" : "Refused"} · {i.reason}</span>}
          </li>
        ))}
      </ul>
      <span className="sr-only" role="status">{said}</span>
      {editLink && <p className="muted rules-note">To change this list, edit it in <Link to={listHref(info.name)}>My lists<Go /></Link></p>}
    </div>
  );
}
