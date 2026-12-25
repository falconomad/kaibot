import { useCallback, useEffect, useRef, useState } from "react";
import { supa } from "../lib/api";
import { NAME } from "../brand/brand";
import { MEMBER_WHY, WELCOME } from "../lib/signinwords";
import { AGREE_WORDS as W, type MyAgreement, acceptAgreement, accountGone, agreementFile, dayTime, declineAgreement, deleteAccount, longDay, myAgreement } from "../lib/agreement";
import { mayHaveArrived } from "../lib/errorwords";
import { download } from "../lib/statement";
import { AgreementText } from "../components/AgreementText";
import { InviteCard } from "../components/InviteCard";
import { Sheet } from "../components/Sheet";
import { Skeleton } from "../components/Skeleton";
import "./member.css";

// What an invited user sees (stakeholder, 24 Nov 2026; decision in the PR for migration 0045). The dashboard is the
// owner's paper run and every kb_* read and write is owner-only in the database; an invited account is not the owner,
// so it gets none of it: no run, no positions, no headlines (Alpaca/Benzinga licence: owner only), no settings, no
// kill switch. This page shows only their own account and the invite card. A read-only view of the owner's run is a
// later step that needs its own owner-checked, licence-checked RPCs.

// 0048 (#721, Product 25 Nov 2026): only the owner invites. kb_me's can_invite is then false for a member, and the
// invite card is not shown (before 0048 it is true for a member, and the card shows as it did).

// 0122 (owner, 23 Dec 2026): what we agreed, to read and keep; new terms are asked for before anything else, and a no
// keeps the earlier version; the account can be deleted here. Before 0122 or before terms are published, none of it shows.
export function Member({ name, canInvite }: { name: string | null; canInvite: boolean }) {
  const [mine, setMine] = useState<MyAgreement | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => { setFailed(false); myAgreement().then(setMine, () => { setMine(null); setFailed(true); }); }, []);
  useEffect(load, [load]);
  // an answer replaces the page: a screen reader hears where it is now
  const page = useRef<HTMLHeadingElement>(null), asked = useRef(false);
  const ask = mine?.ask === true;
  useEffect(() => { if (asked.current && !ask) page.current?.focus(); asked.current = ask; }, [ask]);
  if (mine === undefined) return <Skeleton variant="center" />;
  if (mine?.ask && mine.docs) return <Ask mine={mine} done={setMine} />;
  return (
    <div className="center" role="main">
      <div className="mem">
        <section className="card" aria-labelledby="mem-h">
          <h1 id="mem-h" ref={page} tabIndex={-1} className="mem-h1">{WELCOME(name)}</h1>
          <p className="muted">{MEMBER_WHY}</p>
          {failed && <p className="muted" role="status">Your agreement couldn't load. <button type="button" onClick={load}>Try again</button></p>}
          <button onClick={() => supa.auth.signOut()}>Sign out</button>
        </section>
        {mine?.agreed && <Copy mine={mine} done={setMine} />}
        {canInvite && <InviteCard />}
        {mine?.required && <Leave />}
      </div>
    </div>
  );
}

/** The copy we keep, theirs to read and save; and, after a no, the newer version they can still agree to. */
function Copy({ mine, done }: { mine: MyAgreement; done: (m: MyAgreement | null) => void }) {
  const [open, setOpen] = useState(false), [again, setAgain] = useState(false), [notice, setNotice] = useState(false);
  const { agreed, privacy, docs } = mine;
  if (!agreed) return null;
  const file = agreementFile(mine);
  const newer = docs && docs.terms.sha256 !== agreed.sha256 ? docs.terms : null;
  const notes = docs && privacy && docs.privacy.sha256 !== privacy.sha256 ? docs.privacy : null;
  return (
    <section className="card" aria-labelledby="mem-ag">
      <h2 id="mem-ag" className="mem-h2">What we agreed</h2>
      <dl className="mem-rows">
        <div><dt>Terms of use</dt><dd>Version {agreed.version}</dd></div>
        <div><dt>Agreed on</dt><dd>{dayTime(agreed.at)}</dd></div>
        {privacy && <div><dt>Privacy notice</dt><dd>Version {privacy.version}</dd></div>}
      </dl>
      <div className="mem-two">
        <button type="button" onClick={() => setOpen(true)}>Read</button>
        <button type="button" onClick={() => { if (file) download(file.name, file.body, "text/plain"); }}>Download</button>
      </div>
      {newer && <p className="muted mem-note">You kept version {agreed.version}. <button type="button" onClick={() => setAgain(true)}>See version {newer.version}</button></p>}
      {notes && <p className="muted mem-note">The privacy notice is now version {notes.version}. <button type="button" onClick={() => setNotice(true)}>Read it</button></p>}
      {newer && <Sheet open={again} onClose={() => setAgain(false)} title={`Version ${newer.version}`}><AskBody mine={mine} done={done} later /></Sheet>}
      {notes && <Sheet open={notice} onClose={() => setNotice(false)} title="Privacy notice"><p className="muted">Version {notes.version}, {longDay(notes.published_at)}</p><AgreementText doc={notes} level={3} /></Sheet>}
      <Sheet open={open} onClose={() => setOpen(false)} title="What we agreed">
        <h3 className="mem-h2">Terms of use</h3><p className="muted">Version {agreed.version}, {longDay(agreed.published_at)}</p><AgreementText doc={agreed} level={3} />
        {privacy && <><h3 className="mem-h2">Privacy notice</h3><p className="muted">Version {privacy.version}, {longDay(privacy.published_at)}</p><AgreementText doc={privacy} level={3} /></>}
      </Sheet>
    </section>
  );
}

