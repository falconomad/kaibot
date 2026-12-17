// Page map v6 (#1600, #1601): the segments under a tab, as links, so each segment has its own address (the back button,
// a shared link and a reload land on it) and the tab keeps its place. Portfolio: Open · Closed · Activity. Rules:
// Rules · Lists. The current segment is aria-current="page".
import { Link } from "react-router-dom";

export interface Seg { key: string; to: string; label: string }

export function SegLinks({ label, items, current }: { label: string; items: Seg[]; current: string }) {
  return (
    <nav aria-label={label} className="seg seg-links">
      {items.map((i) => (
        <Link key={i.key} to={i.to} replace aria-current={i.key === current ? "page" : undefined}>{i.label}</Link>
      ))}
    </nav>
  );
}

/** Portfolio (owner, 17 Dec 2026): open and closed positions, and Activity, as three segments of one tab. */
export const PORTFOLIO: Seg[] = [
  { key: "open", to: "/positions", label: "Open" },
  { key: "closed", to: "/positions?show=closed", label: "Closed" },
  { key: "activity", to: "/activity", label: "Activity" },
];
export const PortfolioSeg = ({ at }: { at: "open" | "closed" | "activity" }) => <SegLinks label="Portfolio" items={PORTFOLIO} current={at} />;

/** Rules (owner, 17 Dec 2026): the current rule and the library, and the stock lists and themes, as two segments. */
export const RULES_SEGS: Seg[] = [
  { key: "rules", to: "/rule/rules", label: "Rules" },
  { key: "lists", to: "/rule/lists", label: "Lists" },
];
export const RulesSeg = ({ at }: { at: "rules" | "lists" }) => <SegLinks label="Rules" items={RULES_SEGS} current={at} />;
