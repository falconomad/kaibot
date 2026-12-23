// Pieces the Custom wizard and dashboard share (#1913, #1914): the capability query, the missing state, the save line,
// the nets-off list and the Which stocks sheet (its own lazy chunk).
import { MISSING, saveText } from "./useCaps";
import type { SaveState } from "./useCustom";

// #1914: the universe picker is its own chunk, fetched when it is first opened (profiles_v1.md section 7)
export function Missing() {
  return <section className="card cp-missing" role="status"><b>{MISSING}</b></section>;
}

export function SaveLine({ state, tests }: { state: SaveState; /** the saved version goes to its test on past prices; undefined: this server has none */ tests?: boolean }) {
  const t = saveText(state, tests);
  if (t) return t.bad ? <p className="cp-err" role="alert">{t.text}</p> : <p className="cp-status" role="status">{t.text}</p>;
  return <p className="sr-only" role="status" />;
}
