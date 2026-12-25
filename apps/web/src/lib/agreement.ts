// The agreements at sign-up (owner, 23 Dec 2026; docs/legal/, migration 0122), without DOM: the website's sign-up and
// member page read them here, and the phone app can too. The words come from the database, never from this code, so
// what a person reads is, letter for letter, what is kept. Before the migration, or before terms are published, nothing
// is required and every page stays as it was.
import { optionalRpc } from "./api";
import { NAME } from "../brand/brand";

export interface TextChange { title: string; before: string; after: string; version?: string }
export interface AgreementDoc { version: string; published_at: string; body: string; sha256: string; changes: TextChange[] }
export interface AgreementDocs { terms: AgreementDoc; privacy: AgreementDoc; statements: AgreementDoc }
/** What sign-up needs for this invite code. `docs` only for an open invite, once terms are published. */
export interface InviteAgreement { required: boolean; ok: boolean; docs: AgreementDocs | null }
export interface MyAgreement { required: boolean; ask: boolean; agreed: (AgreementDoc & { at: string }) | null;
  privacy: AgreementDoc | null; docs: AgreementDocs | null }

export const agreementForInvite = (code: string) => optionalRpc("kb_agreement_for_invite", { p_code: code }) as Promise<InviteAgreement | null>;
/** For anyone, signed in or not: who runs kaibo and the privacy notice. Null before terms are published. */
export const legalTexts = () => optionalRpc("kb_legal") as Promise<Pick<AgreementDocs, "terms" | "privacy"> | null>;
export const myAgreement = () => optionalRpc("kb_my_agreement") as Promise<MyAgreement | null>;
export const acceptAgreement = (sha256: string, adult: boolean | null, app: "web" | "ios" | "android" = "web") =>
  optionalRpc("kb_agreement_accept", { p_sha256: sha256, p_adult: adult, p_app: app }) as Promise<MyAgreement | null>;
export const declineAgreement = (sha256: string, app: "web" | "ios" | "android" = "web") =>
  optionalRpc("kb_agreement_decline", { p_sha256: sha256, p_app: app }) as Promise<MyAgreement | null>;
/** After a delete without a clear answer: true only when the server says that this account is no member any more. */
export const accountGone = async () => { const me = await (optionalRpc("kb_me") as Promise<{ member?: boolean } | null>).catch(() => null); return me !== null && me.member === false; };
export const deleteAccount = () => optionalRpc("kb_account_delete") as Promise<boolean | null>;

/** What the sign-up sends along: the texts that were on screen, by fingerprint. The database refuses any other. */
export const agreementMeta = (d: AgreementDocs, app: "web" | "ios" | "android" = "web") =>
  ({ terms: d.terms.sha256, privacy: d.privacy.sha256, statements: d.statements.sha256, adult: true, app });
export const sameTexts = (a: AgreementDocs, b: AgreementDocs) =>
  a.terms.sha256 === b.terms.sha256 && a.privacy.sha256 === b.privacy.sha256 && a.statements.sha256 === b.statements.sha256;

export type Block = { kind: "p"; text: string } | { kind: "list"; items: string[] };
export interface Section { title: string; blocks: Block[] }
/** The format of docs/legal/: `## Title`, paragraphs, `- ` lists. Anything else is shown as the plain text it is. */
export function sections(body: string): Section[] {
  const out: Section[] = [];
  for (const raw of body.replace(/\r/g, "").split(/\n{2,}|\n(?=## )/)) {
    const part = raw.trim();
    if (!part) continue;
    const head = /^## (.+)(?:\n([\s\S]*))?$/.exec(part);
    if (head) out.push({ title: head[1].trim(), blocks: [] });
    const rest = (head ? head[2] ?? "" : part).trim();
    if (!rest) continue;
    if (!out.length) out.push({ title: "", blocks: [] });
    const lines = rest.split("\n");
    out[out.length - 1].blocks.push(lines.every((l) => l.startsWith("- "))
      ? { kind: "list", items: lines.map((l) => l.slice(2).trim()) } : { kind: "p", text: lines.join(" ") });
  }
  return out;
}

/** "Who we are", the first section of the terms (docs/legal/README.md), as the public "Legal notice": only once it says how
 *  to reach us. Without a name and address (owner, 26 Dec 2026) it would be a notice about nobody. */
export function legalNotice(terms: AgreementDoc): Section | null {
  const who = sections(terms.body)[0];
  return who?.blocks.some((b) => (b.kind === "p" ? b.text : b.items.join(" ")).includes("@")) ? who : null;
}

export const longDay = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
export const dayTime = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** The copy a member keeps: both texts letter for letter, so each still matches its fingerprint, and the time. */
export function agreementFile(m: MyAgreement): { name: string; body: string } | null {
  if (!m.agreed) return null;
  const doc = (title: string, d: AgreementDoc) => [`${title}, version ${d.version}, published ${longDay(d.published_at)}`,
    `Fingerprint (SHA-256): ${d.sha256}`, "----- text -----", d.body.replace(/\n$/, ""), "----- end -----", ""];
  return { name: `${NAME}-agreement-${m.agreed.version}.txt`, body: [`What we agreed`, `You agreed to the terms of use on ${dayTime(m.agreed.at)} (${m.agreed.at}).`,
    "", ...doc("Terms of use", m.agreed), ...(m.privacy ? ["", ...doc("Privacy notice", m.privacy)] : [])].join("\n") };
}

export const AGREE_WORDS = {
  invited: "You’re invited to watch an experiment.",
  what: `${NAME} trades US shares by a fixed rule, on its own, with simulated money. Later you can watch its overall figures; for now your account shows none. It costs you nothing, and none of your money is involved.`,
  soon: "First, a few things you should know. It takes a minute.",
  binding: "Plain words, and binding. All of it is on this page.",
  terms: "I agree to the terms of use",
  adult: "I’m 18 or older",
  both: `Tick both boxes to go on. ${NAME} can’t make an account without them.`,
  updated: "The agreement was updated while you were here. Please read it again.",
  notNow: "The agreement couldn’t load. Check your connection and try again.",
} as const;
