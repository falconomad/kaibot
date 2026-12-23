import { Suspense, lazy, useEffect, useState } from "react";
import CodeEntry from "../pwa/CodeEntry";
import { api, supa, type InviteReason } from "../lib/api";
import { type InviteAgreement, agreementForInvite } from "../lib/agreement";
import { Skeleton } from "../components/Skeleton";
import { Logo } from "../components/Logo";
import { FROM_SIGNIN, useGlow } from "../lib/glow";
import { TOO_MANY, isSignupRefused, takeAttempt } from "../lib/attempts";

// /register?code=... (stakeholder, 24 Nov 2026): the invitee types their name and the invited email. The code is
// checked first (kb_invite_check, migration 0045), then Supabase Auth's own email sends the link that creates the
// account (shouldCreateUser: true, with the name and the code as user_metadata). The database refuses the account
// anyway unless the email has an open invite and the code is that invite's (0045's trigger), so skipping this page
// gains nothing. After the click the invite is marked used and the profile is made. From 0048 (#721) the check says
// only ok or not (no reason, and the email is not compared), and only the click of the account admitted with the code
// redeems the invite, never after it expired.
//
// Once terms are published (migration 0121, docs/legal/) the page is pages/SignUp.tsx, which shows and records the
// agreement. Until then, before the migration, or when that question gets no answer, it is the form below.

const SignUp = lazy(() => import("./SignUp").then((m) => ({ default: m.SignUp })));

export const REASON: Record<InviteReason, string> = {
  unknown: "That code isn't an invite. Check it, or ask for a new invite.",
  revoked: "That invite was withdrawn by the person who sent it. Ask them for a new one.",
  used: "That invite has been used. Sign in with your email instead.",
  expired: "That invite has expired (invites last 7 days). Ask for a new one.",
  email_mismatch: "This invite is for a different email. Use the address the invite was sent to.",
};
/** 0048 (#721): the check answers only whether the code is open, so the page says the same for every refusal: a
 *  stranger holding a code learns nothing more (which address it is for, or whether it was used or withdrawn). */
export const NOT_USABLE = "That code can't be used. It may be mistyped, used, withdrawn or expired (invites last 7 days). Check it, or ask for a new invite.";
export const NOT_OPEN = "Registration isn't open yet: the database update for invites (migration 0045) hasn't been applied. Ask the owner.";
// 0048: the check no longer compares the email, so a wrong address is refused here, by the database: say so first
export const REFUSED = "This invite can't create an account with this email. Use the address the invite was sent to; if you did, the invite may have expired or the account limit is reached. Ask for a new invite.";

/** The invite code from the address: `?invite=` (from X7-2, #1672), or `?code=` (the links invites carry, migration 0048). */
export function codeFromUrl(search: string): string {
  const q = new URLSearchParams(search);
  return (q.get("invite") ?? q.get("code") ?? "").trim().slice(0, 40);
}

/** X7-2 (#1672): the address keeps the invite as `?invite=`, never `?code=`, which the sign-in library reads as a
 *  sign-in return on any later load of the page (lib/supa.ts guards /register too; this keeps a copied or shared
 *  address safe as well). */
export function inviteAddress(search: string): string | null {
  const q = new URLSearchParams(search);
  if (!q.has("code")) return null;
  const code = q.get("code") ?? "";
  q.delete("code");
  if (!q.has("invite")) q.set("invite", code);
  return `/register?${q.toString()}`;
}

export function Register({ search = typeof window === "undefined" ? "" : window.location.search }: { search?: string }) {
  useGlow("signin"); // sign-in's place, and its entrance on a first load (lib/glow.ts primeGlowArrival)
  const [code, setCode] = useState(() => codeFromUrl(search));
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [err, setErr] = useState("");
  const [gate, setGate] = useState<InviteAgreement | null | undefined>(undefined);
  useEffect(() => {
    let on = true;
    agreementForInvite(codeFromUrl(search)).then((a) => { if (on) setGate(a); }, () => { if (on) setGate(null); });
    return () => { on = false; };
  }, [search]);
  useEffect(() => {
    const to = inviteAddress(search);
    if (to && typeof window !== "undefined" && window.location.pathname === "/register") window.history.replaceState(window.history.state, "", to);
  }, [search]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const turn = takeAttempt();
    if (!turn.ok) { setErr(TOO_MANY(turn.waitMs)); setState("error"); return; }
    setState("sending");
    try {
      // terms published while this form was open, or no answer when it opened: the account needs the agreement now
      const now = await agreementForInvite(code);
      if (now?.required) { setGate(now); setState("idle"); return; }
      const check = await api.inviteCheck(code, email);
      if (check === null) { setErr(NOT_OPEN); setState("error"); return; }
      // before 0048 the answer carries a reason; from 0048 on it does not, and one message stands for all
      if (!check.ok) { setErr(check.reason && Object.hasOwn(REASON, check.reason) ? REASON[check.reason] : NOT_USABLE); setState("error"); return; }
      const { error } = await supa.auth.signInWithOtp({ email, options: { shouldCreateUser: true,
        data: { name: name.trim().slice(0, 60), invite_code: code.trim() }, emailRedirectTo: `${window.location.origin}/?${FROM_SIGNIN}` } });
      if (error) { setErr(isSignupRefused(error) ? REFUSED : error.message); setState("error"); return; }
      setState("sent");
    } catch (x) {
      setErr((x as Error).message || "Something went wrong. Try again."); setState("error");
    }
  }

  if (gate === undefined) {
    return <div className="center"><div className="card" role="status" aria-busy="true" aria-label="Loading"><div className="brand-row"><Logo animate idle large /><span className="pill">PAPER</span></div>
      <span className="sk sk-line" /><span className="sk sk-box" style={{ height: 180 }} /></div></div>;
  }
  if (gate?.required) {
    return <Suspense fallback={<Skeleton variant="center" />}><SignUp code={code} docs={gate.ok ? gate.docs : null} typed={{ name, email }} words={{ notUsable: NOT_USABLE, refused: REFUSED }} /></Suspense>;
  }
  return (
    <div className="center">
      <form className="card" onSubmit={submit}>
        <div className="brand-row"><Logo animate idle large />
          <span className="pill">PAPER</span></div>
        {state === "sent" ? (
          <>
            <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Check your email</h1>
            <p className="muted" style={{ margin: 0 }}>We sent a link and a code to {email}. Open the link in this same browser, or
              type the code here, to finish registering. After that, sign in any time with your email on the sign-in page.</p>
            {/* X7-2 (#1672): another browser, a mail app's own window or a reload is never a dead end */}
            <CodeEntry email={email} action="Finish registering" />
            <a href="/">Go to sign-in</a>
          </>
        ) : (
          <>
            <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Register with an invite</h1>
            <p className="muted" style={{ margin: 0 }}>Use the email the invite was for. We'll email you a link to finish; no password.</p>
            <label className="cap" htmlFor="code">Invite code</label>
            <input id="code" required autoComplete="off" spellCheck={false} placeholder="XXXX-XXXX-XXXX-XXXX" value={code}
              onChange={(e) => setCode(e.target.value)} />
            <label className="cap" htmlFor="name">Your name</label>
            <input id="name" required maxLength={60} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
            <label className="cap" htmlFor="email">Email</label>
            <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            {state === "error" && <p className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
            <button className="primary" disabled={state === "sending" || !code.trim() || !name.trim() || !email}>
              {state === "sending" ? "Checking…" : "Register"}</button>
            <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>Have an account? <a href="/">Sign in</a>.</p>
          </>
        )}
      </form>
    </div>
  );
}
