// D7-15 (#1680, docs/design/polish_p3_v5.md): while a sheet is open, its box follows the part of the screen that can be
// seen. On an iPhone the keyboard shrinks visualViewport, not the layout viewport, so a sheet placed at the layout
// viewport's foot would sit under the keyboard with its field and its button. This writes the visible height and its
// offset as --vv-h and --vv-top on the element given (app.css .sheet-root reads them) and returns the undo.

interface VisualViewportLike {
  height: number; offsetTop: number;
  addEventListener(type: string, fn: () => void): void;
  removeEventListener(type: string, fn: () => void): void;
}
interface StyleTarget { style: { setProperty(k: string, v: string): void; removeProperty(k: string): unknown } }

export function keyboardViewport(
  el: StyleTarget,
  vv: VisualViewportLike | undefined = typeof window === "undefined" ? undefined : (window.visualViewport ?? undefined),
): () => void {
  if (!vv) return () => undefined;
  const put = () => {
    el.style.setProperty("--vv-h", `${Math.round(vv.height)}px`);
    el.style.setProperty("--vv-top", `${Math.round(vv.offsetTop)}px`);
  };
  put();
  vv.addEventListener("resize", put);
  vv.addEventListener("scroll", put);
  return () => {
    vv.removeEventListener("resize", put);
    vv.removeEventListener("scroll", put);
    el.style.removeProperty("--vv-h");
    el.style.removeProperty("--vv-top");
  };
}
