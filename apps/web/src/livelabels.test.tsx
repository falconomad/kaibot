// @vitest-environment jsdom
// Third audit, W-8 and W-13 (#885): labels match the live rule, and the Strategy panel says that it does not change
// current trading. #885's "Done when": no visible text mentions 900 trades, "flat by 15:55" or "checked every 5
// minutes" while the intraday rules are off (config/profiles.yaml `intraday.enabled: false`, which the dashboard takes
// as given: the day rules are retired and off the live loop, CLAUDE.md).
//
// Every page of the app (a11y/fixtures PAGES), empty and loaded, every <details> opened and every sheet a control
// opens read one at a time, as stopfacts.test.tsx reads them for W-2.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { PAGES } from "./a11y/fixtures";
import { loadTradingState } from "./components/Shell";
import { text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
beforeAll(async () => { await loadTradingState(); });
beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

/** The retired day rules' texts, said as if they described what trades now. */
const STALE: RegExp[] = [
  /\b900\b/,                                  // the old go-live bar's trade count ("0 / 900", "900+ trades")
  /\bflat by 15:55\b|\bends? (each|every) day flat\b|\bending every day flat\b/i,
  /\bevery 5 minutes\b|\b09:35 to 15:45\b/i,  // the retired setup checks
  /\bsystems test\b/i,                        // "retired, systems test only": the day rules are off, not a test
  /\bSell everything at 15:55 ET, every day\b/i,
  /\bno overnight holds\b/i,
  /\bplaces bracket orders\b/i,
];

async function readAll(): Promise<string> {
  const read = (el: Element = document.body) => text(el.innerHTML);
  const OPENERS = 'button[aria-haspopup="dialog"], button.row, button.halt-chip';
  const close = async () => {
    for (let i = 0; i < 4 && q('[role="dialog"]'); i++) {
      await doing(() => { q<HTMLButtonElement>('[role="dialog"] button.sheet-x')?.click(); });
      await settle(10);
    }
  };
  for (const d of all<HTMLElement>("details:not([open])")) d.setAttribute("open", "");
  const out = [read()];
  const n = all<HTMLElement>(OPENERS).length;
  for (let i = 0; i < n; i++) {
    const b = all<HTMLElement>(OPENERS)[i];
    if (!b || b.hasAttribute("disabled") || b.tabIndex < 0) continue;
    await activate(b);
    const sheet = q('[role="dialog"]');
    if (!sheet) continue;
    out.push(read(sheet));
    await close();
  }
  return out.join(" \n ");
}
/** One true exception: Go / no-go's "How the day rules' bar was fixed" quotes the pre-registered bar of config/gate.yaml
 *  (its sha is in every report), titled as the day rules' bar. The verdict card itself no longer counts against it. */
const BAR_RECORD = /How the day rules' pass mark was fixed[\s\S]*?can't be edited afterwards\./g;
const found = (raw: string) => { const t = raw.replace(BAR_RECORD, ""); return STALE.flatMap((re) => { const m = t.match(re); return m ? [`${re}: …${t.slice(Math.max(0, (m.index ?? 0) - 60), (m.index ?? 0) + 60)}…`] : []; }); };

describe("#885: no page describes the retired day rules as what trades now", () => {
  for (const p of PAGES)
    for (const [state, seeds] of [["empty", p.empty], ["loaded", p.loaded]] as const)
      it(`${p.name} (${state})`, async () => {
        await mount(p.el, { path: p.path, route: p.route, children: p.children, seeds });
        expect(found(await readAll())).toEqual([]);
      });
});

it("the exception is only that accordion: Go / no-go's verdict card says no '/ 900'", async () => {
  const p = PAGES.find((x) => x.name === "Go / no-go")!;
  await mount(p.el, { seeds: p.loaded });
  const t = text(document.body.innerHTML);
  expect(t).toContain("Closed trades on the current code 12");
  expect(t).toContain("The rule that trades now holds stocks for weeks and books no trades in it, so it can neither pass nor fail here");
  expect(t.replace(BAR_RECORD, "")).not.toMatch(/900/);
});

describe("#885 (W-13): Strategy, Fine-tune and My lists say that no setting changes current trading", () => {
  for (const name of ["Strategy (themes)", "Strategy (My lists)", "Fine-tune"])
    it(name, async () => {
      const p = PAGES.find((x) => x.name === name)!;
      await mount(p.el, { path: p.path, route: p.route, children: p.children, seeds: p.loaded });
      const t = text(document.body.innerHTML);
      expect(t).toContain("These settings do not change current trading. They apply to the day rules, which are switched off.");
      expect(t).not.toMatch(/kaibo trades only these stocks/);
    });
});
