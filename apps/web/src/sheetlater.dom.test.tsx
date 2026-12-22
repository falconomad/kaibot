// @vitest-environment jsdom
// The shell's sheet is fetched after the first screen (components/SheetLater.tsx): a tap before that opens it as soon as
// it is here, and when it cannot be fetched the same words open in a plain panel (the red bar's list is one of them).
import { afterEach, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
afterEach(async () => { await act(async () => root?.unmount()); root = null; vi.doUnmock("./components/Sheet"); vi.useRealTimers(); });

async function open(onClose = () => {}) {
  vi.resetModules();
  const { Sheet } = await import("./components/SheetLater");
  document.body.innerHTML = '<div id="root"></div>';
  root = createRoot(document.getElementById("root")!);
  await act(async () => { root!.render(<Sheet open onClose={onClose} title="Halt in force"><p>Buying is halted</p></Sheet>); });
}

it("a tap before the file is here opens the real sheet once it is", async () => {
  await open();
  await act(async () => { await vi.waitFor(() => expect(document.querySelector(".sheet-grab")).not.toBeNull()); });
  expect(document.querySelector("[role=dialog]")!.textContent).toContain("Buying is halted");
});

it("when it cannot be fetched the words are shown all the same, and Close closes", async () => {
  vi.useFakeTimers();
  vi.doMock("./components/Sheet", () => { throw new Error("offline"); });
  const close = vi.fn();
  await open(close);
  await act(async () => { await vi.advanceTimersByTimeAsync(1_500); });
  await act(async () => { await vi.advanceTimersByTimeAsync(1_500); });
  const d = document.querySelector("[role=dialog]")!;
  expect(d.textContent).toContain("Halt in force");
  expect(d.textContent).toContain("Buying is halted");
  expect(document.querySelector(".sheet-grab")).toBeNull();
  await act(async () => { d.querySelector("button")!.click(); });
  expect(close).toHaveBeenCalled();
});
