// When the answer on the screen was asked for. A read that began before a command and landed after it says nothing about it
// (audit 8, W8-7), and the query library only knows when an answer landed.
const reads = new Map<number, { from: number; done: number }>();
export async function noteRead<T>(run: number, ask: () => Promise<T>): Promise<T> {
  const from = Date.now(), answer = await ask();
  if (from >= (reads.get(run)?.from ?? 0)) reads.set(run, { from, done: Date.now() });
  return answer;
}
/** `landed`: the query's dataUpdatedAt. 0: not known (a read that was dropped does not count). */
export function readFrom(run: number, landed: number): number {
  const r = reads.get(run);
  return r && landed && r.done <= landed ? r.from : 0;
}
