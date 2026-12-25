// What an invited member sees, as the web's pages/Member.tsx: their own account, and nothing of the owner's run. Since
// migration 0122 (owner, 23 Dec 2026) also what we agreed, to read and keep; new terms are asked for before anything else,
// and a no keeps the earlier version; the account can be deleted here. Before terms are published none of it shows.
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { AppState, ScrollView, View } from "react-native";
import { AGREE_WORDS as W, type MyAgreement, acceptAgreement, accountGone, agreementFile, dayTime, declineAgreement, deleteAccount, longDay, myAgreement } from "@kaibot/shared/agreement";
import { NAME } from "@kaibot/shared/brand";
import { mayHaveArrived } from "@kaibot/shared/errorwords";
import { MEMBER_WHY, WELCOME } from "@kaibot/shared/signinwords";
import { useAuth } from "../auth";
import { shareText } from "../share";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { TickLine } from "../ui/Picked";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { app, flat, useEdges } from "../ui/platform";
import { AgreementText, PrivacySheet, Version } from "./Agreement";
import { Act, Head, Problem } from "./Card";

type Done = (m: MyAgreement | null) => void;

export function Member({ name }: { name: string | null }) {
  const { signOut } = useAuth();
  const [mine, setMine] = useState<MyAgreement | null | undefined>(undefined), [failed, setFailed] = useState(false);
  const turn = useRef(0), [answered, setAnswered] = useState(false);
  // a reply that an answer or a newer question has overtaken is dropped; without a reply, what is on screen stays
  const load = useCallback(() => { const n = ++turn.current; myAgreement().then((m) => { if (n === turn.current) { setFailed(false); setMine(m); } }, () => { if (n === turn.current) { setMine((was) => was ?? null); setFailed(true); } }); }, []);
  const done: Done = (m) => { turn.current++; setFailed(false); setAnswered(true); setMine(m); };
  // the app stays in memory for days: coming back to it is the "next visit" that asks for new terms
  useEffect(() => { load(); const s = AppState.addEventListener("change", (a) => { if (a === "active") load(); }); return () => s.remove(); }, [load]);
  const out = <Act label="Sign out" onPress={() => void signOut()} />;
  if (mine?.ask && mine.docs) {
    const old = mine.agreed;
    return (
      <Cards key="ask">
        <Box><Head here={false}>{old ? "The terms changed" : "The agreement"}</Head>
          <T tone="text2">{old ? `This is different from what you agreed to on ${longDay(old.at)}.` : `Your account is older than ${NAME}'s terms of use. Please read them now. ${W.binding}`}</T>
          <AskBody mine={mine} done={done} />{out}</Box>
        <Leave />
      </Cards>
    );
  }
  return (
    <Cards key="page">
      <Box><Head here={answered}>{WELCOME(name)}</Head>
        <T tone="text2">{MEMBER_WHY}</T>
        {mine === undefined && <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading your agreement"><Bar w="60%" /></View>}
        {failed && !mine && <View><T tone="text2" accessibilityLiveRegion="polite">{"Your agreement couldn't load."}</T><Button kind="link" label="Try again" onPress={load} /></View>}
        {out}</Box>
      {mine?.agreed && <Copy mine={mine} done={done} />}
      {mine?.required && <Leave />}
    </Cards>
  );
}

/** The copy we keep, theirs to read and save; and, after a no, the newer version they can still agree to. */
function Copy({ mine, done }: { mine: MyAgreement; done: Done }) {
  const t = useTheme(), [open, setOpen] = useState<"copy" | "newer" | "notice" | null>(null), [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  const { agreed, privacy, docs } = mine, file = agreementFile(mine), close = () => setOpen(null);
  if (!agreed || !file) return null;
  const newer = docs && docs.terms.sha256 !== agreed.sha256 ? docs.terms : null, notes = docs && privacy && docs.privacy.sha256 !== privacy.sha256 ? docs.privacy : null;
  const save = async () => { setErr(""); try { await shareText(file.name, file.body); } catch { setErr("The file couldn't be shared. Try again, or read the agreement here."); } };
  return (
    <Box>
      <T size="lg" weight="600" accessibilityRole="header">What we agreed</T>
      <View><Row k="Terms of use" v={`Version ${agreed.version}`} /><Row k="Agreed on" v={dayTime(agreed.at)} />{privacy && <Row k="Privacy notice" v={`Version ${privacy.version}`} />}</View>
      <View style={{ flexDirection: "row", gap: t.space[3] }}><View style={{ flex: 1 }}><Act label="Read" onPress={() => setOpen("copy")} /></View><View style={{ flex: 1 }}><Act label="Save a copy" onPress={() => void save()} /></View></View>
      {!!err && <Problem>{err}</Problem>}
      {newer && <View><T size="sm" tone="text2">{`You kept version ${agreed.version}.`}</T><Button kind="link" label={`See version ${newer.version}`} onPress={() => setOpen("newer")} /></View>}
      {notes && <View><T size="sm" tone="text2">{`The privacy notice is now version ${notes.version}.`}</T><Button kind="link" label="Read it" onPress={() => setOpen("notice")} /></View>}
      {newer && <Sheet open={open === "newer"} onClose={close} busy={busy} title={`Version ${newer.version}`}><AskBody mine={mine} done={(m) => { setBusy(false); done(m); }} later onBusy={setBusy} /></Sheet>}
      {notes && <PrivacySheet doc={notes} open={open === "notice"} onClose={close} />}
      <Sheet open={open === "copy"} onClose={close} title="What we agreed">
        <T size="lg" weight="600" accessibilityRole="header">Terms of use</T><Version doc={agreed} /><AgreementText doc={agreed} />
        {privacy && <><T size="lg" weight="600" accessibilityRole="header">Privacy notice</T><Version doc={privacy} /><AgreementText doc={privacy} /></>}
      </Sheet>
    </Box>
  );
}
function Row({ k, v }: { k: string; v: string }) {
  const t = useTheme();
  return <View accessible style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[4], paddingVertical: t.space[3], borderTopWidth: 1, borderTopColor: t.c.line }}><T tone="text2" style={{ flexShrink: 0 }}>{k}</T><T weight="600" style={{ flexShrink: 1, textAlign: "right" }}>{v}</T></View>;
}

