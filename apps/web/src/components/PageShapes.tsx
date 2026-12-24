// D7-10 (#1669, motion_loading_v5.md section 2): the measured page shapes for PageSkeleton, and SkLines for a card
// that loads inside a drawn page. A chunk of its own (with pageskeleton.css), loaded when a skeleton mounts.
import { type CSSProperties, type ReactNode } from "react";
import { readShape } from "../lib/rulesshape";
import type { SkeletonPage } from "./PageSkeleton";
import { reservedHeight } from "./Reserve";
import "./skeleton.css";
import "./pageskeleton.css";

/** A text line: a bar `h` px high (0.72 x the text's size), centred in the line it stands for. `w` in px or a CSS width. */
const L = ({ w, h = 12 }: { w: number | string; h?: number }) =>
  <span className="sk sk-line psk-l" style={{ width: w, "--h": `${h}px` } as CSSProperties} />;
/** A box: a control (pill), a tile (squircle), a chart (row corner). */
const B = ({ w = "100%", h, s = "box" }: { w?: number | string; h: number; s?: "box" | "chip" | "tile" }) =>
  <span className={`sk sk-${s === "tile" ? "box psk-tile" : s} psk-b`} style={{ width: w, height: h }} />;
type Sizes = CSSProperties & { "--p"?: string; "--d"?: string };
/** Heights as measured on the pages (24 Dec 2026): `p` on a phone, `d` from 761 px on (pageskeleton.css .psk-tall). */
const tall = (p: number, d = p): Sizes => ({ "--p": `${p}px`, "--d": `${d}px` });
/** A card drawn as itself (surface, hairline, corner) with bars inside. */
const Card = ({ children, p, d, className = "" }: { children?: ReactNode; p?: number; d?: number; className?: string }) =>
  <div className={`psk-card psk-tall ${className}`} style={p ? tall(p, d) : undefined}>{children}</div>;
/** A line or a figure of the height it takes on the page, its bar in the middle. */
const Line = ({ p, d, children }: { p: number; d?: number; children: ReactNode }) => <div className="psk-line psk-tall" style={tall(p, d)}>{children}</div>;
/** A list row of the real row's height: tile left, two lines left, two lines right. */
const Row = ({ p, d, right = false, tile = 36 }: { p: number; d?: number; right?: boolean; tile?: number }) => (
  <div className="psk-row psk-tall" style={tall(p, d)}>
    <B w={tile} h={tile} s="tile" />
    <div className="psk-col psk-grow"><L w="55%" h={12} /><L w="35%" h={10} /></div>
    {right && <div className="psk-col psk-end"><L w={72} h={12} /><L w={52} h={10} /></div>}
  </div>
);
/** A list card: its rows' heights, a phone's (and a desktop's where they differ). */
const Rows = ({ p, d = p, right, tile }: { p: readonly number[]; d?: readonly number[]; right?: boolean; tile?: number }) =>
  <Card className="psk-rows">{p.map((h, i) => <Row key={i} p={h} d={d[i] ?? h} right={right} tile={tile} />)}</Card>;
/** A list under its heading. */
const Section = ({ w, children }: { w: number; children: ReactNode }) => <div><div className="psk-head"><L w={w} h={14} /></div>{children}</div>;
/** The page's title (the 28 px title: a 20 px bar). */
const Title = ({ w }: { w: number }) => <span className="psk-title"><L w={w} h={20} /></span>;
/** The page's switch: as wide as a phone, on a desktop `w`. */
const Seg = ({ w, parts = 3 }: { w: number; parts?: number }) => (
  <span className="psk-seg" style={{ "--w": `${w}px` } as CSSProperties}>{Array.from({ length: parts }, (_, i) => <span key={i} className="sk sk-chip psk-segpart" />)}</span>
);
/** The round back button and the name of the page it leads to. */
const Back = ({ w }: { w: number }) => <div className="psk-line2"><B w={40} h={44} s="chip" /><L w={w} h={11} /></div>;
/** A page's one state: the ring or tile with its words, and three facts under it. */
const Status = ({ p, d, tile = 76 }: { p: number; d: number; tile?: number }) => (
  <Card className="psk-rows">
    <div className="psk-row psk-tall" style={tall(p, d)}><B w={tile} h={tile} s={tile > 48 ? "chip" : "tile"} /><div className="psk-col psk-grow"><L w="45%" h={18} /><L w="80%" h={11} /></div></div>
    <div className="psk-row psk-facts">{[0, 1, 2].map((i) => <div key={i} className="psk-col"><L w="70%" h={10} /><L w="50%" h={11} /></div>)}</div>
  </Card>
);
/** Portfolio's top: the line under the name, and the switch. */
const PosHead = () => <><Line p={26}><L w={230} h={11} /></Line><Seg w={247} /></>;

