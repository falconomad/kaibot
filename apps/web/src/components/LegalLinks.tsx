import { useEffect, useState } from "react";
import { type AgreementDocs, legalNotice, legalTexts } from "../lib/agreement";
import { AgreementText } from "./AgreementText";
import { Sheet } from "./Sheet";
import "./agreementtext.css";

/** The privacy notice, and who runs kaibo once the terms name them, for anyone who opens the sign-in or sign-up page (owner, 23 Dec 2026: "Everyone,
 *  on the sign-in page"). The words are the published ones, from the database; before terms are published, or with no
 *  answer, there is nothing to show and nothing is shown. "Legal notice" only when the terms hold an address (lib/agreement.ts). `docs`: the texts when the page has them already. */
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
  if (!texts?.terms || !texts.privacy) return null;
  const who = legalNotice(texts.terms);
  const close = () => setOpen(null);
  return (
    <>
      <p className="ag-links">{who && <button type="button" onClick={() => setOpen("who")}>Legal notice</button>}
        <button type="button" onClick={() => setOpen("privacy")}>Privacy notice</button></p>
      {who && <Sheet open={open === "who"} onClose={close} title="Legal notice">
        {who.blocks.map((b, i) => <p key={i}>{b.kind === "p" ? b.text : b.items.join(" ")}</p>)}
      </Sheet>}
      <Sheet open={open === "privacy"} onClose={close} title="Privacy notice"><AgreementText doc={texts.privacy} level={3} /></Sheet>
    </>
  );
}
