import { useEffect, useState } from "react";
import { type AgreementDocs, legalTexts, sections } from "../lib/agreement";
import { AgreementText } from "./AgreementText";
import { Sheet } from "./Sheet";
import "./agreementtext.css";

/** Who runs kaibo, and the privacy notice, for anyone who opens the sign-in or sign-up page (owner, 23 Dec 2026: "Everyone,
 *  on the sign-in page"). The words are the published ones, from the database; before terms are published, or with no
 *  answer, there is nothing to show and nothing is shown. `docs`: the texts when the page has them already. */
export default function LegalLinks({ docs }: { docs?: Pick<AgreementDocs, "terms" | "privacy"> | null }) {
  const [got, setGot] = useState<Pick<AgreementDocs, "terms" | "privacy"> | null>(null);
  const [open, setOpen] = useState<"who" | "privacy" | null>(null);
  useEffect(() => {
    if (docs) return;
    let on = true;
    legalTexts().then((d) => { if (on) setGot(d); }, () => {});
    return () => { on = false; };
  }, [docs]);
  const texts = docs ?? got;
  const who = texts?.terms && texts.privacy && sections(texts.terms.body)[0]; // "Who we are": docs/legal/README.md keeps it first
  if (!texts || !who) return null;
  const close = () => setOpen(null);
  return (
    <>
      <p className="ag-links"><button type="button" onClick={() => setOpen("who")}>Legal notice</button>
        <button type="button" onClick={() => setOpen("privacy")}>Privacy notice</button></p>
      <Sheet open={open === "who"} onClose={close} title="Legal notice">
        {who.blocks.map((b, i) => <p key={i}>{b.kind === "p" ? b.text : b.items.join(" ")}</p>)}
      </Sheet>
      <Sheet open={open === "privacy"} onClose={close} title="Privacy notice"><AgreementText doc={texts.privacy} level={3} /></Sheet>
    </>
  );
}
