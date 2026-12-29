// Results' "Download" (the web's components/Download.tsx; data and words: lib/useStatement.ts): the newest month's files,
// and in a sheet the statement of any month. A file goes to the phone's share sheet.
import { useState } from "react";
import { View } from "react-native";
import type { SeriesPoint } from "@kaibot/shared/book";
import { type Statement, monthWord, parseStatement } from "@kaibot/shared/statement";
import type { Run } from "@kaibot/shared/types";
import { runOver } from "@kaibot/shared/useResults";
import { DOWNLOAD_WORDS, type CsvFile, monthSoFar, statementFiles, statementMonths, statementView, useStatement } from "@kaibot/shared/useStatement";
import { TONE_ICON } from "@kaibot/shared/toneicons";
import { shareCsv } from "../share";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListRow, SectionHead } from "../ui/Cards";
import { Chip } from "../ui/Pill";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { ErrorState } from "../ui/States";
import { T } from "../ui/Text";

function Files({ run, series, s }: { run: Run; series: SeriesPoint[] | undefined; s: Statement | null }) {
  const t = useTheme(), [busy, setBusy] = useState<string | null>(null), [error, setError] = useState<string | null>(null);
  const share = async (f: CsvFile) => {
    if (!f.body || busy) return;
    setBusy(f.key); setError(null);
    try { await shareCsv(f.name, f.body()); } catch (e) { setError(`Not shared: ${e instanceof Error ? e.message : String(e)}.`); } finally { setBusy(null); }
  };
  return (
    <View style={{ gap: t.space[2] }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>{statementFiles(run, series, s).map((f) => <Button key={f.key} small label={f.label} hint="Opens the share sheet" disabled={!f.body} busy={busy === f.key} onPress={() => void share(f)} />)}</View>
      {error && <T size="sm" tone="down" accessibilityRole="alert">{error}</T>}
    </View>
  );
}
/** The month's statement and the newest month's files, each in its sheet (they share one query). */
export function DownloadCard({ run, series }: { run: Run; series: SeriesPoint[] | undefined }) {
  const t = useTheme(), q = useStatement(run, null), s = parseStatement(q.data), [open, setOpen] = useState<"statement" | "files" | null>(null), [last, setLast] = useState(open);
  const show = (k: "statement" | "files") => () => { setLast(k); setOpen(k); };
  return (
    <View style={{ gap: t.space[3] }}>
      <SectionHead count={s ? monthSoFar(s, runOver(run)) : undefined}>{DOWNLOAD_WORDS.title}</SectionHead>
      <ListCard>
        <ListRow icon={TONE_ICON.doc} tone="blue" title={DOWNLOAD_WORDS.open} sub={DOWNLOAD_WORDS.openSub} onPress={show("statement")} />
        <ListRow icon={TONE_ICON.download} tone="cyan" title={DOWNLOAD_WORDS.files} sub={DOWNLOAD_WORDS.filesSub} onPress={show("files")} />
      </ListCard>
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={last === "files" ? DOWNLOAD_WORDS.files : DOWNLOAD_WORDS.sheet} testID="statement-sheet">
        {last === "statement" && <Block run={run} series={series} />}
        {last === "files" && <>{q.isError && <ErrorState compact what="The statement" error={q.error} retry={() => void q.refetch()} />}<Files run={run} series={series} s={s} /></>}
      </Sheet>
    </View>
  );
}
function Block({ run, series }: { run: Run; series: SeriesPoint[] | undefined }) {
  const t = useTheme(), [month, setMonth] = useState<string | null>(null), q = useStatement(run, month), s = parseStatement(q.data), v = s && statementView(s, runOver(run));
  return (
    <>
      {q.isError && <ErrorState compact what="The statement" error={q.error} retry={() => void q.refetch()} />}
      {q.isPending && <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading the statement"><Bar h={220} s="box" /></View>}
      {!q.isPending && !q.isError && !s && <T size="sm" tone="text2">{DOWNLOAD_WORDS.none}</T>}
      {s && (
        <View style={{ gap: t.space[2] }}><T size="sm" tone="text2">{DOWNLOAD_WORDS.month}</T>
          <View accessibilityRole="radiogroup" accessibilityLabel={DOWNLOAD_WORDS.month} style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>{statementMonths(s).map((m) => <Chip key={m} role="radio" label={monthWord(m)} on={m === s.month} onPress={() => setMonth(m)} />)}</View></View>
      )}
      {v && (v.empty !== null ? <T size="sm" tone="text2">{v.empty}</T> : (
        <>
          <T size="sm" tone="text2">{v.head}</T>
          <View style={{ gap: t.space[1] }}>{v.rows.map((r) => <View key={r.k} accessible style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[4] }}><T size="sm" tone="text2" style={{ flex: 1, paddingLeft: r.sub ? t.space[3] : 0 }}>{r.k}</T><T>{r.v}{r.note ? <T tone="text2">{` ${r.note}`}</T> : null}</T></View>)}</View>
          <T size="sm" accessibilityRole={v.off ? "alert" : undefined}>{v.check}</T>
          {v.corporate && <T size="sm" tone="text2">{v.corporate}</T>}
        </>
      ))}
      <Files run={run} series={series} s={s} />
    </>
  );
}
