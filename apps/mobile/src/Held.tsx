// What stands in for a page while there is no run behind it (app/_layout.tsx puts it around every page).
import { openPage } from "@/openPage";
import { useQueryClient } from "@tanstack/react-query";
import { Redirect, usePathname } from "expo-router";
import { type ReactNode, useEffect, useState } from "react";
import { anchorFor } from "@kaibot/shared/glow";
import { pageHeading } from "@kaibot/shared/pagetitle";
import { hm } from "@kaibot/shared/shellstate";
import { OFFLINE } from "@kaibot/shared/writes";
import { useOnline } from "./net";
import { useFrame, useGate } from "./run";
import { StandIn } from "./safety/StandIn";
import { useTheme } from "./theme";
import { Button } from "./ui/Button";
import { Card } from "./ui/Card";
import { Screen } from "./ui/Screen";
import { PageShape } from "./ui/PageShape";
import { ErrorState } from "./ui/States";
import { T } from "./ui/Text";

/** What stands on a page that waits: its name and its skeleton, never an empty page. */
export function PageWait({ path }: { path: string }) {
  const name = pageHeading(path);
  return <>{name && <T size="xl" accessibilityRole="header">{name}</T>}<PageShape path={path} /></>;
}
/** True once `on` has lasted `ms`. */
function useLasting(on: boolean, ms: number): boolean {
  const [long, setLong] = useState(false);
  useEffect(() => {
    if (!on) return;
    const id = setTimeout(() => setLong(true), ms);
    return () => { clearTimeout(id); setLong(false); };
  }, [on, ms]);
  return on && long;
}
/** A page waits here while there is no run behind it: its skeleton, an error with a retry, or the first screen ("Start
 *  your first paper run"), as on the web. The pages that start a run need none. */
export function Held({ children, at }: { children: ReactNode; /** the tab page it stands around (app/(tabs)/_layout.tsx) */ at?: string }) {
  const now = usePathname(), path = at ?? now, gate = useGate(), qc = useQueryClient(), t = useTheme(), frame = useFrame(), online = useOnline(), kept = frame?.ctx.asOf;
  // Safety waits for the list of runs only, and not for long: Pause buying and Sell everything need none of it (audit 8,
  // W8-1, W8-6). They stay while their question is open or a command is on its way.
  const [held, setHeld] = useState(false), safety = path === "/safety", unread = !!gate && gate.kind !== "none" || (!gate && !!frame && !frame.runsLive), slow = useLasting(safety && unread, 1_500), failed = gate?.kind === "error";
  if (safety && (held || (unread && (slow || failed))))
    return <Screen anchor="engine" title="Safety" header={gate ? "plain" : undefined} tabs><StandIn run={null} title={!online ? OFFLINE.title : failed ? "Your runs couldn't load." : "Your run is still loading."} retry={failed ? gate.retry : () => { void qc.invalidateQueries({ queryKey: ["runs"] }); }} onHeld={setHeld} /></Screen>;
  // the last visit's figures are Home's only: every other page waits for live answers, and offline says so
  if (!gate && kept && path !== "/" && !(safety && frame.runsLive))
    return (
      <Screen anchor={anchorFor(path)} tabs>
        {!frame.cut ? <PageWait path={path} /> : <Card><T weight="600">{`Offline · as of ${hm(kept.at)}`}</T><T tone="text2">{`This page needs a connection. Home shows the figures from ${hm(kept.at)}.`}</T>
          <Button kind="link" label="Home" onPress={() => openPage("/")} style={{ marginTop: -t.space[2], minWidth: t.size.tap }} /></Card>}
      </Screen>
    );
  if (!gate || path === "/start" || path.startsWith("/profiles/")) return children;
  if (gate.kind === "none") return <Redirect href="/start" />;
  return <Screen anchor={anchorFor(path)} header="plain" tabs>{gate.kind === "error" ? <ErrorState what="Your runs" error={gate.error} retry={gate.retry} /> : <PageWait path={path} />}</Screen>;
}
