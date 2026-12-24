// kaibo://open?...: the button of a sign-in e-mail, handed over by the website's /open (lib/openlink.ts). Signed out, it signs
// in with it, once; signed in already, the link stays unused and the app opens as it is. The second factor and "whose
// dashboard is this" come after it as after a typed code.
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { readLink } from "@kaibot/shared/openlink";
import { notReached, useAuth } from "../auth";
import { T } from "../ui/Text";
import { Act, InPage, Problem, Title, WayIn } from "./Card";

/** The page is drawn anew when the session changes; a link is sent once all the same, and its answer kept. Only a request
 *  that did not get through, or that the server failed on, is forgotten: the next tap (here, or on the e-mail's button) sends
 *  the link again. Not so a `code` link: it works with the first try or not at all (auth.tsx, LINK_SPENT). */
const asked = new Map<string, Promise<string | null>>();

export function OpenLink() {
  const { state, entering, verifyLink } = useAuth();
  const q = useLocalSearchParams<Record<string, string>>();
  const search = new URLSearchParams(Object.entries(q).filter(([, v]) => typeof v === "string")).toString();
  const [turn, setTurn] = useState(0), [answer, setAnswer] = useState<{ err: string | null } | null>(null);
  const out = state.kind === "signedOut", link = readLink(search), bare = !link.code && !link.tokenHash && !link.failed;
  useEffect(() => {
    if (!out || bare) return;
    let on = true;
    if (!asked.has(search)) asked.set(search, verifyLink(readLink(search)));
    const sent = asked.get(search)!;
    void sent.then((err) => { if (notReached(err) && asked.get(search) === sent) asked.delete(search); if (on) setAnswer({ err }); });
    return () => { on = false; };
  }, [out, bare, search, verifyLink, turn]);
  // back to the page that was open, or on to the first one
  const to = state.kind === "signedIn" ? "/" : !out || bare || (answer && !answer.err && !entering) ? "/sign-in" : null;
  useEffect(() => { if (to) router.dismissTo(to); }, [to]);
  return (
    <WayIn glow><InPage>
      <Title>{answer?.err ? "Sign in" : "Opening kaibo…"}</Title>
      {answer?.err ? <Problem>{answer.err}</Problem> : <T tone="text2">One moment.</T>}
      {notReached(answer?.err ?? null) && <Act primary label="Try again" onPress={() => { setAnswer(null); setTurn((n) => n + 1); }} />}
      {answer?.err && <Act primary={!notReached(answer.err)} label="Go to sign-in" onPress={() => router.dismissTo("/sign-in")} />}
    </InPage></WayIn>
  );
}
