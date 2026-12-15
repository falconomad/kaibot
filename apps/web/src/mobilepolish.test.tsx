// Audit 4, area M polish (#1268): M-6 (landscape header), M-8 (persistent storage), M-9 (sheets), M-10 (16 px selects).
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import strategyCss from "./pages/strategy.css?raw";
import { keepStorage, watchUpdates } from "./pwa/install";

const flat = (s: string) => s.replace(/\s+/g, " ");

describe("CSS", () => {
  it("M-6: on a short touch screen (a phone sideways) the header is not sticky", () => {
    expect(flat(css)).toContain("@media (max-height: 500px) and (pointer: coarse) { header.top { position: static; } }");
  });
  it("M-10: selects are 16 px on touch screens, so iOS does not zoom on focus", () => {
    expect(flat(css)).toContain("@media (pointer: coarse) { select, select.chip { font-size: var(--t-md); } }");
  });
  it("M-9: sheets keep their scroll (overscroll contained) and the Strategy dialog is sized in dvh", () => {
    expect(flat(css)).toMatch(/\.sheet-body \{[^}]*overscroll-behavior: contain/);
    expect(flat(css)).toContain(".sheet-root, dialog.kb-sheet { overscroll-behavior: contain; }");
    expect(flat(strategyCss)).toContain("max-height: 86vh; max-height: 86dvh;");
    expect(flat(strategyCss)).toContain("max-height: 90vh; max-height: 90dvh;");
  });
});

describe("M-8: persistent storage from the installed app", () => {
  const win = (standalone: boolean, persisted: boolean, grant: boolean) => {
    const persist = vi.fn(async () => grant);
    return { persist, w: { navigator: { standalone, storage: { persisted: async () => persisted, persist } }, matchMedia: () => ({ matches: false }) } };
  };
  it("asks once from the home screen; a refusal is only a false", async () => {
    const a = win(true, false, true);
    expect(await keepStorage(a.w)).toBe(true);
    expect(a.persist).toHaveBeenCalledTimes(1);
    const b = win(true, false, false);
    expect(await keepStorage(b.w)).toBe(false);
  });
  it("not asked in a browser tab, nor when it is persistent already, nor without the API", async () => {
    const tab = win(false, false, true);
    expect(await keepStorage(tab.w)).toBeNull();
    expect(tab.persist).not.toHaveBeenCalled();
    const kept = win(true, true, true);
    expect(await keepStorage(kept.w)).toBe(true);
    expect(kept.persist).not.toHaveBeenCalled();
    expect(await keepStorage({ navigator: { standalone: true } })).toBeNull();
  });
});

describe("M-15: a new build reaches an installed app that was suspended", () => {
  const setup = (controlled: boolean) => {
    const on: Record<string, () => void> = {};
    const reload = vi.fn(), update = vi.fn(async () => {});
    const doc = { visibilityState: "visible", addEventListener: ((t: string, f: () => void) => { on[`doc:${t}`] = f; }) as Document["addEventListener"] };
    const w = { addEventListener: (() => {}) as Window["addEventListener"], location: { reload }, document: doc,
      navigator: { serviceWorker: { controller: controlled ? {} : null, addEventListener: (t: string, f: () => void) => { on[`sw:${t}`] = f; } } } };
    watchUpdates(w, Promise.resolve({ update }));
    const show = async (state: string) => { doc.visibilityState = state; on["doc:visibilitychange"](); await Promise.resolve(); await Promise.resolve(); };
    return { on, reload, update, show };
  };
  it("coming back to the screen asks for a new worker; nothing reloads while nothing changed", async () => {
    const t = setup(true);
    await t.show("hidden"); await t.show("visible");
    expect(t.update).toHaveBeenCalledTimes(1);
    expect(t.reload).not.toHaveBeenCalled();
  });
  it("a new worker taking over a page that had one: reloaded on the next return to the screen, never while on screen", async () => {
    const t = setup(true);
    t.on["sw:controllerchange"]();
    expect(t.reload).not.toHaveBeenCalled();
    await t.show("hidden");
    expect(t.reload).not.toHaveBeenCalled();
    await t.show("visible");
    expect(t.reload).toHaveBeenCalledTimes(1);
  });
  it("the first install (no worker before) reloads nothing", async () => {
    const t = setup(false);
    t.on["sw:controllerchange"]();
    await t.show("hidden"); await t.show("visible");
    expect(t.reload).not.toHaveBeenCalled();
  });
});
