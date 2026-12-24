/** Shimmer placeholders shaped like the screen that's loading, so nothing jumps when data arrives.
 *  role="status" gives the "Loading" label somewhere to live: aria-label on a plain div is ignored by screen readers. */
import "./skeleton.css";

/** `s`: the shape it stands for (components/skeleton.css): a line of text, a row (box), a card, a chip. */
type Shape = "line" | "box" | "card" | "chip";
const Bar = ({ w = "100%", h = 14, s = "line" }: { w?: number | string; h?: number; s?: Shape }) => (
  <span className={`sk sk-${s}`} style={{ width: w, height: h }} />
);

export function Skeleton({ variant = "list" }: { variant?: "list" | "center" }) {
  if (variant === "center")
    return <div className="center" role="status" aria-busy="true" aria-label="Loading"><div className="sk-stack" style={{ width: "min(420px, 100%)" }}>
      <Bar w={140} h={20} /><Bar h={52} s="box" /><Bar h={52} s="chip" /></div></div>;
  return (
    <div className="sk-stack" role="status" aria-busy="true" aria-label="Loading">
      <Bar w={220} h={32} s="line" />
      <div className="sk-row">{[0, 1, 2].map((i) => <Bar key={i} h={92} s="card" />)}</div>
      {[0, 1, 2, 3, 4].map((i) => (
        <div key={i} style={{ display: "flex", alignItems: "center", gap: "var(--sp-4)" }}><Bar w={40} h={40} s="chip" /><Bar h={16} /><Bar w={90} h={16} /></div>
      ))}
    </div>
  );
}
