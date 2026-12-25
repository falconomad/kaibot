// The sign-up once terms are published (owner approved the screens, 23 Dec 2026; docs/legal/README.md): what kaibo is,
// the statements one by one, the details, the agreement in full, then the email. pages/Register.tsx shows this page when
// the database says an agreement is required, and its older form until then. Nothing is sent before "Agree and create
// account". The fingerprints of the texts on screen go with the sign-up, and the database refuses the account if one of
// them is no longer the current text; the new text is then shown, with empty boxes.
import { useEffect, useRef, useState, type ReactNode } from "react";
import CodeEntry from "../pwa/CodeEntry";
import { supa } from "../lib/api";
import { AGREE_WORDS as W, type AgreementDocs, agreementForInvite, agreementMeta, longDay, sameTexts, sections } from "../lib/agreement";
import { TOO_MANY, isSignupRefused, takeAttempt } from "../lib/attempts";
import { FROM_SIGNIN } from "../lib/glow";
import { plainError } from "../lib/errorwords";
import { AgreementText } from "../components/AgreementText";
import { Logo } from "../components/Logo";
import { Sheet } from "../components/Sheet";
import { StatementArt } from "../components/StatementArt";
import "./signup.css";

type Step = "invite" | number | "details" | "agree" | "sent";
export interface SignUpWords { notUsable: string; refused: string }

const Brand = () => <div className="brand-row"><Logo animate idle large /><span className="pill">PAPER</span></div>;

