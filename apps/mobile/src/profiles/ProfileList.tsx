// Settings: "Your profiles" (the web's profiles/ProfileList.tsx; the state is profiles/useProfileList.ts): each opens a
// sheet with its facts and a quiet "Delete profile", which asks first. While it is being sent nothing closes the sheet.
import { useRouter } from "expo-router";
import { View } from "react-native";
import { ILL } from "@kaibot/shared/profiles/ill";
import { DELETE_WORDS, profileFacts, profileSub, useProfileList } from "@kaibot/shared/profiles/useProfileList";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { useHold } from "../ui/InOrder";
import { ListCard, ListRow, SectionHead } from "../ui/Cards";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { Picture } from "../ui/Tile";

export function ProfileList() {
  const t = useTheme(), router = useRouter(), l = useProfileList(), { p, why, asking } = l;
  useHold(l.q.isLoading);
  if (l.q.isError && !l.q.data) return <View style={{ gap: t.space[2] }}><T tone="text2">{DELETE_WORDS.failed}</T><Button small label="Try again" onPress={() => void l.q.refetch()} /></View>;
  if (!l.list.length && !l.done) return null;
  return (
    <View style={{ gap: t.space[3] }}>
      <SectionHead count={String(l.list.length)}>Your profiles</SectionHead>
      {l.done ? <T size="sm" tone="text2" accessibilityLiveRegion="polite">{l.done}</T> : null}
      {l.list.length > 0 && <ListCard label="Your profiles">{l.list.map((x) => <ListRow key={x.id} title={x.name} sub={profileSub(x, l.sides)} lead={<Picture size={40} shapes={ILL[x.kind]} hue={t.profile(x.kind).hue} />} onPress={() => l.open(x)} />)}</ListCard>}
      <Sheet open={!!p} onClose={l.close} busy={l.busy} title={!p ? "" : asking ? DELETE_WORDS.title(p.name) : p.name}
        footer={p && asking ? <>
          <Button full primary label={DELETE_WORDS.keep} disabled={l.busy} onPress={l.keep} />
          <Button full kind="destructive" label={l.busy ? DELETE_WORDS.busy : DELETE_WORDS.row} busy={l.busy} disabled={!!why} onPress={l.remove} testID="delete-profile" />
        </> : undefined}>
        {p && (asking ? <><T>{DELETE_WORDS.text}</T>{l.error && <T tone="down" accessibilityRole="alert">{l.error}</T>}</> : (
          <>
            <T>{profileFacts(p)}</T>
            {p.kind === "custom" && <Button kind="link" label={DELETE_WORDS.settings} onPress={() => { l.close(); router.push(`/profiles/custom/${p.id}`); }} />}
            <Press onPress={l.ask} disabled={!!why} accessibilityLabel={DELETE_WORDS.row} accessibilityHint={why ?? "Asks first"} style={{ minHeight: t.size.row, justifyContent: "center", borderTopWidth: 1, borderTopColor: t.c.line }}><T style={{ color: why ? t.c.text3 : t.c.loss }}>{DELETE_WORDS.row}</T></Press>
            {why && <T size="sm" tone="text2">{why}</T>}
          </>))}
      </Sheet>
    </View>
  );
}
