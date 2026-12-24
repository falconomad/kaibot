// A page that waits, in the shape of the page itself (the web's components/PageShapes.tsx): its cards and rows at the
// heights they have on a phone (measured 24 Dec 2026), so the real ones fade in where their grey ones stood. The first
// screen and a little more; what depends on the day's figures is left out.
import type { ReactNode } from "react";
import { View } from "react-native";
import { pageHeading } from "@kaibot/shared/pagetitle";
import { useTheme } from "../theme";
import { Bar, Skeleton } from "./Skeleton";

/** One line of text `h` high, its bar in the middle. */
const Line = ({ h, w, bar = 11 }: { h: number; w: number | `${number}%`; bar?: number }) => <View style={{ height: h, justifyContent: "center" }}><Bar w={w} h={bar} /></View>;
function Card({ children, h }: { children: ReactNode; h?: number }) {
  const t = useTheme();
  return <View style={{ minHeight: h, backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: 20, overflow: "hidden" }}>{children}</View>;
}
/** A list card: its rows' heights. */
function Rows({ hs, right = false, tile = 36 }: { hs: readonly number[]; right?: boolean; tile?: number }) {
  const t = useTheme();
  return (
    <Card>{hs.map((h, i) => (
      <View key={i} style={{ height: h, flexDirection: "row", alignItems: "center", gap: t.space[3], paddingHorizontal: 14, borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>
        <Bar w={tile} h={tile} s="box" />
        <View style={{ flex: 1, gap: t.space[2] }}><Bar w="50%" h={12} /><Bar w="35%" h={10} /></View>
        {right && <View style={{ alignItems: "flex-end", gap: t.space[2] }}><Bar w={72} h={12} /><Bar w={52} h={10} /></View>}
      </View>))}
    </Card>
  );
}
/** A section's heading, with SectionHead's own room around it. */
function Head({ w }: { w: number }) {
  const t = useTheme();
  return <View style={{ marginTop: t.space[2], marginBottom: -6, marginHorizontal: 2 }}><Line h={25} w={w} bar={14} /></View>;
}
/** The page's switch, the row's whole width. */
function Seg({ n = 3 }: { n?: number }) {
  const t = useTheme();
  return (
    <View style={{ height: 52, flexDirection: "row", gap: t.space[1], padding: 3, borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.pill, backgroundColor: t.c.surface }}>
      {Array.from({ length: n }, (_, i) => <View key={i} style={{ flex: 1 }}><Bar h="100%" s="chip" /></View>)}</View>
  );
}

function Home() {
  const t = useTheme(), side = { flexDirection: "row", justifyContent: "space-between" } as const;
  return (
    <>
      <View style={{ gap: t.space[1] }}>
        <Line h={25} w={80} bar={12} /><Line h={46} w={220} bar={32} />
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[1], columnGap: t.space[2] }}><Bar w={146} h={27} s="chip" /><Bar w={140} h={27} s="chip" /></View>
        <Line h={22} w="86%" />
        <View style={{ marginTop: t.space[2] }}><Bar h={48} s="box" /></View>
      </View>
      <Bar h={106} s="box" />
      <Card h={352}>
        <View style={{ flex: 1, padding: 14, gap: t.space[2] }}><Line h={22} w={250} /><Line h={18} w={140} bar={10} /><View style={{ flex: 1 }}><Bar h="100%" s="box" /></View>
          <View style={side}><Bar w={196} h={50} s="chip" /><Bar w={98} h={50} s="chip" /></View></View>
      </Card>
      <Head w={110} /><Rows hs={[70, 71, 71]} right tile={40} />
      <Head w={110} /><Rows hs={[60, 61]} />
    </>
  );
}
function Portfolio() {
  const t = useTheme();
  return (
    <>
      <Line h={25} w={230} /><Seg />
      <View style={{ alignItems: "center", gap: t.space[3] }}><View style={{ padding: t.space[3] }}><Bar w={236} h={236} s="chip" /></View>
        <View style={{ flexDirection: "row", alignSelf: "flex-start", gap: t.space[2] }}><Bar w={121} h={44} s="chip" /><Bar w={114} h={44} s="chip" /></View></View>
      <Head w={60} /><Rows hs={[85, 86, 86]} right tile={40} />
    </>
  );
}
function Activity() {
  const t = useTheme();
  return <><Line h={25} w={230} /><Seg /><View style={{ flexDirection: "row", gap: t.space[2], overflow: "hidden" }}>{[50, 80, 96, 113].map((w) => <Bar key={w} w={w} h={44} s="chip" />)}</View><Head w={90} /><Rows hs={[65, 66, 66, 66, 66, 66]} right tile={40} /></>;
}
const SHAPES: Record<string, () => ReactNode> = {
  "/": () => <Home />, "/positions": () => <Portfolio />, "/activity": () => <Activity />,
  "/rule/rules": () => <><Seg n={2} /><Rows hs={[97]} /><Bar h={52} s="chip" /><Head w={65} /><Line h={36} w="85%" /><Head w={132} /><Rows hs={[60, 61]} /><Head w={103} /><Rows hs={[60]} /></>,
  "/rule/lists": () => <><Seg n={2} /><Line h={45} w={120} /><Bar h={52} s="chip" /><Head w={58} /><Rows hs={[109, 110]} /><Rows hs={[60]} /></>,
  "/safety": () => <><Card><View style={{ height: 122, flexDirection: "row", alignItems: "center", gap: 16, padding: 16 }}><Bar w={76} h={76} s="chip" /><View style={{ flex: 1, gap: 8 }}><Bar w="45%" h={22} /><Bar w="80%" h={14} /></View></View></Card><Bar h={52} s="chip" /><Rows hs={[60]} /><Head w={107} /><Rows hs={[61, 62, 62, 61, 61]} /></>,
  "/more": () => <><Rows hs={[92, 93, 93]} tile={44} /><Rows hs={[60]} /></>,
};

/** `path`: the page's address. A page with no shape of its own gets the plain list. */
export function PageShape({ path }: { path: string }) {
  const t = useTheme(), at = path.replace(/(.)\/+$/, "$1"), shape = SHAPES[at];
  if (!shape) return <Skeleton titled={!!pageHeading(path)} />;
  return <View accessible accessibilityRole="progressbar" accessibilityLabel={`Loading ${at === "/" ? "Home" : pageHeading(path) ?? ""}`.trim()} style={{ gap: t.space[4] }}>{shape()}</View>;
}
