// D7-10 (#1669, docs/design/motion_loading_v5.md section 2): a skeleton in the shape of the page that is loading, chosen
// by address, so a cold start at /safety shows Safety's shape and the real page replaces it without anything moving.
// Drawn from the measured recipes in that spec (first screen only, plus one row; phone numbers, desktop in its columns).
// Left out on purpose: whatever depends on data (halt, decision and experiment notices, "Holding 4 of 5").
// It shows only after 300 ms (SKELETON_DELAY_MS): a page that is ready sooner shows no skeleton at all.
// Small on purpose: bars from a list of boxes, no page code. One role="status" per page; every bar aria-hidden.
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import "./skeleton.css";

export const SKELETON_DELAY_MS = 300;

export type SkeletonPage = "home" | "portfolio" | "closed" | "activity" | "rules" | "lists" | "rule" | "safety" | "more"
  | "results" | "settings" | "position" | "page";

/** The page a path shows, for its skeleton (page map v6: Portfolio is /positions, Rules is /rule/…). */
export function skeletonFor(pathname: string, search = ""): SkeletonPage {
  const p = pathname.replace(/\/+$/, "") || "/";
  if (p === "/") return "home";
  if (/^\/positions\/[^/]+$/.test(p)) return "position";
  if (p === "/positions") return /(?:^|[?&])(view|seg|tab)=closed\b/.test(search) ? "closed" : "portfolio";
  if (p === "/activity") return "activity";
  if (p === "/rule/rules") return "rules";
  if (p === "/rule/lists") return "lists";
  if (p === "/rule" || p.startsWith("/rule/rules/")) return "rule";
  if (p === "/safety") return "safety";
  if (p === "/more") return "more";
  if (p === "/results") return "results";
  if (p === "/settings") return "settings";
  return "page";
}

const NAMES: Record<SkeletonPage, string> = {
  home: "Home", portfolio: "Portfolio", closed: "Closed", activity: "Activity", rules: "Rules", lists: "Lists", rule: "Rule",
  safety: "Safety", more: "More", results: "Results", settings: "Settings", position: "the position", page: "the page",
};

/** A text line: a bar `h` px high (0.72 x the text's size), centred in the line it stands for. `w` in px or a CSS width. */
const L = ({ w, h = 12 }: { w: number | string; h?: number }) =>
  <span className="sk sk-line psk-l" style={{ width: w, "--h": `${h}px` } as CSSProperties} />;
/** A box: a control (pill), a tile (squircle), a chart (row corner). */
const B = ({ w = "100%", h, s = "box" }: { w?: number | string; h: number; s?: "box" | "chip" | "tile" }) =>
  <span className={`sk sk-${s === "tile" ? "box psk-tile" : s} psk-b`} style={{ width: w, height: h }} />;
/** A card drawn as itself (surface, hairline, corner) with bars inside. */
const Card = ({ children, h, className = "" }: { children?: ReactNode; h?: number; className?: string }) =>
  <div className={`psk-card ${className}`} style={h ? { minHeight: h } : undefined}>{children}</div>;
/** A list row of the real row's height: tile left, two lines left, two lines right. */
const Row = ({ h = 74, right = true, lines = 2 }: { h?: number; right?: boolean; lines?: 2 | 3 }) => (
  <div className="psk-row" style={{ minHeight: h }}>
    <B w={40} h={40} s="tile" />
    <div className="psk-col psk-grow"><L w="55%" h={13} /><L w="35%" h={11} />{lines === 3 && <L w="70%" h={11} />}</div>
    {right && <div className="psk-col psk-end"><L w={72} h={13} /><L w={52} h={11} /></div>}
  </div>
);
const Rows = ({ n, h, right, lines }: { n: number; h?: number; right?: boolean; lines?: 2 | 3 }) =>
  <Card className="psk-rows">{Array.from({ length: n }, (_, i) => <Row key={i} h={h} right={right} lines={lines} />)}</Card>;
/** The page's title (the 28 px title: a 20 px bar). */
const Title = ({ w }: { w: number }) => <L w={w} h={20} />;
const Seg = ({ w, parts = 3 }: { w: number | string; parts?: number }) => (
  <span className="psk-seg" style={{ width: w }}>{Array.from({ length: parts }, (_, i) => <span key={i} className="sk sk-chip psk-segpart" />)}</span>
);

