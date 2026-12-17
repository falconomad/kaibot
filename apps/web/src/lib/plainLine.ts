// X7-1 (#1671): a rule's name, its "Why should this work?" line and a list's name are one plain line. The frozen test
// plan is Markdown built from them (migration 0073), and the engine's reader refuses a plan that holds `<<` or `>>` as
// "unfinished" (src/kaibot/evaluation/prereg.py): such a text froze, spent one of the month's tests and could not
// run. Line breaks could add a forged section to the plan. Migration 0096 refuses the same on the server (the
// authority); this mirror says it before a save or a freeze, in words.

/** Why a text is not one plain line, or null. The same tests as kaibot.plain_line_problem (0096). */
export function plainLineProblem(t: string | null | undefined): string | null {
  if (!t) return null;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(t)) return "one line, without line breaks or tabs";
  if (t.includes("<<") || t.includes(">>")) return "without << or >>";
  if (t.includes("`")) return "without backticks";
  if (/^(#|[-*+]\s)/.test(t.trim())) return "not starting with #, or with -, * or + and a space";
  return null;
}

/** What the box keeps as it is typed or pasted: line breaks and tabs become one space. */
export const oneLine = (t: string) => t.replace(/[\r\n\t\v\f]+/g, " ");

/** The words under a field, or null: "The name must be one line, without << or >>." */
export function plainLineWords(field: string, t: string | null | undefined): string | null {
  const p = plainLineProblem(t);
  return p ? `${field} must be ${p}.` : null;
}
