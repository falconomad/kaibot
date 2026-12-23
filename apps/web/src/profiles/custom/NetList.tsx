// The Safety nets on a phone's Custom dashboard: one list, each net with its switch. Its words open the whole sentence and what
// switching it off risks. A net that is off says so in amber, in the chip, the words and the warning under it.
import { useId, useState } from "react";
import { ListCard } from "../../components/Cards";
import { Sheet } from "../../components/Sheet";
import { SOON, type RowCtx } from "./controls";
import { Toggle } from "./inputs";
import { label, risk, sentence, show } from "./model";
import { netViews, type NetView } from "./netlist";

export function NetList({ ctx }: { ctx: RowCtx }) {
  const [open, setOpen] = useState<NetView | null>(null), [shown, setShown] = useState(false);
  return (
    <>
      <ListCard label="Safety nets">{netViews(ctx.caps, ctx.eff).map((n) => <Net key={n.f.key} n={n} ctx={ctx} about={() => { setOpen(n); setShown(true); }} />)}</ListCard>
      <Sheet open={shown} onClose={() => setShown(false)} title={open ? label(open.f) : ""}>
        {open && <><p>{sentence(open.f)}</p>{risk(open.f) && <p className="muted">{risk(open.f)}</p>}</>}
      </Sheet>
    </>
  );
}

function Net({ n, ctx, about }: { n: NetView; ctx: RowCtx; about: () => void }) {
  const { f, warn, live } = n, id = useId(), key = f.key;
  const was = ctx.base && JSON.stringify(ctx.base[key] ?? null) !== JSON.stringify(ctx.eff[key] ?? null) ? show(f, ctx.base[key]) : null;
  const err = ctx.errors[key];
  return (
    <li className={`cp-net${was ? " is-changed" : ""}${live ? "" : " is-soon"}`} data-key={key}>
      <div className="lc-two">
        <button type="button" className="lc-row" aria-haspopup="dialog" onClick={about}>
          <span className={`lc-chip tn-${n.tone}`} aria-hidden="true"><svg className="lc-ic" width="20" height="20" viewBox="0 0 24 24"><path d={n.icon} /></svg></span>
          <span className="lc-words"><b>{label(f)}</b>{" "}<span className={`lc-sub${warn ? " warn-text" : ""}`}>{warn ? "Switched off. " : ""}{n.short}{live || n.unused ? "" : `. ${SOON}`}</span></span>
        </button>
        <span className="cp-net-sw"><Toggle name={label(f)} on={ctx.eff[key] !== false} disabled={!live || ctx.busy} describedBy={warn ? `${id}-risk` : undefined} onChange={(on) => { if (live && !ctx.busy) ctx.set(key, on); }} /></span>
      </div>
      {was !== null && <span className="cp-was num">was {was}</span>}
      {err && <span className="cp-err" role="alert">{err}</span>}
      {warn && <div id={`${id}-risk`} className="cp-risk"><b>Net off.</b> {risk(f)}{!ctx.base || was !== null ? " Nothing is saved yet." : ""}</div>}
    </li>
  );
}