/** What changed, all of it one tap away, and the two answers. `later`: opened again after a no, so there is only the yes. */
function AskBody({ mine, done, later = false, onBusy }: { mine: MyAgreement; done: Done; later?: boolean; onBusy?: (b: boolean) => void }) {
  const t = useTheme(), old = mine.agreed, { terms, privacy } = mine.docs!, changes = old ? terms.changes : [];
  const [all, setAll] = useState(false), [notice, setNotice] = useState(false);
  // a tick is for the text it was made under: newer terms come with empty boxes
  const [ticks, setTicks] = useState({ of: terms.sha256, agree: false, adult: false }), { agree, adult } = ticks.of === terms.sha256 ? ticks : { agree: false, adult: false };
  const tick = (o: { agree?: boolean; adult?: boolean }) => setTicks({ of: terms.sha256, agree, adult, ...o });
  const [busy, setWait] = useState(false), setBusy = (b: boolean) => { setWait(b); onBusy?.(b); };
  const [err, setErr] = useState("");
  const several = new Set(changes.map((x) => x.version)).size > 1;
  const answer = async (yes: boolean) => {
    if (busy) return;
    if (yes && !old && !(agree && adult)) { setErr(W.both); return; }
    setBusy(true); setErr("");
    try {
      done(yes ? await acceptAgreement(terms.sha256, old ? null : adult, app) : await declineAgreement(terms.sha256, app));
      return;
    } catch (e) {
      // the answer may have arrived although its reply did not, or newer terms came while this was open: look again
      const now = await myAgreement().catch(() => null);
      if (now && (!now.ask && !later || now.agreed?.sha256 === terms.sha256)) { done(now); return; }
      if (now?.docs && now.docs.terms.sha256 !== terms.sha256) { setErr(W.updated); setBusy(false); done(now); return; }
      setErr(`${now || !mayHaveArrived(e) ? "Your answer wasn't saved." : "We couldn't confirm that your answer was saved."} Check your connection and try again.`);
    }
    setBusy(false);
  };
  const part = (name: string, words: string, fresh = false) => <View style={{ gap: t.space[1] }}><T size="sm" weight="600" tone={fresh ? "accent" : "text3"}>{name}</T><T tone="text2">{words}</T></View>;
  return (
    <View style={{ gap: t.space[4] }}>
      {changes.map((c, i) => (
        <View key={i} style={{ gap: t.space[3], paddingTop: t.space[4], borderTopWidth: 1, borderTopColor: t.c.line }}>
          <T weight="600" accessibilityRole="header">{c.title}</T>{!!c.version && several && <T size="sm" tone="text2">{`Since version ${c.version}`}</T>}
          {!!c.before && part("Before", c.before)}{!!c.after && part("New", c.after, true)}</View>
      ))}
      {all || !changes.length ? <AgreementText doc={terms} /> : <Act label={`Read all of version ${terms.version}`} onPress={() => setAll(true)} />}
      {!old && <View><TickLine on={agree} onChange={(v) => tick({ agree: v })}>{W.terms}</TickLine><TickLine on={adult} onChange={(v) => tick({ adult: v })}>{W.adult}</TickLine></View>}
      {old && !later && <T size="sm" tone="text2">{`If you say no, version ${old.version} stays valid until you or we end it.`}</T>}
      {!!err && <Problem>{err}</Problem>}
      <Act primary busy={busy} label={old ? `I agree to version ${terms.version}` : "Agree"} onPress={() => void answer(true)} />
      {old && !later && <Act disabled={busy} label="I don't agree" onPress={() => void answer(false)} />}
      <Act disabled={busy} label="Privacy notice" onPress={() => setNotice(true)} />
      <PrivacySheet doc={privacy} open={notice} onClose={() => setNotice(false)} />
    </View>
  );
}

