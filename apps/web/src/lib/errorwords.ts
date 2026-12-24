// A failed request in plain words, by what kind of failure it was (audit 8, round 7): never the server's or the
// browser's own text ("{}", "Error sending magic link email", "canceling statement due to statement timeout", "JWT
// expired", "Failed to fetch"). A refusal in the server's own plain words ("no open invite of yours with that id") stays.
// The web and the phone app both use it. Kept out of the first load: main.tsx and lib/mfa.ts must not import it.
import { dbUnreachable } from "./ownernotes";
import { NOT_SENT, NO_ANSWER } from "./writes";

export type Where = "device" | "phone";
type Failed = { name?: unknown; message?: unknown; code?: unknown; status?: unknown };
const str = (v: unknown) => (typeof v === "string" ? v : "");
const read = (e: unknown) => {
  const x = (e && typeof e === "object" ? e : { message: e }) as Failed;
  return { name: str(x.name), message: str(x.message).trim(), code: str(x.code), status: typeof x.status === "number" ? x.status : 0 };
};

/** No answer came back (the browser's own words for a failed fetch). The request may have arrived all the same. */
export const noConnection = (e: unknown) => /failed to fetch|load failed|fetch failed|networkerror|network request failed/i.test(read(e).message);
/** Asked too often, or the server failed (5xx, or a page instead of an answer): says nothing about what was typed. */
export function serverFailed(e: unknown): boolean {
  const { name, status } = read(e);
  return name === "AuthRetryableFetchError" || name === "AuthUnknownError" || status === 429 || status >= 500 || !!tooOften(e);
}
function tooOften(e: unknown): string | null {
  const { message, code, status } = read(e), s = /only request this after (\d+) second/i.exec(message)?.[1];
  if (s) return `Wait ${s} second${s === "1" ? "" : "s"}, then try again.`;
  return status === 429 || /rate_limit$/.test(code) || /rate limit/i.test(message) ? "Wait a while, then try again." : null;
}

/** What happened and what to do, or null: the message is already plain words. */
function kind(e: unknown, where: Where): [what: string, next: string] | null {
  const { message, code, status } = read(e), wait = tooOften(e);
  if (message === NOT_SENT || message === NO_ANSWER) return null;
  if (wait) return ["the server was asked too often", wait];
  if (noConnection(e)) return ["no answer came", `This ${where} may be offline: check the connection, then try again.`];
  if (code === "57014" || /canceling statement/i.test(message)) return ["the database took too long to answer", "Try again in a moment."];
  if (status === 401 || /^PGRST30|^(bad_jwt|session_not_found|session_expired|insufficient_aal)$|^refresh_token/.test(code) || /\bjwt\b/i.test(message)) return ["this sign-in is no longer valid", "Sign out and in again."];
  if (code === "42501" || /^(not authori[sz]ed|permission denied)/i.test(message)) return ["this sign-in isn't allowed to do that", "Sign out and in again, then try once more."];
  if (!message || /^[{<[]/.test(message) || serverFailed(e) || code === "unexpected_failure" || /^(08|40|53|57|58|XX|PGRST)/.test(code) || dbUnreachable(e)) return ["the server had a problem", "Try again in a moment."];
  return null;
}

/** Sentences to show alone. */
export function plainError(e: unknown, where: Where = "device"): string {
  const k = kind(e, where);
  return k ? `${k[0][0].toUpperCase()}${k[0].slice(1)}. ${k[1]}` : read(e).message;
}
/** The reason alone, for the middle of a sentence. */
export const why = (e: unknown): string => kind(e, "device")?.[0] ?? read(e).message;
/** "Couldn't save: the server had a problem. Try again in a moment." What was not sent, or may have arrived, is said alone. */
export function couldNot(what: string, e: unknown, where: Where = "device"): string {
  const k = kind(e, where), m = read(e).message;
  return k ? `${what}: ${k[0]}. ${k[1]}` : m === NOT_SENT || m === NO_ANSWER ? m : `${what}: ${m.replace(/[.\s]+$/, "")}.`;
}
/** The words for a wrong or expired code, whatever Supabase's message (it says "Invalid TOTP code entered"). */
export const WRONG_CODE = "That code didn't work. Codes change every 30 seconds: type the one your app shows now.";
export function codeError(e: { code?: string; message: string }, where: Where = "device"): string {
  return e.code === "mfa_verification_failed" || /invalid totp/i.test(e.message) ? WRONG_CODE : plainError(e, where);
}
