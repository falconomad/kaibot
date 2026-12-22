// v4 Home (docs/design/mobile_first_v4.md, "Home" and mockups/v4/home.png): status rows that open sheets, the paper
// pot, top holdings and a Details section. One thing per screen: the pot; the facts above it stay visible (a halt, the
// engine being off, the experiment), and their explanations sit one tap away in a bottom sheet.
import { Suspense, lazy, memo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Overview, Run } from "../lib/api";
import { type HomeFactsInput, type Say, type StatusFact, type StatusIcon, type StatusTone as Tone, homeFacts, newRunFact, noDecisionFacts } from "../lib/statusrows";
import { ExperimentSheetBody } from "./Experiment";
import { Sheet } from "./Sheet";

export { allRed } from "../lib/statusrows";

const ICON: Record<StatusIcon | "bars", string> = { warn: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01", cal: "M4 6 H20 V20 H4 Z M4 10.5 H20 M8.5 3 V7 M15.5 3 V7",
  flask: "M9 3 H15 M10 3 V9 L5 18 A2 2 0 0 0 6.8 21 H17.2 A2 2 0 0 0 19 18 L14 9 V3 M7.5 15 H16.5", moon: "M19 14.5 A8 8 0 1 1 9.5 5 A6.5 6.5 0 0 0 19 14.5 Z",
  info: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 11 V16.5 M12 7.5 H12.01", bars: "M6 20 V13 M12 20 V5 M18 20 V9" };
export const StatusChip = ({ icon, tone }: { icon: keyof typeof ICON; tone: Tone }) => <i className={`status-chip ${tone}`} aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24"><path d={ICON[icon]} /></svg></i>;

/** One row of the "What to know" card: the fact in a few words, its colour in the icon only; the explanation opens in a
 *  sheet. */
export function StatusRow({ tone, icon = "warn", head, text, title, children, phoneDup = false }: { tone: Tone; icon?: StatusIcon; /** the row's name; the sheet's title without it */ head?: string; text: ReactNode; title: string; children: ReactNode;
  /** v4 PR 6: the phone halt bar already says this on every page, so on phones the row is not shown a second time. */
  phoneDup?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div role={tone === "breach" ? "alert" : tone === "warn" ? "status" : undefined} className={phoneDup ? "dup-phone" : undefined}>
      <button type="button" className={`status-row ${tone}`} aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <StatusChip icon={icon} tone={tone} />
        <span className="status-text"><b>{head ?? title}</b><span className="muted">{text}</span></span>
        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={title}>{children}</Sheet>
    </div>
  );
}

/** N2: the steps after a damaged-journal stop, in the lazy trading-state chunk (shown only inside the row's sheet). */
const JournalSteps = lazy(() => import("./TradingState").then((m) => ({ default: m.JournalSteps })));

/** One fact of lib/statusrows.ts as a row; its explanation, paragraph by paragraph, in the sheet. */
function FactRow({ f }: { f: StatusFact }) {
  return (
    <StatusRow tone={f.tone} icon={f.icon} head={f.head} phoneDup={f.dup} title={f.title} text={f.more || f.review ? <>{f.text}{f.more ? ` · ${f.more}` : null}{f.review && <span className="status-review">{f.review}</span>}</> : f.text}>
      {f.body.map((b, i) => <Said key={i} b={b} />)}
    </StatusRow>
  );
}
function Said({ b }: { b: Say }) {
  if ("list" in b) return <ul className="sheet-list">{b.list.map((t) => <li key={t}>{t}</li>)}</ul>;
  if ("to" in b) return <p><Link to={b.to}>{b.label}</Link></p>;
  if ("href" in b) return <p><a href={b.href} target="_blank" rel="noopener noreferrer">{b.label}<span className="sr-only"> (opens in a new tab)</span></a></p>;
  if ("journal" in b) return <Suspense fallback={null}><JournalSteps stops={b.journal} /></Suspense>;
  if ("experiment" in b) return <ExperimentSheetBody e={b.experiment} md={b.md} />;
  // `word` in a sentence is a command or a path
  const parts = b.p.split("`");
  return <p className={b.muted ? "muted" : undefined} style={b.small ? { fontSize: "var(--t-sm)" } : undefined} title={b.hint}>
    {parts.map((x, i) => (i % 2 ? <code key={i} className="num">{x}</code> : x))}</p>;
}

/** The rows of "What to know" (lib/statusrows.ts homeFacts). Never hidden; only their explanations are.
 *  Memoised: a streamed price re-renders Home about once a second and none of these rows depends on it. Of the engine
 *  chip only `asleep` and `note` are read here (its `sub` counts seconds). */
export const HomeStatus = memo(function HomeStatus(p: HomeFactsInput) {
  return <>{homeFacts(p).map((f) => <FactRow key={f.key} f={f} />)}</>;
}, (a, b) => a.run === b.run && a.overview === b.overview && a.risk === b.risk && a.engineLive === b.engineLive && a.book === b.book
  && a.events === b.events && a.engine?.asleep === b.engine?.asleep && a.engine?.note === b.engine?.note && a.engine?.late === b.engine?.late);

/** A skipped decision, late prices or a corporate action, on Home and Safety (lib/statusrows.ts noDecisionFacts). */
export const noDecisionRows = (...a: Parameters<typeof noDecisionFacts>): ReactNode[] => noDecisionFacts(...a).map((f) => <FactRow key={f.key} f={f} />);

/** Stakeholder, 16 Nov 2026: an ended run is on screen while a newer run is scheduled (or already running). One row
 *  says so; its sheet can switch to the new run. */
export function NewRunRow({ next, overview, onShow }: { next: Run; overview: Overview; onShow?: () => void }) {
  const f = newRunFact(next, overview);
  return (
    <StatusRow tone="info" icon="info" title={f.title} text={f.text}>
      {f.body.map((b, i) => <Said key={i} b={b} />)}
      {onShow && <button type="button" className="primary sheet-cta" onClick={onShow}>Show the new run</button>}
    </StatusRow>
  );
}
