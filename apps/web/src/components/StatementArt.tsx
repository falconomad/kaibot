// The five drawings of the sign-up's statements (owner approved, 23 Dec 2026). One blue point, the point of the logo,
// goes through all of them. Drawn by place: a sixth statement would stand without a picture.
import type { ReactNode } from "react";

const point = (x: number, y: number, r = 17) => <circle className="sa-point" cx={x} cy={y} r={r} />;
const ART: { label: string; art: ReactNode }[] = [
  { label: "An empty coin", art: <><circle className="sa-line sa-turn" cx="140" cy="100" r="78" strokeDasharray="1 23.5" /><path className="sa-ghost" d="M104 100H176" />{point(140, 100)}</> },
  { label: "A line that rises and then falls lower", art: <><path className="sa-ghost sa-thin" d="M22 178H258" /><path className="sa-line sa-draw" pathLength={1} d="M30 122L78 66L118 96L160 34L236 148" />{point(236, 148)}</> },
  { label: "Two lines: paper ends higher than real", art: <><path className="sa-ghost" d="M30 160C90 150 120 60 214 34" strokeDasharray="1 23" /><path className="sa-line sa-draw" pathLength={1} d="M30 160C100 152 140 120 214 108" />{point(30, 160)}
    <text className="sa-word" x="232" y="40">Paper</text><text className="sa-word sa-strong" x="232" y="114">Real</text></> },
  { label: "A speech bubble with nothing in it", art: <><path className="sa-line sa-draw" pathLength={1} d="M62 24H218A24 24 0 0 1 242 48V118A24 24 0 0 1 218 142H122L82 178V142H62A24 24 0 0 1 38 118V48A24 24 0 0 1 62 24Z" /><path className="sa-ghost" d="M92 84h.1M188 84h.1" />{point(140, 84, 13)}</> },
  { label: "A road that forks", art: <><path className="sa-line" d="M140 184V112" /><path className="sa-line sa-draw" pathLength={1} d="M140 112C140 66 100 74 64 30" /><path className="sa-line sa-draw" pathLength={1} d="M140 112C140 66 180 74 216 30" /><path className="sa-line" d="M64 66V30H100M216 66V30H180" />{point(140, 116)}</> },
];

export function StatementArt({ index }: { index: number }) {
  const a = ART[index];
  return a ? <svg className="sa" viewBox="0 0 280 200" role="img" aria-label={a.label}>{a.art}</svg> : null;
}