function Ask({ mine, done }: { mine: MyAgreement; done: (m: MyAgreement | null) => void }) {
  const old = mine.agreed;
  return (
    <div className="center" role="main">
      <div className="mem">
        <section className="card">
          <h1 className="mem-h1">{old ? "The terms changed" : "The agreement"}</h1>
          <p className="muted" style={{ margin: 0 }}>{old ? `This is different from what you agreed to on ${longDay(old.at)}.` : `Your account is older than ${NAME}'s terms of use. Please read them now. ${W.binding}`}</p>
          <AskBody mine={mine} done={done} />
          <button type="button" onClick={() => supa.auth.signOut()}>Sign out</button>
        </section>
        <Leave />
      </div>
    </div>
  );
}

/** What changed, all of it one tap away, and the two answers. `later`: opened again after a no, so there is only the yes. */
function AskBody({ mine, done, later = false }: { mine: MyAgreement; done: (m: MyAgreement | null) => void; later?: boolean }) {
  const old = mine.agreed, { terms, privacy } = mine.docs!;
  const changes = old ? terms.changes : [];
  const [all, setAll] = useState(!changes.length), [notice, setNotice] = useState(false);
  const [agree, setAgree] = useState(false), [adult, setAdult] = useState(false);
  const [busy, setBusy] = useState(false), [err, setErr] = useState("");
  async function answer(yes: boolean) {
    if (yes && !old && !(agree && adult)) { setErr(W.both); return; }
    setBusy(true); setErr("");
    try {
      done(yes ? await acceptAgreement(terms.sha256, old ? null : adult) : await declineAgreement(terms.sha256));
      return;
    } catch (e) {
      // the answer may have arrived although its reply did not, or newer terms came while this was open: look again
      const now = await myAgreement().catch(() => null);
      if (now && (!now.ask && !later || now.agreed?.sha256 === terms.sha256)) { done(now); return; }
      if (now?.docs && now.docs.terms.sha256 !== terms.sha256) { setAgree(false); setAdult(false); setErr(W.updated); setBusy(false); done(now); return; }
      setErr(`${now || !mayHaveArrived(e) ? "Your answer wasn't saved." : "We couldn't confirm that your answer was saved."} Check your connection and try again.`);
    }
    setBusy(false);
  }
  return (
    <div className="mem-ask">
      {changes.map((c, i) => (
        <section key={i} className="mem-change"><h2 className="mem-h2">{c.title}</h2>{c.version && new Set(changes.map((x) => x.version)).size > 1 && <p>Since version {c.version}</p>}
          {c.before && <p><b>Before</b>{c.before}</p>}{c.after && <p data-new><b>New</b>{c.after}</p>}</section>
      ))}
      {all || !changes.length ? <AgreementText doc={terms} /> : <button type="button" onClick={() => setAll(true)}>Read all of version {terms.version}</button>}
      {!old && <>
        <label className="mem-tick"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />{W.terms}</label>
        <label className="mem-tick"><input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} />{W.adult}</label></>}
      {old && !later && <p className="muted mem-note">If you say no, version {old.version} stays valid until you or we end it.</p>}
      {err && <p className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
      <button type="button" className="primary" disabled={busy} onClick={() => void answer(true)}>{old ? `I agree to version ${terms.version}` : "Agree"}</button>
      {old && !later && <button type="button" disabled={busy} onClick={() => void answer(false)}>I don't agree</button>}
      <button type="button" disabled={busy} onClick={() => setNotice(true)}>Privacy notice</button>
      <Sheet open={notice} onClose={() => setNotice(false)} title="Privacy notice"><AgreementText doc={privacy} level={3} /></Sheet>
    </div>
  );
}

function Leave() {
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  async function leave() {
    setBusy(true); setErr("");
    try {
      // a delete whose reply was lost has still happened: ask who we are before saying that it has not
      if (await deleteAccount().catch(() => null) || await accountGone()) { await supa.auth.signOut({ scope: "local" }); return; }
    } catch { /* below */ }
    setErr("We couldn't confirm that your account was deleted. Check your connection and try again.");
    setBusy(false);
  }
  return (
    <>
      <button type="button" className="danger" onClick={() => setOpen(true)}>Delete my account</button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Delete your account?">
        <p className="muted">Your name, your sign-in and your invite are deleted now. This can't be undone. The record of what we agreed stays for the time the privacy notice says.</p>
        {err && <p className="loss" role="alert">{err}</p>}
        <div className="sheet-actions"><button type="button" className="destructive" disabled={busy} onClick={() => void leave()}>{busy ? "Deleting…" : "Delete my account"}</button>
          <button type="button" disabled={busy} onClick={() => setOpen(false)}>Keep it</button></div>
      </Sheet>
    </>
  );
}
