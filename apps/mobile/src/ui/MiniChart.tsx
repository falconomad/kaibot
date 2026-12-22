import Svg, { Circle, Polygon, Polyline } from "react-native-svg";
import { useTheme, type Tone } from "../theme";
/** The pot since the start, small, on a tile (the web's MiniChart); nothing with fewer than two figures. */
export function MiniChart({ values, tone = "cyan" }: { values: number[]; tone?: Tone }) {
  const t = useTheme(), c = t.tone(tone), v = values.filter((n) => Number.isFinite(n));
  if (v.length < 2) return null;
  const lo = Math.min(...v), hi = Math.max(...v), x = (i: number) => (i / (v.length - 1)) * 110 + 1, y = (n: number) => 48 - ((n - lo) / (hi - lo || 1)) * 42;
  const pts = v.map((n, i) => `${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" ");
  return (
    <Svg width={116} height={54} viewBox="0 0 116 54" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Polygon points={`1,54 ${pts} 111,54`} fill={c.c} fillOpacity={0.18} /><Polyline points={pts} fill="none" stroke={c.c} strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" /><Circle cx={111} cy={y(v[v.length - 1])} r={4} fill={c.c} />
    </Svg>
  );
}
