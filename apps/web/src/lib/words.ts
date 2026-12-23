import { NAME } from "../brand/brand";
// The word list (docs/design/content_guide.md, #1327; applied in #1370). The words in the guide's "never" rows of
// section 2, and the codes of section 8, as patterns. They may appear only inside the "Technical details" fold on the
// Safety page (guide section 8) and, for the retired day-rule words, on the retired pages behind the Rule page's
// "Retired day-rule settings" row.
// Compare with the guide: one entry per row; `say` is the guide's replacement, so a test failure names it.

export type Banned = { re: RegExp; say: string };

/** Never on screen outside Technical details. Case-insensitive unless the word needs its capital to be the word. */
export const NEVER: Banned[] = [
  // 2.1 the money, the run, the rule
  { re: /\bequity\b/i, say: "pot" },
  { re: /\bmulti-day book\b/i, say: "pot" },
  { re: /\bBook:/, say: "pot" },
  { re: /\baccount value\b/i, say: "pot" },
  { re: /\bstrateg(?:y|ies)\b/i, say: "rule" },
  { re: /\bretires at\b/i, say: `${NAME} ends this rule if the pot falls 27% below its peak` },
  { re: /\bdrawdown\b/i, say: "below peak" },
  { re: /\b(?:max(?:imum)? )?exposure\b/i, say: "invested" },
  { re: /\blargest position\b/i, say: "share of the pot" },
  { re: /\bsector cap\b/i, say: "no sector above 40% of the pot" },
  { re: /\b\d+(?:\.\d+)? sh\b/, say: "shares" },
  // 2.2 testing and evidence
  { re: /\bgo \/ no-go\b/i, say: "is it good enough for real money" },
  // N7-8 (#1607): the names of pages that were renamed or removed
  { re: /\bReport ›|\bRun & settings\b|\bEngine page\b|\bAll trades\b|← Strategy/, say: "the page's name now: Results, Settings, Safety, Portfolio" },
  { re: /\bthe bar\b/i, say: "the pass mark" },
  { re: /\bcan only kill\b/i, say: "Too early to pass. It can only fail." },
  { re: /\bkeep collecting\b/i, say: "Still collecting: not enough weeks to judge yet." },
  { re: /\bgate b\b/i, say: "the ten-year test" },
  { re: /\btrials?\b/i, say: "idea tested" },
  { re: /\bpre-?registration\b|\bprereg\b/i, say: "the written test plan" },
  { re: /\bmultiple-testing\b|\bDSR\b/i, say: "every test raises the pass mark" },
  { re: /\bhold-?out\b|\bout of sample\b|\bOOS\b/i, say: "kept unseen" },
  { re: /\bsleeve\b/i, say: "on its own / together with the other rules" },
  { re: /\bengine v3\b/i, say: `the rules tested / ${NAME}` },
  { re: /\btest phase\b/i, say: "(drop it)" },
  { re: /\bM\d{1,2}\b(?! ?\d)/, say: "(drop the milestone code)" },
  { re: /\bchapters?\b/i, say: "since your last change" },
  { re: /\bsegment\b/i, say: "since your last change" },
  { re: /\bnoise band\b/i, say: "the normal ups and downs of SPY" },
  // 2.3 safety and the machine
  { re: /\bengine offline\b/i, say: `${NAME} is not running` },
  { re: /\bwatchdog\b/i, say: "Backup guard" },
  // Decision 31 (owner-approved profiles screens, 22 Dec 2026): "safety nets" is now the name of the group of nets a
  // profile keeps on ("Every safety net on", "Safety nets off · 2"); only the old name of one net stays banned.
  { re: /\b(?:a|the) safety net\b(?!s)/i, say: "Last-resort stop" },
  { re: /\bdead-?man\b/i, say: "last-resort check" },
  { re: /\bpre-open reviewer\b/i, say: "News check" },
  { re: /\bagent room\b|\bRoom (?:on|off|vs)\b/i, say: "news check" },
  { re: /\brules-only\b/i, say: "without the news check" },
  { re: /\bLLM\b/, say: "AI cost" },
  { re: /\bshadow\b/i, say: `${NAME}'s stricter estimate / rules watched, not traded` },
  { re: /\bsetups?\b/i, say: "(drop it)" },
  { re: /\bfingerprints?\b/i, say: "(Technical details only)" },
  { re: /\bcode sha\b/i, say: "(Technical details only)" },
  { re: /\b[a-z]+_[a-z0-9_]+\b/, say: "(a code: Technical details only)" },
  { re: /\btoday's scan\b/i, say: "Next decision" },
  { re: /\breconcil(?:e|ed|iation)\b/i, say: "check against the broker" },
  // S7-11 (#1651): engineer words found on screen in audit 7
  { re: /\b\d+(?:\.\d+)? ?bp\b/, say: "a per cent: 0.52% a day" },
  { re: /\(#\d{2,5}\)/, say: "(no ticket numbers on screen)" },
  { re: /\bVault\b/, say: "(drop it)" },
  { re: /\bSupabase\b/, say: "(drop it: the database)" },
  { re: /\bdocs\/[\w/.-]+/, say: "(no file paths on screen)" },
  // 2.4 controls
  { re: /\bflatten\b/i, say: "Sell everything and end the run" },
  { re: /\b(?:pause|resume) entries\b/i, say: "Pause buying / Resume buying" },
  { re: /\bNew run\b|\bStart a new run\b/, say: "Start over…" },
  { re: /\bboldness\b/i, say: "(retired pages only)" },
  { re: /\bday vs stop\b|\bworst allowed day\b|\bdaily stop\b/i, say: "(retired pages only)" },
  { re: /\btrades\/mo\b|\bmax a trade\b/i, say: "(retired pages only)" },
];

/** The retired day-rule pages may keep these words while they exist (guide 2.1 and 2.4). */
export const RETIRED_ONLY = new Set(["(retired pages only)", "rule"]);

const ATTRS = /\s(?:aria-label|aria-description|aria-valuetext|alt|title|placeholder)="([^"]*)"/g;

/** The folds whose words are not checked: Technical details (guide section 8), and the retired day-rule pages kept in
 *  one closed fold on Results (owner's choice 2A on #1321; they go when the retired pages go). */
export const UNCHECKED_FOLDS = ["Technical details", "Retired day-rule pages", "Retired day-rule settings"];

/** Drop the unchecked folds: the <details> whose summary starts with one of UNCHECKED_FOLDS, with everything inside
 *  it, nested folds included. */
export function withoutTechnical(html: string): string {
  let out = html.replace(/<article class="lc-tech"[\s\S]*?<\/article>/g, ""); // Safety's, opened from its row
  const head = new RegExp(`<details\\b[^>]*>\\s*<summary\\b[^>]*>(?:\\s*<[^>]+>)*\\s*(?:${UNCHECKED_FOLDS.join("|")})`);
  for (;;) {
    const at = out.search(head);
    if (at < 0) return out;
    let depth = 0, end = out.length, m: RegExpExecArray | null;
    const tag = /<(\/?)details\b[^>]*>/g;
    tag.lastIndex = at;
    while ((m = tag.exec(out))) {
      depth += m[1] ? -1 : 1;
      if (depth === 0) { end = m.index + m[0].length; break; }
    }
    out = out.slice(0, at) + out.slice(end);
  }
}

const visible = (html: string) => html.replace(/<code\b[^>]*>[\s\S]*?<\/code>/gi, " ").replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi, " ")
  .replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"')
  .replace(/&#x27;/g, "'").replace(/\s+/g, " ").trim();

/** Every word of the list that a person reads or hears on this markup, outside Technical details, with a few words
 *  around it and the word to use. `retired`: the retired day-rule pages, which keep their own words. */
export function bannedWords(html: string, { retired = false } = {}): string[] {
  const noTech = withoutTechnical(html);
  const heard = [...noTech.replace(/<code\b[^>]*>[\s\S]*?<\/code>/gi, " ").matchAll(ATTRS)].map((m) => m[1]);
  const found: string[] = [];
  for (const s of [visible(noTech), ...heard]) {
    for (const b of NEVER) {
      if (retired && RETIRED_ONLY.has(b.say)) continue;
      const m = b.re.exec(s);
      if (m) found.push(`"${s.slice(Math.max(0, m.index - 30), m.index + m[0].length + 30).trim()}" (write: ${b.say})`);
    }
  }
  return found;
}
