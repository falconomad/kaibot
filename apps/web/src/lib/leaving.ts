// What happens at Sign out (lib/signout.ts): this device's notifications are turned off, then the session ends. One line
// says so; it comes in after a third of a second, so a quick sign-out shows only its motion.
import { supa } from "./api";

export const SIGNING_OUT = "Signing out…";
export const SIGN_OUT_FAILED = "Couldn't sign you out. Check your connection and try again.";
/** How long "couldn't sign you out" stays. */
export const FAILED_MS = 6000;

let line: HTMLElement | null = null, timer: ReturnType<typeof setTimeout> | undefined;
function say(words: string, failed = false) {
  clearTimeout(timer);
  if (!line?.isConnected) { line = document.createElement("div"); line.className = "leaving-line"; line.setAttribute("role", "status"); document.body.append(line); }
  const text = document.createElement("span");
  text.textContent = words;
  line.toggleAttribute("data-failed", failed);
  line.replaceChildren(text);
}
const clear = () => { line?.remove(); line = null; };

/** A connection that hangs must not leave the page dimmed. */
export const WAIT_MS = 10_000;
/** An error can still end the session (its token was already revoked): what is kept here decides. */
const out = () => supa.auth.signOut().then((r) => !r?.error, () => false).then((ok) => ok
  || supa.auth.getSession().then((r) => !r.data.session && r.error?.name !== "AuthRetryableFetchError", () => false));

/** True once signed out. Without a connection the library keeps the session: that is said, and it can be tried again. */
export async function leave(): Promise<boolean> {
  say(SIGNING_OUT);
  await import("./pushcheck").then((m) => m.pushSignOut()).catch(() => null);
  const gone = await Promise.race([out(), new Promise<false>((r) => setTimeout(() => r(false), WAIT_MS))]);
  if (gone) timer = setTimeout(clear, 1000); // hidden with data-leaving already
  else { say(SIGN_OUT_FAILED, true); timer = setTimeout(clear, FAILED_MS); }
  return gone;
}
