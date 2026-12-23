import { ruleName } from "./explain";

/** #1328 (UI-10): the engine's template note says "trend_momentum: …", "Book: equity $93,184.17 …" and "$10,177.2".
 *  Until the engine writes plain words (hand-off to Agents/AI, daily_note.py), the web reads it as: the rule's plain
 *  name for a code at the start of a sentence, "Pot" for "Book: equity", and every dollar amount with two decimals. */
export function noteWords(text: string): string {
  return text
    .replace(/(^|\.\s+)([a-z][a-z0-9]*(?:_[a-z0-9]+)+):\s/g, (_m, lead: string, code: string) => `${lead}${ruleName(code)}: `)
    .replace(/\bBook: equity\b/g, "Pot")
    .replace(/\$(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?/g, (_m, whole: string, dec: string | undefined) =>
      `$${whole}${!dec ? ".00" : dec.length === 2 ? dec + "0" : dec}`);
}
