// Inviting someone (stakeholder, 24 Nov 2026; migrations 0045, 0046), without DOM: the web's InviteCard and the phone
// app's. The app holds no service key, so it sends no email itself: it shows the link and the code to pass on.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { NAME } from "../brand/brand";
import { type InviteMade, type InviteRow, api } from "./api";
import { plainError } from "./errorwords";
import { fixInviteList, inviteErrorText } from "./invites";

export const REVOKE_NOT_APPLIED = "Revoking needs the database update for revoking invites (migration 0046), which isn't applied yet.";

export const NOT_APPLIED = "Invites need the database update for invites (migration 0045), which isn't applied yet. Until then sign-in works as before for existing accounts.";

export function absoluteLink(path: string, origin = typeof window === "undefined" ? "" : window.location.origin): string {
  return `${origin}${path}`;
}

export function mailto(made: InviteMade, link: string): string {
  const subject = `An invite to ${NAME}`;
  const body = `You're invited to ${NAME}, a paper-trading dashboard.\n\nRegister here: ${link}\n`
    + `Or open ${link.split("?")[0]} and type the code ${made.code}.\n\n`
    + `Use this email address (${made.email}). The invite works once and expires in 7 days. `
    + `When you register, you'll get an email with a link to finish.`;
  return `mailto:${encodeURIComponent(made.email)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

export const INVITE_STATUS = { open: "Open", used: "Registered", expired: "Expired", revoked: "Revoked" } as const;
export const INVITE_WORDS = {
  lead: `They get a link and a code from you, and their sign-in email from ${NAME} when they register. Invites work once and expire in 7 days.`,
  ready: (reused: boolean) => (reused ? "There's already an open invite for " : "Invite ready for "), send: ". Send them the link or the code; they get their sign-in email when they register.",
  copied: { link: "Link copied.", code: "Code copied." }, noCopy: "Couldn't copy: select the text and copy it.",
} as const;

/** Revoke one open invite (0046, #635): the words for how it went. A revoked code admits nobody. */
export async function revokeInvite(i: InviteRow): Promise<{ msg: string; ok: boolean }> {
  try {
    const r = await api.inviteRevoke(i.id);
    return r === null ? { msg: REVOKE_NOT_APPLIED, ok: false } : { msg: `Invite for ${i.email} revoked. Its link and code no longer work.`, ok: true };
  } catch (x) { return { msg: plainError(x), ok: false }; }
}

export function useInvites() {
  const qc = useQueryClient();
  // select: the answer as the card reads it, whoever fetched it (fixInviteList is idempotent; api.inviteList applies it too)
  const list = useQuery({ queryKey: ["invites"], queryFn: api.inviteList, staleTime: 30_000, select: fixInviteList });
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "error">("idle");
  const [err, setErr] = useState("");
  const [made, setMade] = useState<InviteMade | null>(null);
  const [revoked, setRevoked] = useState<{ msg: string; ok: boolean } | null>(null);

  function afterRevoke(msg: string, ok: boolean, email: string) {
    setRevoked({ msg, ok });
    void qc.invalidateQueries({ queryKey: ["invites"] }); // also after a no: a lost answer may have revoked it
    if (!ok) return;
    if (made?.email === email) setMade(null);  // the link shown above no longer works
  }

  async function create() {
    setState("sending");
    try {
      const r = await api.inviteCreate(email.trim());
      if (r === null) { setErr(NOT_APPLIED); setState("error"); return; }
      setMade(r); setEmail(""); setState("idle");
      void qc.invalidateQueries({ queryKey: ["invites"] });
    } catch (x) { setErr(inviteErrorText(x)); setState("error"); }  // W4-13 (#1227): plain words, not the server's
  }

  // the places left, only when both counts came (fixInviteList makes a missing one null)
  const cap = list.data?.cap ?? null, taken = list.data?.taken ?? null;
  const left = cap !== null && taken !== null ? Math.max(0, cap - taken) : null;
  return { list, email, setEmail, state, err, made, revoked, afterRevoke, create, left, lead: `${INVITE_WORDS.lead}${left !== null ? ` ${left} of ${cap} places left.` : ""}` };
}
