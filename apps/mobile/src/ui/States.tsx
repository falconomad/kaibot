// The states every screen has, in the web's words (components/States.tsx, the offline strip in Shell.tsx).
import { useState, type ReactNode } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { DB_DOWN, DB_DOWN_WHY, dbUnreachable } from "@kaibot/shared/ownernotes";
import { hm } from "@kaibot/shared/shellstate";
import { useOnline } from "../net";
import { useTheme } from "../theme";
import { Button } from "./Button";
import { Card } from "./Card";
import { Icon } from "./Icon";
import { Skeleton } from "./Skeleton";
import { T } from "./Text";

export const Loading = ({ what, variant }: { what?: string; variant?: "dashboard" | "list" | "detail" }) => <Skeleton what={what} variant={variant} />;
const message = (e: unknown) => (e instanceof Error ? e.message : typeof e === "string" ? e : "unknown error");
const noConnection = (e: unknown) => /failed to fetch|load failed|fetch failed|networkerror|network request failed/i.test(message(e));

export function ErrorState({ what, error, retry, compact = false }: { what: string; error: unknown; retry?: () => void; compact?: boolean }) {
  const online = useOnline(), t = useTheme(), [more, setMore] = useState(false);
  const db = online && dbUnreachable(error), slow = db && /statement timeout|canceling statement/i.test(message(error));
  const body = (
    <View accessibilityRole="alert" style={{ gap: t.space[2] }}>
      <T weight="600">{slow ? `${NAME}'s database is slow to answer.` : db ? `${DB_DOWN}.` : `${what} couldn't load.`}</T>
      <T size="sm" tone="text2">{!online ? "You seem to be offline. Nothing in the engine changed." : db ? `${what} couldn't load. ${DB_DOWN_WHY}` : "The server didn't answer as expected. Nothing in the engine changed."}</T>
      {online && !noConnection(error) && (more ? <T size="cap" tone="text2" selectable>{message(error)}</T> : <Button kind="link" label="Details" onPress={() => setMore(true)} />)}
      {retry && <Button small label="Try again" onPress={retry} />}
    </View>
  );
  return compact ? body : <Card>{body}</Card>;
}
/** An empty list says what it is, what happens next and when, and offers one way on (`action`). */
export function EmptyState({ children, action, next, title }: { title?: string; children: ReactNode; action?: ReactNode; next?: string | null }) {
  const t = useTheme();
  return (
    <View style={{ alignItems: "center", gap: t.space[3], paddingVertical: t.space[8], paddingHorizontal: t.space[4] }}>
      <View style={{ width: 48, height: 48, borderRadius: t.radius.pill, backgroundColor: t.c.surface2, alignItems: "center", justifyContent: "center" }}><Icon d="empty" stroke={1.8} /></View>
      {title && <T size="lg" weight="600" accessibilityRole="header" style={{ textAlign: "center" }}>{title}</T>}
      <T size="sm" tone="text2" style={{ textAlign: "center" }}>{children}</T>
      {next ? <T size="sm" weight="500" style={{ textAlign: "center" }}>{next}</T> : null}
      {action}
    </View>
  );
}
/** A strip under the header (the web's `.riskstrip`): amber for a warning, red for a limit or a halt. */
export function NoteStrip({ tone, title, children, action }: { tone: "warn" | "breach"; title: string; children: ReactNode; action?: ReactNode }) {
  const t = useTheme();
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={{ backgroundColor: tone === "breach" ? t.c.lossTint : t.c.warnTint, borderBottomWidth: 1, borderColor: tone === "breach" ? t.c.fail : t.c.warnLine, paddingHorizontal: t.space[4], paddingVertical: t.space[2] }}>
      <T size="sm"><T size="sm" weight="600">{title}</T> {children}</T>{action}
    </View>
  );
}
/** The device has no connection: the figures stay, dated, and nothing below is live until it is back. */
export function OfflineNote({ since }: { since: number | null }) {
  return <NoteStrip tone="warn" title="This device is offline:">{`the figures below are from ${since ? hm(since) : "the last answer"} and do not update until the connection is back. The engine does not depend on this device.`}</NoteStrip>;
}