/** Home's late blocks as high as they were the last time on this device (components/Reserve.tsx). */
const kept = (id: string, base: number) => reservedHeight(id, window.innerWidth) ?? base;
const NEXT = 49; // Home's "Next" card
function Pot() {
  const h = kept("pot", NEXT + 12), over = h - NEXT - 12, lines = Math.max(0, Math.round((h < NEXT ? h : over) / 21));
  return (
    <div className="psk-pot" style={{ height: h }}>
      {lines > 0 && <div className="psk-potlines">{Array.from({ length: lines }, (_, i) => <L key={i} w={i % 2 ? "60%" : "92%"} h={11} />)}</div>}
      {h >= NEXT && <B h={NEXT} />}
    </div>
  );
}

export function Shape({ page }: { page: SkeletonPage }) {
  switch (page) {
    case "home": {
      const news = kept("news", 106);
      return (
        <div className="psk-page psk-home">
          <div className="psk-band">
            <div className="psk-hero">
              <Line p={26}><L w={80} /></Line>
              <Line p={46} d={63}><L w={220} h={32} /></Line>
              <div className="psk-changes"><B w={154} h={27} s="chip" /><B w={199} h={27} s="chip" /><L w="86%" h={11} /></div>
              <Pot />
            </div>
            <div className="psk-side">
              <Card d={93} className="psk-peak"><L w={120} h={10} /><L w={180} h={11} /><B h={4} s="chip" /></Card>
              {news > 0 && <B h={news} />}
            </div>
          </div>
          <Card p={352} d={416} className="psk-home-chart">
            <Line p={23}><L w={250} h={11} /></Line><Line p={20}><L w={140} h={10} /></Line>
            <div className="sk sk-box psk-grow" />
            <div className="psk-line2 psk-between"><B w={196} h={50} s="chip" /><B w={98} h={50} s="chip" /></div>
          </Card>
          <div className="psk-home-hold"><Line p={44}><L w={110} h={14} /></Line><Rows p={[70, 71, 71]} right tile={40} /></div>
          <div className="psk-home-know"><Line p={38}><L w={110} h={14} /></Line><Rows p={[60, 61]} /></div>
        </div>
      );
    }
    case "portfolio":
      return (
        <div className="psk-page">
          <div className="psk-top"><PosHead />
            <div className="psk-ring"><B w={236} h={236} s="chip" /><div><div className="psk-line2"><B w={121} h={44} s="chip" /><B w={114} h={44} s="chip" /></div><Line p={39} d={44}><L w={250} h={10} /></Line></div></div></div>
          <div className="psk-stocks"><Section w={60}><Rows p={[85, 86, 86, 86]} d={[61, 53, 53, 53]} right tile={36} /></Section></div>
        </div>
      );
    case "closed":
      return <div className="psk-page"><div className="psk-top"><PosHead /></div>{[2, 4].map((n) => <Section key={n} w={90}><Rows p={[65, 66, 66, 66].slice(0, n)} right tile={40} /></Section>)}</div>;
    case "activity":
      return (
        <div className="psk-page">
          <div className="psk-top"><PosHead /><Line p={48} d={77}><div className="psk-line2 psk-chips">{[50, 80, 96, 113].map((w) => <B key={w} w={w} h={44} s="chip" />)}</div></Line></div>
          <Section w={90}><Rows p={[65, 66, 66, 66, 66, 66]} right tile={40} /></Section>
        </div>
      );
    case "rules": {
      const [mine, cards, lists] = readShape();
      const rows = (n: number) => <Rows p={Array.from({ length: n }, (_, i) => (i ? 61 : 60))} />;
      return (
        <div className="psk-page">
          <Seg w={144} parts={2} />
          <div className="psk-now"><Rows p={[97]} d={[79]} /><B h={52} s="chip" /></div>
          <Section w={65}>{mine ? rows(mine) : <Line p={45} d={23}><L w="80%" h={11} /></Line>}</Section>
          {cards > 0 && <Section w={132}>{rows(cards)}</Section>}
          <Section w={103}>{rows(lists)}</Section>
        </div>
      );
    }
    case "lists":
      return (
        <div className="psk-page">
          <Seg w={144} parts={2} />
          <Line p={45}><div className="psk-line2"><L w={51} /><L w={53} /></div></Line>
          <span className="psk-wide"><B h={52} s="chip" /></span>
          <Section w={58}><Rows p={[109, 110]} /></Section>
          <Rows p={[60]} />
        </div>
      );
    case "rule":
      return (
        <div className="psk-page">
          <Back w={43} />
          <div className="psk-rule">
            <div className="psk-page"><Status p={115} d={95} tile={56} /><Section w={99}><Rows p={[83, 104, 104, 104]} d={[63, 64, 84, 64, 64]} /></Section></div>
            <div className="psk-page psk-desk"><Card p={220}><L w={170} h={14} /><L w="60%" /><L w="75%" /><L w="70%" /></Card><Card p={196}><L w={150} h={14} /><L w="80%" /><L w="75%" /></Card></div>
          </div>
        </div>
      );
    case "safety": {
      // the button bar and the row under it sit exactly where Pause buying and Sell everything will appear
      const notes = kept("safety-notes", 0);
      return (
        <div className="psk-page psk-safety">
          <div className="psk-top2"><Status p={122} d={108} />{notes > 0 && <B h={notes} />}</div>
          <div className="psk-controls"><Line p={20}><L w={250} h={10} /></Line><B h={52} s="chip" /><Line p={39}><L w="85%" h={10} /></Line><Rows p={[60]} /></div>
          <div className="psk-checks"><Section w={107}><Rows p={[61, 62, 62, 61, 61]} /></Section></div>
        </div>
      );
    }
    case "more":
      return <div className="psk-page"><Title w={64} /><Rows p={[92, 93, 93]} /><Rows p={[60]} /><Line p={18}><L w={250} h={10} /></Line></div>;
    case "results":
      return (
        <div className="psk-page">
          <Line p={44}><L w={86} h={20} /></Line><Seg w={480} />
          <Card p={457} d={470}><Line p={20}><L w={150} h={10} /></Line><Line p={46}><L w={180} h={28} /></Line>
            {[178, 280, 224].map((w) => <L key={w} w={w} h={11} />)}<div className="sk sk-box psk-grow" /><div className="psk-line2 psk-between"><B w={196} h={50} s="chip" /><B w={91} h={44} s="chip" /></div></Card>
          <Card className="psk-rows"><div className="psk-row psk-facts">{[0, 1, 2].map((i) => <div key={i} className="psk-col"><L w="70%" h={10} /><L w="50%" h={11} /></div>)}</div><div className="psk-row psk-tall" style={tall(81, 44)}><L w="80%" h={11} /></div></Card>
          <Section w={111}><Rows p={[77, 78, 78]} /></Section>
        </div>
      );
    case "settings":
      return (
        <div className="psk-page">
          <Line p={44}><L w={99} h={20} /></Line>
          <div className="psk-set"><Section w={95}><Rows p={[60, 70, 78, 61]} d={[60, 70, 67, 61]} /></Section><Section w={133}><Rows p={[77, 78, 61, 96]} d={[77, 78, 61, 61]} /></Section></div>
        </div>
      );
    case "position":
      return (
        <div className="psk-page">
          <Back w={66} /><Status p={97} d={97} tile={48} />
          <Card p={228} d={250}><div className="sk sk-box psk-grow" /></Card>
          <Section w={76}><Rows p={[60, 161, 61, 61]} d={[60, 85, 61, 61]} /></Section>
        </div>
      );
    default:
      return <div className="psk-page"><Title w={140} /><L w={300} /><Rows p={[74, 74, 74, 74]} /></div>;
  }
}

/** A card that loads on its own inside a drawn page: text lines in place of the word "Loading…" (spec section 2, point 5). */
export function SkLines({ label, widths = ["80%", "55%"], h = 13 }: { label: string; widths?: (number | string)[]; h?: number }) {
  return (
    <span className="psk psk-col psk-lines" role="status" aria-label={label}>
      <span className="psk-col" aria-hidden="true">{widths.map((w, i) => <L key={i} w={w} h={h} />)}</span>
    </span>
  );
}

