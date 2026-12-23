// kaibo://open?...: the button of a sign-in e-mail, handed over by the website's /open (lib/openlink.ts). Signed out, it signs
// in with it, once; signed in already, the link stays unused and the app opens as it is. The second factor and "whose
// dashboard is this" come after it as after a typed code.
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { readLink } from "@kaibot/shared/openlink";
import { useAuth } from "../auth";
import { T } from "../ui/Text";
import { Act, InPage, Problem, Title, WayIn } from "./Card";

/** The page is drawn anew when the session changes; a link is sent once all the same, and its answer kept. */
const asked = new Map<string, Promise<string | null>>();

export function OpenLink() {
  const { state, verifyLink } = useAuth();
  const q = useLocalSearchParams<Record<string, string>>();
  const search = new URLSearchParams(Object.entries(q).filter(([, v]) => typeof v === "string")).toString();
  const [answer, setAnswer] = useState<{ err: string | null } | null>(null);
  const out = state.kind === "signedOut", link = readLink(search), bare = !link.code && !link.tokenHash && !link.failed;
  useEffect(() => {
    if (!out || bare) return;
    let on = true;
    if (!asked.has(search)) asked.set(search, verifyLink(readLink(search)));
    void asked.get(search)!.then((err) => { if (on) setAnswer({ err }); });
    return () => { on = false; };
  }, [out, bare, search, verifyLink]);
  // back to the page that was open, or on to the first one
  const to = state.kind === "signedIn" ? "/" : !out || bare || (answer && !answer.err) ? "/sign-in" : null;
  useEffect(() => { if (to) router.dismissTo(to); }, [to]);
  return (
    <WayIn glow><InPage>
      <Title>{answer?.err ? "Sign in" : "Opening kaibo…"}</Title>
      {answer?.err ? <Problem>{answer.err}</Problem> : <T tone="text2">One moment.</T>}
      {answer?.err && <Act primary label="Go to sign-in" onPress={() => router.dismissTo("/sign-in")} />}
    </InPage></WayIn>
  );
}
