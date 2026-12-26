// What stands under Portfolio's rows: what is wrong with the book's checks, the sector weights, the next close, and Closed's sold list. The
// words come from lib/portfolioview.ts, which the web's page draws too.
import { View } from "react-native";
import type { Book } from "@kaibot/shared/book";
import type { Unfilled } from "@kaibot/shared/engineevents";
import { type Experiment, experimentTag, findExperiment } from "@kaibot/shared/experiment";
import { ruleName } from "@kaibot/shared/explain";
import { day, pct, signedMoney } from "@kaibot/shared/fmt";
import { type Sold, soldPct } from "@kaibot/shared/multiday";
import { type NextOrder, SOLD_PAGE, bookCheckWords, byDay, experimentNotes, nextClose, soldLine, soldNewest, stockName } from "@kaibot/shared/portfolioview";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListRow, SectionHead } from "../ui/Cards";
import { CompanyTile } from "../ui/CompanyTile";
import { Icon } from "../ui/Icon";
import { Change, ExpNotes, StockRow } from "../ui/StockParts";
import { T, type TextTone } from "../ui/Text";

const BAD = "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M9 9 l6 6 M15 9 l-6 6";
function Check({ label, text }: { label: string; text: string }) {
  const t = useTheme();
  return (
    <View accessible accessibilityLabel={`${label}: Problem: ${text}`} style={{ flexDirection: "row", gap: t.space[2] }}>
      <View style={{ paddingTop: 3 }}><Icon d={BAD} size={14} stroke={2.4} color={t.c.fail} /></View>
      <View style={{ flex: 1 }}><T size="cap" caps tone="text2">{label}</T><T size="sm">{text}</T></View>
    </View>
  );
}
/** Only what is wrong: Safety's rows "Stop orders" and "Records and broker" say both facts at all times. */
export function BookChecks({ b, exits, agree }: { b: Book; exits?: Record<string, string>; /** lib/usePortfolio booksAgree */ agree?: boolean }) {
  const t = useTheme(), { stops, books } = bookCheckWords(b, exits, false, agree);
  if (stops.ok && books.ok) return null;
  return (
    <View testID="book-checks" accessibilityRole="alert" accessibilityLiveRegion="polite" style={{ gap: t.space[2], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderRadius: t.radius.row, backgroundColor: t.c.surface2, borderWidth: 1, borderColor: t.c.fail }}>
      {!stops.ok && <Check label="Safety stops" text={stops.text} />}{!books.ok && <Check label="Books" text={books.text} />}
    </View>
  );
}

const STATE_TONE: Record<string, TextTone> = { filled: "up", refused: "down", canceled: "down" };
export function NextClose({ orders, extra, today }: { orders: NextOrder[]; extra: Unfilled[]; today: string }) {
  const n = nextClose(orders, extra, today);
  return (
    <View testID="next-close" style={{ gap: 12 }}>
      <SectionHead>{n.title}</SectionHead>
      <ListCard>{n.rows.map((r) => <ListRow key={r.key} lead={<CompanyTile symbol={r.symbol} size={40} />} title={r.symbol} sub={r.line} label={`${r.symbol}: ${r.line}, ${r.tag}`}
        end={<T size="cap" weight="600" tone={STATE_TONE[r.tone] ?? "text2"} style={{ maxWidth: 112, textAlign: "right" }}>{r.tag}</T>} />)}</ListCard>
    </View>
  );
}

/** The sold holdings, a card per day. A row has no sheet, so its line is whole. */
export function SoldList({ sold, exps, more, loading, failed, onMore }: { sold: Sold[]; exps: Experiment[]; more: boolean; loading: boolean; failed: boolean; onMore: () => void }) {
  const t = useTheme(), many = new Set(sold.map((x) => x.rule)).size > 1;
  return (
    <View accessibilityLabel="Sold from the pot" style={{ gap: t.space[4] }}>
      {byDay(sold, (x) => day(x.closed)).map((d) => (
        <View key={d.day} style={{ gap: t.space[3] }}><SectionHead count={`${d.rows.length} sold`}>{d.day}</SectionHead>
          <ListCard label={`Sold from the pot, ${d.day}`}>{d.rows.map((x) => {
            const p = soldPct(x), usd = x.pnl === null ? "—" : signedMoney(x.pnl), e = findExperiment(x.rule, exps), line = `${x.symbol}${many ? ` · ${ruleName(x.rule)}` : ""} · ${soldLine(x)}`;
            return <StockRow key={`${x.rule}-${x.symbol}-${x.closed}`} symbol={x.symbol} name={stockName(x.symbol)} lines={3} sub={line} flask={!!e} label={`${stockName(x.symbol)}, ${usd}${p !== null ? `, ${pct(p, 1)}` : ""}, ${line}${e ? `, ${experimentTag(e)}` : ""}`}
              end={<>{x.pnl === null ? <T size="sm" weight="600">—</T> : <Change v={x.pnl}>{usd}</Change>}{p !== null && <T size="cap" tone="text2">{pct(p, 1)}</T>}</>} />; })}</ListCard></View>))}
      <ExpNotes notes={experimentNotes(sold.map((x) => x.rule), exps)} />
      {more && <View style={{ gap: t.space[2] }}><T size="cap" tone="text2">{soldNewest(sold.length)}</T><Button small label={loading ? "Loading…" : `Show ${SOLD_PAGE} more`} busy={loading} onPress={onMore} />
        {failed && <T size="sm" tone="down" accessibilityRole="alert">{"Couldn't load more. Try again."}</T>}</View>}
    </View>
  );
}
