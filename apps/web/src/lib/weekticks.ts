// The Mondays under the pot chart on Results and Against the test. Home has none, so they stay out of the first load.
export type WeekTicks = typeof weekTicks;
/** The Mondays with room for their label: every second one past eight weeks, fewer on a narrow or long line. `first` and
 *  `last`: the dates at the ends. A letter is taken as 7 units wide, "28 Sep" as 42 with 14 between two. */
export function weekTicks(data: { session: string }[], x: (i: number) => number, first: string, last: string) {
  const all = mondays(data), n = all.length, end = data.length - 1;
  const step = Math.max(n > 8 ? 2 : 1, n > 1 ? Math.ceil((56 * (n - 1)) / (x(all[n - 1].i) - x(all[0].i))) : 1);
  return all.filter(({ i }, k) => k % step === 0 && x(i) - x(0) > first.length * 7 + 28 && x(end) - x(i) > last.length * 7 + 28);
}
/** The Mondays in the line after its first point, with their labels ("7 Dec"): the week ticks of section 2.2. */
export function mondays(data: { session: string }[]): { i: number; label: string }[] {
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const out: { i: number; label: string }[] = [];
  let lastWeek = "";
  data.forEach((d, i) => {
    const t = new Date(d.session + "T00:00:00Z");
    if (Number.isNaN(t.getTime())) return;
    const mon = new Date(t.getTime() - ((t.getUTCDay() + 6) % 7) * 86_400_000);
    const key = mon.toISOString().slice(0, 10);
    if (key !== lastWeek && i > 0) out.push({ i, label: `${mon.getUTCDate()} ${MON[mon.getUTCMonth()]}` });
    lastWeek = key;
  });
  return out;
}
