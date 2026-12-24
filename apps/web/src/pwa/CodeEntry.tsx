// Sign-in inside the installed app (M13 4.7, #481; owner report 5 Dec). An app opened from the home screen keeps its own
// storage, and on an iPhone the emailed link opens in the default browser, which the installed app never sees. So the
// installed app signs in with the code from the same email, and that is its main way in. Audit 4, M-3 (#1230): a browser
// tab shows it too. The link signs in only in the browser that asked for it (PKCE), and a mail app often opens it in
// another (its own webview, or Chrome on an iPhone); the code works wherever it is typed.
// Needs the code in the email: the Supabase "Magic Link" template must contain {{ .Token }} (docs/design/m13_installable_web_app.md).
//
// 5 Dec: the button stayed disabled for an 8-digit code. The field had maxLength 7 and the button wanted exactly 6
// digits, so an 8-digit code was cut to 7 and never enabled it. Now 6 to 10 digits (lib/emailcode.ts), no maxLength,
// spaces and dashes dropped, and the value is also read from the field itself, so an autofill that React missed counts.
import { useEffect, useId, useRef, useState } from "react";
import { supa } from "../lib/api";
import { cleanEmailCode, isEmailCode } from "../lib/emailcode";
import { BAD_EMAIL_CODE, noConnection, noNet } from "../lib/signinwords";

/** `action`: the button's words ("Sign in"; "Finish registering" on the invite page, X7-2 #1672). */
export default function CodeEntry({ email, action = "Sign in" }: { email: string; action?: string }) {
  const [code, setCode] = useState("");
  const [state, setState] = useState<"idle" | "checking" | "error" | "offline">("idle");
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  // the session ended before the dashboard was there (another tab signed out): this card is still here, and works again
  useEffect(() => {
    const { data } = supa.auth.onAuthStateChange((e) => { if (e === "SIGNED_OUT") setState("idle"); });
    return () => data.subscription.unsubscribe();
  }, []);
  const take = (v: string) => { setCode(v); if (state !== "checking") setState("idle"); };
  async function check(e: React.FormEvent | React.MouseEvent | React.KeyboardEvent) {
    e.preventDefault();
    const raw = field.current?.value ?? code; // the field's own value: an autofill React didn't hear about still counts
    if (!isEmailCode(raw) || state === "checking") return;
    setState("checking");
    const { error } = await supa.auth.verifyOtp({ email, token: cleanEmailCode(raw), type: "email" });
    // Signed in: the app's session listener takes over, and asks for the authenticator code next if the account has one (#997).
    // The button keeps "Checking…" until then.
    if (error) setState(noConnection(error) ? "offline" : "error");
  }
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "var(--sp-4)" }}>
      <label className="cap" htmlFor={id}>Code from the email</label>
      <input id={id} ref={field} type="text" inputMode="numeric" autoComplete="one-time-code" autoCapitalize="off"
        autoCorrect="off" spellCheck={false} value={code}
        onChange={(e) => take(e.target.value)}
        onInput={(e) => take((e.target as HTMLInputElement).value)}
        onKeyDown={(e) => { if (e.key === "Enter") void check(e); }} />
      {(state === "error" || state === "offline") && <p className="loss" style={{ margin: 0 }} role="alert">{state === "error" ? BAD_EMAIL_CODE : noNet()}</p>}
      <button type="button" className="primary" disabled={!isEmailCode(code) || state === "checking"} onClick={(e) => void check(e)}>
        {state === "checking" ? "Checking…" : action}</button>
    </div>
  );
}