export function SignUp({ code: first, docs: given, words, typed }: { code: string; docs: AgreementDocs | null; words: SignUpWords; typed?: { name: string; email: string } }) {
  const [code, setCode] = useState(first);
  const [docs, setDocs] = useState(given);
  const [step, setStep] = useState<Step>("invite");
  const [name, setName] = useState(typed?.name ?? "");
  const [email, setEmail] = useState(typed?.email ?? "");
  const [agree, setAgree] = useState(false);
  const [adult, setAdult] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(first && !given ? words.notUsable : "");
  const [notice, setNotice] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const seen = useRef<Step>("invite");
  // a new step starts at its top, and a screen reader hears its title
  useEffect(() => {
    if (seen.current === step) return;
    seen.current = step;
    window.scrollTo?.(0, 0);
    title.current?.focus({ preventScroll: true });
  }, [step]);
  const go = (s: Step) => { setErr(""); setStep(s); };
  const said = docs ? sections(docs.statements.body) : [];

  async function start(e: React.FormEvent) {
    e.preventDefault();
    if (docs) return go(said.length ? 0 : "details");
    setBusy(true); setErr("");
    try {
      const a = await agreementForInvite(code);
      if (!a?.ok || !a.docs) setErr(words.notUsable);
      else { setDocs(a.docs); go(0); }
    } catch { setErr(W.notNow); }
    setBusy(false);
  }

  /** The texts as they are now. True when they are still the ones on screen; otherwise the page says what happened. */
  async function stillCurrent(was: AgreementDocs): Promise<boolean> {
    const now = await agreementForInvite(code);
    if (!now?.ok || !now.docs) { setDocs(null); setStep("invite"); setErr(words.notUsable); return false; } // the first page asks for another code
    if (sameTexts(was, now.docs)) return true;
    setDocs(now.docs); setAgree(false); setAdult(false); setErr(W.updated);
    // the record says which statements were shown: new ones are shown first, from the start
    if (was.statements.sha256 !== now.docs.statements.sha256 && sections(now.docs.statements.body).length) setStep(0);
    window.scrollTo?.(0, 0);
    return false;
  }

  async function sign(e: React.FormEvent) {
    e.preventDefault();
    if (!docs || busy) return;
    if (!agree || !adult) { setErr(W.both); return; }
    const turn = takeAttempt();
    if (!turn.ok) { setErr(TOO_MANY(turn.waitMs)); return; }
    setBusy(true); setErr("");
    try {
      if (await stillCurrent(docs)) {
        const { error } = await supa.auth.signInWithOtp({ email, options: { shouldCreateUser: true,
          data: { name: name.trim().slice(0, 60), invite_code: code.trim(), agreement: agreementMeta(docs) },
          emailRedirectTo: `${window.location.origin}/?${FROM_SIGNIN}` } });
        if (!error) go("sent");
        // a text published between the check and the sign-up is refused too: show it instead of blaming the email
        else if (!isSignupRefused(error)) setErr(plainError(error));
        else if (await stillCurrent(docs)) setErr(words.refused);
      }
    } catch { setErr(W.notNow); }
    setBusy(false);
  }

  const alert = err && <p className="loss su-err" role="alert">{err}</p>;
  const head = (t: string, big = false) => <h1 ref={title} tabIndex={-1} className={big ? "su-h su-h-big" : "su-h"}>{t}</h1>;
  const back = (to: Step) => <button type="button" onClick={() => go(to)} disabled={busy}>Back</button>;
  // offered from the first page on, not only beside the boxes: the notice is for before anything is typed
  const privacy = docs && <Sheet open={notice} onClose={() => setNotice(false)} title="Privacy notice"><p className="muted">Version {docs.privacy.version}, {longDay(docs.privacy.published_at)}</p><AgreementText doc={docs.privacy} level={3} /></Sheet>;
  const last = said.length ? said.length - 1 : "invite";

  if (step === "invite") return (
    <Page onSubmit={start} top={<Brand />} foot={<><p className="su-small">{W.soon}</p><button className="primary" disabled={busy || !code.trim()}>{busy ? "Checking…" : "Tell me"}</button>
      <p className="su-small">Have an account? <a href="/">Sign in</a>.{docs && <> <button type="button" className="su-link" onClick={() => setNotice(true)}>Privacy notice</button></>}</p></>}>
      <div className="su-mid">{head(W.invited, true)}<p className="su-lead">{W.what}</p>
        {!docs && <div className="su-field"><label htmlFor="code">Invite code</label>
          <input id="code" required autoComplete="off" spellCheck={false} placeholder="XXXX-XXXX-XXXX-XXXX" value={code} onChange={(e) => setCode(e.target.value)} />{alert}</div>}
      </div>
      {privacy}
    </Page>
  );
  if (!docs) return null;
  if (typeof step === "number") {
    const s = said[step];
    return (
      <Page key={step} onSubmit={(e) => { e.preventDefault(); go(step + 1 < said.length ? step + 1 : "details"); }}
        top={<><div className="su-wide"><Brand /></div><div className="su-bars" role="img" aria-label={`Statement ${step + 1} of ${said.length}`}>{said.map((_, i) => <span key={i} data-on={i <= step || undefined} />)}</div></>}
        foot={<div className="su-two">{back(step ? step - 1 : "invite")}<button className="primary" onClick={(e) => { if (e.detail > 1) e.preventDefault(); /* the second click of a double click: this statement was not read */ }}>{step + 1 < said.length ? "Next" : "Set up my account"}</button></div>}>
        {alert}
        <div className="su-say"><StatementArt index={step} />
          <div className="su-say-words">{head(s.title)}{s.blocks.map((b, i) => <p className="su-lead" key={i}>{b.kind === "p" ? b.text : b.items.join(" ")}</p>)}</div></div>
      </Page>
    );
  }
  if (step === "details") return (
    <Page onSubmit={(e) => { e.preventDefault(); go("agree"); }} top={<Brand />}
      foot={<div className="su-two">{back(last)}<button className="primary" disabled={!name.trim() || !email}>Read the agreement</button></div>}>
      <div className="su-form"><div>{head("Your details")}<p className="su-lead">Use the email your invite was sent to. There is no password.</p></div>
        <div className="su-field"><label htmlFor="name">Your name</label><input id="name" type="text" required maxLength={60} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="su-field"><label htmlFor="email">Email</label><input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <p className="su-small">Invite code {code}</p></div>
    </Page>
  );
  if (step === "agree") return (
    <form className="su su-agree" onSubmit={sign} noValidate>
      <div className="su-read">{head("The agreement")}
        <p className="su-lead">{W.binding}</p><p className="su-small">Version {docs.terms.version}, {longDay(docs.terms.published_at)}</p>
        <AgreementText doc={docs.terms} /></div>
      <div className="su-sign">
        <p className="su-who"><b>{name.trim()}</b><span>{email}</span></p>
        <label className="su-tick"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />{W.terms}</label>
        <label className="su-tick"><input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} />{W.adult}</label>
        {alert}
        <div className="su-two">{back("details")}<button className="primary" disabled={busy}>{busy ? "Checking…" : "Agree and create account"}</button></div>
        <p className="su-small">What we keep about you is in the <button type="button" className="su-link" onClick={() => setNotice(true)}>privacy notice</button>.</p>
      </div>
      {privacy}
    </form>
  );
  return (
    <div className="su"><div className="su-top"><Brand /></div>
      <div className="su-form"><div>{head("Check your email")}<p className="su-lead">We sent a link and a code to {email}. Your account starts when you use one of them. Open the link in this same browser, or type the code here.</p></div>
        {/* X7-2 (#1672): another browser, a mail app's own window or a reload is never a dead end */}
        <CodeEntry email={email} action="Finish registering" />
        <p className="su-small">After that, sign in any time with your email. <a href="/">Go to sign-in</a></p></div>
    </div>
  );
}

function Page({ top, foot, children, onSubmit }: { top: ReactNode; foot: ReactNode; children: ReactNode; onSubmit: (e: React.FormEvent) => void }) {
  return <form className="su" onSubmit={onSubmit}><div className="su-top">{top}</div>{children}<div className="su-foot">{foot}</div></form>;
}
