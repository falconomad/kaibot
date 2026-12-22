// What stands under Portfolio's rows: the book's checks, the sector weights, the next close, and Closed's sold list. The
// words come from lib/portfolioview.ts, which the web's page draws too.
import { View } from "react-native";
import type { Book } from "@kaibot/shared/book";
import type { Unfilled } from "@kaibot/shared/engineevents";
import { money, pct, signedMoney } from "@kaibot/shared/fmt";
import { type Sold, soldPct } from "@kaibot/shared/multiday";
import { type NextOrder, SOLD_PAGE, bookCheckWords, nextClose, sectorView, soldLine, soldNewest } from "@kaibot/shared/portfolioview";
import type { Level } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Accordion } from "../ui/Accordion";
import { Bars } from "../ui/Bars";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { CompanyTile } from "../ui/CompanyTile";
import { Icon } from "../ui/Icon";
import { Row, Rows } from "../ui/Row";
import { Figure, T, type TextTone } from "../ui/Text";

const RING = "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 ", OK = `${RING}M8 12.4 l2.7 2.7 L16 9.6`, BAD = `${RING}M9 9 l6 6 M15 9 l-6 6`;
function Check({ ok, label, text }: { ok: boolean; label: string; text: string }) {
  const t = useTheme();
  return (
    <View accessible accessibilityLabel={`${label}: ${ok ? "" : "Problem: "}${text}`} style={{ flexDirection: "row", gap: t.space[2] }}>
      <View style={{ paddingTop: 3 }}><Icon d={ok ? OK : BAD} size={14} stroke={2.4} color={ok ? t.c.pass : t.c.fail} /></View>
      <View style={{ flex: 1 }}><T size="cap" caps tone="text2">{label}</T><T size="sm">{text}</T></View>
    </View>
  );
}
export function BookChecks({ b, exits }: { b: Book; exits?: Record<string, string> }) {
  const t = useTheme(), { stops, books } = bookCheckWords(b, exits), bad = !stops.ok || !books.ok;
  return (
    <View testID="book-checks" accessibilityRole={bad ? "alert" : undefined} accessibilityLiveRegion="polite" style={{ gap: t.space[2], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderRadius: t.radius.row, backgroundColor: bad ? t.c.lossTint : t.c.surface2, borderWidth: bad ? 1 : 0, borderColor: t.c.fail }}>
      <Check ok={stops.ok} label="Safety stops" text={stops.text} /><Check ok={books.ok} label="Books" text={books.text} />
    </View>
  );
}

export function SectorFold({ book, level }: { book: Book; level: Level | null }) {
  const v = sectorView(book, level);
  if (!v) return null;
  if (v.none) return <T tone="text2">{v.none}</T>;
  const { w, cap } = v;
  return (
    <Accordion title="By sector" hint={v.summary}>
      <Bars label="Share of the pot by sector" cap={cap} rows={w.sectors.map((s) => ({ key: s.name, label: s.name, pct: s.pct }))}
        table={{ head: ["Sector", "Share of pot", "Value", "Stocks"], rows: w.sectors.map((s) => [s.name, `${s.pct.toFixed(1)}%`, money(s.value), String(s.stocks)]) }} />
      {v.cash && <T size="sm" tone="text2">{v.cash}</T>}
      {w.largest && <Bars label="Largest stock against the per-stock cap" cap={v.nameCap} rows={[{ key: w.largest.symbol, label: `Largest stock ${w.largest.symbol}`, pct: w.largest.pct }]}
        table={{ head: ["Stock", "Share of pot"], rows: [[w.largest.symbol, `${w.largest.pct.toFixed(1)}%`]] }} />}
    </Accordion>
  );
}

const STATE_TONE: Record<string, TextTone> = { filled: "up", refused: "down", canceled: "down" };
export function NextClose({ orders, extra, today }: { orders: NextOrder[]; extra: Unfilled[]; today: string }) {
  const t = useTheme(), n = nextClose(orders, extra, today);
  return (
    <Card testID="next-close">
      <T size="cap" weight="700" caps tone="text3" accessibilityRole="header">{n.title}</T>
      <View>{n.rows.map((r, i) => (
        <View key={r.key} accessible accessibilityLabel={`${r.symbol}: ${r.line}, ${r.tag}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], paddingVertical: t.space[3], borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>
          <CompanyTile symbol={r.symbol} size={40} />
          <View style={{ flex: 1, gap: 2 }}><T weight="600">{r.symbol}</T><T size="sm" tone="text2">{r.line}</T></View>
          <T size="sm" tone={STATE_TONE[r.tone] ?? "text2"} style={{ maxWidth: 112, textAlign: "right" }}>{r.tag}</T>
        </View>
      ))}</View>
    </Card>
  );
}

export function SoldList({ sold, more, loading, failed, onMore }: { sold: Sold[]; more: boolean; loading: boolean; failed: boolean; onMore: () => void }) {
  const t = useTheme();
  return (
    <Rows label="Sold from the pot">
      <View style={{ paddingHorizontal: t.space[4], paddingTop: t.space[4], paddingBottom: t.space[2], gap: t.space[1] }}>
        <T size="cap" weight="700" caps tone="text3" accessibilityRole="header">Sold from the pot</T>
        {more && <T size="cap" tone="text2">{soldNewest(sold.length)}</T>}
      </View>
      {sold.map((x) => {
        const p = soldPct(x), usd = x.pnl === null ? "—" : signedMoney(x.pnl);
        return <Row key={`${x.rule}-${x.symbol}-${x.closed}`} start={<CompanyTile symbol={x.symbol} size={44} />} title={x.symbol} sub={soldLine(x)} accessibilityLabel={`${x.symbol}, ${usd}${p !== null ? `, ${pct(p, 1)}` : ""}, ${soldLine(x)}`}
          end={<><Figure v={x.pnl}>{usd}</Figure>{p !== null && <Figure v={x.pnl} size="sm">{pct(p, 1)}</Figure>}</>} />;
      })}
      {more && <View style={{ paddingHorizontal: t.space[4], paddingVertical: t.space[3], gap: t.space[2] }}>
        <Button small label={loading ? "Loading…" : `Show ${SOLD_PAGE} more`} busy={loading} onPress={onMore} />
        {failed && <T size="sm" tone="down" accessibilityRole="alert">{"Couldn't load more. Try again."}</T>}
      </View>}
    </Rows>
  );
}
