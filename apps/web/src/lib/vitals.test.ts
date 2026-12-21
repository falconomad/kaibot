import { describe, expect, it } from "vitest";
import { keepStart, readStarts, speedLines, type Start } from "./vitals";
import mainSrc from "../main.tsx?raw";
import liveSrc from "../pages/Live.tsx?raw";

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => { m.set(k, v); } }; };
const st = (pot: number | null, cls = 0.01, inp: number | null = 80, lcp: number | null = 900): Start => ({ at: 1, pot, lcp, cls, inp });

describe("P7-19 (#1678): the app's speed on this device", () => {
  it("keeps the last 20 starts and drops what is not a start", () => {
    const s = mem();
    for (let i = 0; i < 25; i++) keepStart(st(1000 + i), s);
    expect(readStarts(s)).toHaveLength(20);
    expect(readStarts(s)[0].pot).toBe(1005);
    s.setItem("kb.vitals", JSON.stringify([{ at: "x" }, st(10), null]));
    expect(readStarts(s)).toHaveLength(1);
    s.setItem("kb.vitals", "{not json");
    expect(readStarts(s)).toEqual([]);
  });
  it("says the usual and the slowest in plain words; nothing before the first start", () => {
    expect(speedLines([])).toBeNull();
    const l = speedLines([st(1200), st(1400, 0.2, 260), st(3100), st(null)])!;
    expect(l[0]).toBe("Last 4 starts of the app on this device.");
    expect(l).toContain("The pot on screen: usually 1.4 s, slowest 3.1 s.");
    expect(l).toContain("Movement while loading: noticeable (largest 0.20; under 0.10 is good).");
    expect(l).toContain("Slowest answer to a tap: 260 ms (under 200 ms is good).");
  });
  it("starts after the first screen and sends nothing", async () => {
    expect(mainSrc).toContain('void import("./lib/vitals").then((m) => m.startVitals(), () => null);');
    expect(liveSrc).toContain("if (overview && !asOf) markPot();");
    const src = (await import("./vitals.ts?raw")).default;
    expect(src).not.toMatch(/fetch\(|sendBeacon|XMLHttpRequest|supa|rpc\(/);
  });
});
