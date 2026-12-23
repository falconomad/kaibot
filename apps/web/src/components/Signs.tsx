// The small signs that stood in the text as characters (›, ×), drawn like every other icon: 24 box, 2 px round stroke.
const sign = (d: string, size: number, at: string) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ flex: "none", verticalAlign: at }}><path d={d} /></svg>);
/** After a link's words: it opens another page. */
export const Go = () => sign("M9 5 L16 12 L9 19", 16, "-3px");
/** Takes a thing away again. */
export const Cross = () => sign("M6 6 L18 18 M18 6 L6 18", 18, "middle");