function Leave() {
  const { signOut } = useAuth(), [open, setOpen] = useState(false), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  const leave = async () => {
    if (busy) return;
    setBusy(true); setErr("");
    try {
      // a delete whose reply was lost has still happened: ask who we are before saying that it has not
      if (await deleteAccount().catch(() => null) || await accountGone()) { await signOut(); return; }
    } catch { /* below */ }
    setErr("We couldn't confirm that your account was deleted. Check your connection and try again.");
    setBusy(false);
  };
  return (
    <>
      <Act kind="danger" label="Delete my account" onPress={() => setOpen(true)} />
      <Sheet open={open} onClose={() => setOpen(false)} busy={busy} title="Delete your account?"
        footer={<><Act kind="destructive" busy={busy} label={busy ? "Deleting…" : "Delete my account"} onPress={() => void leave()} /><Act disabled={busy} label="Keep it" onPress={() => setOpen(false)} /></>}>
        <T tone="text2">{"Your name, your sign-in and your invite are deleted now. This can't be undone. The record of what we agreed stays for the time the privacy notice says."}</T>
        {!!err && <Problem>{err}</Problem>}
      </Sheet>
    </>
  );
}

/** The page's cards, one under the other; a single one stands in the middle, as on the sign-in page. */
function Cards({ children }: { children: ReactNode }) {
  const t = useTheme(), edge = useEdges();
  return (
    <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={{ flexGrow: 1, justifyContent: "center", alignItems: "center", padding: t.space[6], paddingTop: edge.top + t.space[6], paddingBottom: edge.bottom + t.space[4] }}>
      <View style={{ width: "100%", maxWidth: 440, gap: t.space[4] }}>{children}</View>
    </ScrollView>
  );
}
function Box({ children }: { children: ReactNode }) {
  const t = useTheme();
  return <View style={[flat, { gap: t.space[4], padding: t.space[6], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface }]}>{children}</View>;
}
