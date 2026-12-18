// Page map v6 "More" (docs/design/page_map_v6.md section 2, #1600; the owner's decision of 17 Dec 2026): on phones,
// every destination that is not a tab: Results, Settings and Help, then Sign out. Rule is in the Rules tab now. The run picker lives in Settings › Runs, Start over in Settings ›
// Runs (#1319), the two limit meters on Home's chart and on Safety.
import { Link } from "react-router-dom";
import { signOutHere } from "../lib/signout";
import { NAME } from "../brand/brand";
import { DEST } from "../routes";

const ITEMS: { to: string; label: string; line: string }[] = [
  { to: DEST.results, label: "Results", line: "How it has done, week by week" },
  { to: "/settings", label: "Settings", line: "Appearance, people, sign-in, runs" },
  { to: "/how", label: "Help", line: `How ${NAME} decides, and the words` },
];

export function More() {
  return (
    <>
      <h1 className="page-title">More</h1>
      <nav aria-label="More pages" className="card more-list">
        {ITEMS.map((i) => (
          <Link key={i.label} to={i.to} className="more-row">
            <span><b>{i.label}</b><span className="muted">{i.line}</span></span>
            <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
          </Link>
        ))}
      </nav>
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Paper trading only · simulated money</p>
      {/* W6-31 (#1599): also turns off this device's notifications */}
      <button type="button" className="more-signout" onClick={() => { void signOutHere(); }}>Sign out</button>
      <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>Signing out also turns off notifications on this device.</p>
    </>
  );
}
