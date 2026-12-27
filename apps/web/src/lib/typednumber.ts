/** R20-APP-1: a typed amount as the number that is meant, or null when it can't be read: never a guess. The point and the comma both count,
 *  as a person writes them: with three digits after the last one it parts thousands (1,000 and 1.000), with fewer it starts the cents (1000,00). */
export function typedNumber(text: string): number | null {
  const m = /^(-?)(\d+|[1-9]\d{0,2}([.,\s])\d{3}(?:\3\d{3})*)(?:[.,](\d{0,2}))?$/.exec(text.replace(/\$/g, "").trim());
  return m && Number(`${m[1]}${m[2].replace(/\D/g, "")}.${m[4] || 0}`);
}

const digits = (s: string) => s.replace(/\D/g, "");
/** Whether `now` is a whole amount by its digits alone: it has no sign of its own (20000), or only digits were added to or taken from an
 *  amount that has its thousands parted ("$10,000" to "$10,00"), whose signs part thousands still. Not for a sign that was just
 *  deleted (it would come back at once), nor, where thousands were parted, for a text that was `pasted` over it. */
export function byDigits(was: string, now: string, pasted = false): boolean {
  if (digits(was) === digits(now)) return false;
  if (/^\$?\d+$/.test(now)) return true;
  if (pasted || !/^\$?\d.*[.,\s]\d{3}$/.test(was) || typedNumber(was) === null) return false;
  const most = Math.min(was.length, now.length);
  let a = 0, b = 0;
  while (a < most && was[a] === now[a]) a++;
  while (b < most - a && was[was.length - 1 - b] === now[now.length - 1 - b]) b++;
  return /^\d*$/.test(now.slice(a, now.length - b));
}