function Shape({ page }: { page: SkeletonPage }) {
  switch (page) {
    case "home":
      return (
        <div className="psk-home">
          <div className="psk-col psk-home-top">
            <L w={80} /><L w={220} h={32} />
            <div className="psk-line2"><L w={137} /><L w={114} /></div>
          </div>
          <Card className="psk-peak" h={92}><L w={180} h={11} /><B h={4} s="chip" /></Card>
          <div className="psk-col psk-home-chart">
            <L w={160} /><L w={290} />
            <B h={170} />
            <Seg w={216} />
            <div className="psk-line2 psk-pair"><B h={48} s="chip" /><B h={48} s="chip" /></div>
          </div>
          <div className="psk-col psk-home-hold"><Title w={120} /><Rows n={3} /></div>
        </div>
      );
    case "portfolio":
    case "closed":
      return (
        <div className="psk-col">
          <Title w={107} /><L w={334} /><Seg w={259} />
          {page === "closed" ? <Card className="psk-rows"><div className="psk-cap"><L w={90} h={11} /></div>{[0, 1, 2, 3].map((i) => <Row key={i} />)}</Card> : <Rows n={4} />}
        </div>
      );
    case "activity":
      return (
        <div className="psk-col">
          <Title w={107} /><Seg w={259} />
          <div className="psk-line2 psk-wrap">{[64, 72, 60, 80, 68].map((w, i) => <B key={i} w={w} h={44} s="chip" />)}</div>
          <Card className="psk-rows"><div className="psk-cap"><L w={90} h={11} /></div>{[0, 1, 2, 3, 4].map((i) => <Row key={i} h={75} right={false} lines={3} />)}</Card>
        </div>
      );
    case "rules":
    case "lists":
      return (
        <div className="psk-col">
          <Title w={64} />
          <div className="psk-line2"><B w={186} h={52} s="chip" /><B w={108} h={52} s="chip" /></div>
          <Seg w={151} parts={2} />
          {page === "rules" ? (
            <><L w={330} /><L w={270} h={11} /><Card h={99}><L w="60%" h={13} /><L w="80%" h={11} /></Card></>
          ) : (
            <><L w={340} h={11} /><L w={340} h={11} /><L w={260} h={11} /><Seg w={198} parts={2} />
              <Card><L w={120} h={14} /><L w="90%" h={11} /><L w="70%" h={11} />
                <div className="psk-line2 psk-wrap"><B w={170} h={110} /><B w={170} h={110} /></div></Card></>
          )}
        </div>
      );
    case "rule":
      return (
        <div className="psk-col">
          <L w={52} /><Title w={52} />
          <Card><L w="50%" h={14} /><B w={96} h={32} s="chip" />
            {[0, 1, 2].map((i) => <div key={i} className="psk-col psk-pairs"><L w={60} h={11} /><L w={300} h={13} /><L w={240} h={13} /></div>)}
          </Card>
        </div>
      );
    case "safety":
      // the two button bars sit exactly where Pause buying and Sell everything will appear
      return (
        <div className="psk-col">
          <Title w={81} />
          <div className="psk-col psk-state"><L w={298} h={14} /><L w={103} /><L w={54} h={11} /></div>
          <Card h={318} className="psk-controls">
            <L w={100} h={14} /><L w="85%" h={13} /><L w="90%" h={13} /><L w="88%" h={13} /><L w="60%" h={13} />
            <B h={52} s="chip" /><B h={52} s="chip" />
          </Card>
        </div>
      );
    case "more":
      return (
        <div className="psk-col">
          <Title w={64} />
          <Card className="psk-rows">{[0, 1, 2].map((i) => (
            <div key={i} className="psk-row" style={{ minHeight: 68 }}><div className="psk-col psk-grow"><L w="45%" h={13} /><L w="70%" h={11} /></div></div>
          ))}</Card>
          <L w={250} h={11} /><B w={120} h={44} s="chip" />
        </div>
      );
    case "results":
      return (
        <div className="psk-col">
          <Title w={86} /><Seg w="100%" /><L w={165} h={11} />
          <Card h={248} className="psk-grid2">{[0, 1, 2, 3].map((i) => <div key={i} className="psk-col"><L w={80} h={11} /><L w={110} h={20} /></div>)}</Card>
          <Card h={401}><div className="psk-line2 psk-between"><div className="psk-col"><L w={160} /><L w={200} /></div><B w={88} h={44} s="chip" /></div><B h={260} /></Card>
        </div>
      );
    case "settings":
      return (
        <div className="psk-col">
          <Title w={99} /><L w={97} h={9} />
          <Card h={185}><L w={80} h={14} /><L w="85%" h={13} /><L w="60%" h={13} /><Seg w={240} /></Card>
          <Card h={140}><div className="psk-line2 psk-between"><div className="psk-col psk-grow"><L w={120} h={14} /><L w="85%" h={13} /><L w="80%" h={13} /><L w="50%" h={13} /></div><B w={32} h={20} s="chip" /></div></Card>
          <L w={97} h={9} /><Card h={140} />
        </div>
      );
    case "position":
      return (
        <div className="psk-col">
          <L w={60} />
          <Card h={242}><div className="psk-line2"><B w={40} h={40} s="tile" /><div className="psk-col"><L w={140} h={20} /><L w={100} h={20} /></div></div>
            <L w={200} h={11} /><L w={160} h={28} /><L w={180} h={11} /><L w={150} h={11} /></Card>
          <Card h={544}>{[0, 1, 2, 3, 4, 5, 6].map((i) => <div key={i} className="psk-line2 psk-between"><L w={110} h={11} /><L w={90} h={13} /></div>)}</Card>
        </div>
      );
    default:
      return <div className="psk-col"><Title w={140} /><L w={300} /><Rows n={4} /></div>;
  }
}

/** The page's skeleton, shown only once SKELETON_DELAY_MS have passed (`delay={0}` to draw it at once, e.g. in a test). */
export function PageSkeleton({ page, delay = SKELETON_DELAY_MS }: { page: SkeletonPage; delay?: number }) {
  const [shown, setShown] = useState(delay <= 0);
  useEffect(() => {
    if (delay <= 0) return;
    const t = setTimeout(() => setShown(true), delay);
    return () => clearTimeout(t);
  }, [delay]);
  return (
    <div className="psk" role="status" aria-busy="true" aria-label={`Loading ${NAMES[page]}`} data-page={page}>
      {shown && <div aria-hidden="true"><Shape page={page} /></div>}
    </div>
  );
}

/** A card that loads on its own inside a drawn page: text lines in place of the word "Loading…" (spec section 2, point 5). */
export function SkLines({ label, widths = ["80%", "55%"], h = 13 }: { label: string; widths?: (number | string)[]; h?: number }) {
  return (
    <span className="psk psk-col psk-lines" role="status" aria-label={label}>
      <span className="psk-col" aria-hidden="true">{widths.map((w, i) => <L key={i} w={w} h={h} />)}</span>
    </span>
  );
}
