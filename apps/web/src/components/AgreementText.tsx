import { type AgreementDoc, sections } from "../lib/agreement";
import "./agreementtext.css";

/** A published text as the database holds it, in sections. Plain text only: nothing in it can become markup. */
export function AgreementText({ doc, level = 2 }: { doc: AgreementDoc; level?: 2 | 3 }) {
  const H = `h${level}` as "h2" | "h3";
  return (
    <div className="ag-text">
      {sections(doc.body).map((s, i) => (
        <section key={i}>
          {s.title && <H>{s.title}</H>}
          {s.blocks.map((b, k) => (b.kind === "p" ? <p key={k}>{b.text}</p> : <ul key={k}>{b.items.map((t, n) => <li key={n}>{t}</li>)}</ul>))}
        </section>
      ))}
    </div>
  );
}
