// #1943: what stays in view while the rule is built on a phone: the rule as one sentence (C7-3, #1612: each phrase opens its
// step) with a bar per field, and the path of six steps. A phrase that changed flashes once; the change is also said.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { HueIcon } from "../HueIcon";
import { sentenceParts, type RuleFields } from "../../lib/rules";
import { STEP_LOOK } from "../../lib/builderPics";

/** How much of the top of the window the app's header and the halt bar cover. */
const cover = () => Math.max(0, ...[...document.querySelectorAll("header.top, .haltbar-wrap")].map((e) => e.getBoundingClientRect().bottom));

export function BuilderPin({ fields, steps, step, done, go }: { fields: RuleFields; steps: readonly string[]; step: number; done: boolean[]; go: (i: number) => void }) {
  const [top, setTop] = useState(0);
  useEffect(() => {
    const on = () => setTop(cover());
    on();
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, [step]);
  const parts = sentenceParts(fields);
  const was = useRef(parts.map((p) => p.text));
  const [said, setSaid] = useState("");
  const now = parts.map((p) => p.text).join("|");
  useEffect(() => {
    // the numbers of "Holds" are said by their own controls
    const fresh = parts.filter((p) => p.step !== null && p.step !== 2 && !was.current.includes(p.text)).map((p) => p.text);
    was.current = parts.map((p) => p.text);
    if (fresh.length) setSaid(fresh.join(", "));
  }, [now]); // eslint-disable-line react-hooks/exhaustive-deps
  const [first] = useState(() => new Set(parts.map((p) => p.text)));
  return (
    <div className={`rb-pin${step === steps.length - 1 ? " last" : ""}`} style={{ "--pin-top": `${top}px` } as CSSProperties}>
      <div className="rb-card">
        <span className="rb-bars" aria-hidden="true">{STEP_LOOK.slice(0, 5).map((l, i) => <i key={l.hue} className={`${l.hue}${done[i] ? " on" : ""}`} />)}</span>
        <p className="rules-stepsentence" aria-label="Your rule so far">
          {parts.map((p, i) => (p.step === null ? <span key={i}>{p.text}</span>
            : <Phrase key={`${i}:${p.text}`} flash={!first.has(p.text)} on={p.step === step} hue={STEP_LOOK[p.step].hue} label={steps[p.step]} go={() => go(p.step!)}>{p.text}</Phrase>))}
        </p>
      </div>
      <ol className="rules-dots" aria-label="Steps">
        {steps.map((s, i) => (
          <li key={s} className={STEP_LOOK[i].hue}><button type="button" className={`rb-node${i === step ? " on" : ""}${done[i] ? " done" : ""}`}
            aria-current={i === step ? "step" : undefined} aria-label={`Step ${i + 1} of ${steps.length}: ${s}`} onClick={() => go(i)}>
            <span aria-hidden="true"><HueIcon name={i === 5 ? "lock" : STEP_LOOK[i].icon} size={16} /></span></button></li>
        ))}
      </ol>
      <span className="sr-only" role="status">{said}</span>
    </div>
  );
}

/** One phrase of the sentence. A <button> cannot wrap across lines, so this is a span with the button role (Enter and Space
 *  press it, as on a button); its title says which step it opens. */
function Phrase({ on, hue, flash, label, go, children }: { on: boolean; hue: string; flash: boolean; label: string; go: () => void; children: ReactNode }) {
  return (
    <span role="button" tabIndex={0} className={`rules-phrase ${hue}${on ? " on" : ""}${flash ? " flash" : ""}`} aria-current={on ? "step" : undefined} title={`Change: ${label}`}
      onClick={go} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }}>{children}</span>
  );
}
