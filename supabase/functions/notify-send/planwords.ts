// R6-APP-1: migration 0112 writes "No orders on Wed 30 Dec" for a decision that sells and buys nothing, but in a week in
// which the rule adjusts its sizes orders still go out. The words are put right here, where they leave; a text that is not
// that one goes out as it is.
export function planWords<T extends { title: string; body: string }>(d: T): T {
  const on = /^No orders on (.+)$/.exec(d.title), n = /^kaibo keeps all (\d+) stocks this time\.$/.exec(d.body);
  if (!on || !n) return d;
  return { ...d, title: `Nothing to sell or buy on ${on[1]}`,
    body: n[1] === "0" ? "kaibo holds no stocks and buys none this time."
      : `kaibo keeps ${n[1] === "1" ? "its 1 stock" : `all ${n[1]} stocks`}. It may still adjust ${n[1] === "1" ? "its size" : "their sizes"} at the close.` };
}
