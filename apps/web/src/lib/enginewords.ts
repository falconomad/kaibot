// Audit 4, W4-14 (#1267): an engine reason can carry a whole error page, e.g. the HTML Alpaca answered with a 401
// ("<html><head><title>401 Authorization Required</title>..."), which the halt sheet printed as it came. Shown as words:
// an HTML page becomes its title (or its text), tags go, whitespace collapses, and a long text is cut. Plain text is
// unchanged. React escapes it either way; this is about what a person reads.
const ENTITIES: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": "\"", "&#39;": "'", "&nbsp;": " " };
const MAX = 300;

/** "alpaca: 401" + "401 Authorization Required" -> "alpaca: 401 Authorization Required" (the overlap said once). */
function join(lead: string, body: string): string {
  for (let k = Math.min(lead.length, body.length); k > 0; k--) {
    if (lead.endsWith(body.slice(0, k)) && (k === body.length || /\W/.test(body[k]))) return lead + body.slice(k);
  }
  return `${lead}: ${body}`;
}

export function engineWords(s: string | null | undefined): string {
  if (!s) return "";
  let t = s;
  if (/<\/?[a-z][\s\S]*?>/i.test(t)) {
    const title = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(t)?.[1];
    const lead = t.slice(0, t.search(/<\/?[a-z!]/i)).trim();  // the engine's own words before the page, if any
    const body = title ?? t.replace(/<(script|style)[\s\S]*?<\/\1>/gi, " ").replace(/<[^>]*>/g, " ");
    t = lead ? join(lead.replace(/[:\s]+$/, ""), body.replace(/\s+/g, " ").trim()) : body;
    t = t.replace(/&[a-z#0-9]+;/gi, (e) => ENTITIES[e.toLowerCase()] ?? " ");
  }
  t = t.replace(/\s+/g, " ").trim();
  return t.length > MAX ? `${t.slice(0, MAX - 1).trimEnd()}…` : t;
}
