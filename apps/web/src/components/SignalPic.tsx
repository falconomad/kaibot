// B7-6 (#1623): the small chart of a "Looks for" signal (lib/signalPics.ts). Decoration only (aria-hidden): the tile's words
// carry the meaning.
import { SIGNAL_PATHS } from "../lib/signalPics";

export function SignalPic({ id }: { id: string }) {
  const p = SIGNAL_PATHS[id];
  return p ? <svg className="sp" viewBox="0 0 140 46" preserveAspectRatio="none" aria-hidden="true" fill="none">
    <path className="sp-guide" d={p.guide} />{p.rest && <path className="sp-rest" d={p.rest} />}<path className="sp-line" d={p.line} /></svg> : null;
}
