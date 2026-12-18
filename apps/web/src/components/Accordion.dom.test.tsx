// @vitest-environment jsdom
// S7-9 (#1649), P7-8 (#1639): a closed fold renders nothing inside it, so it asks the database nothing; it renders its
// body the first time it is opened and keeps it after it is closed again.
import { act, useEffect } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { mount, unmount } from "../a11y/dom";
import { Accordion } from "./Accordion";

let mounts = 0;
function Asks() {
  useEffect(() => { mounts += 1; }, []);
  return <p id="inside">the body</p>;
}

async function toggle(open: boolean) {
  const d = document.querySelector("details")!;
  await act(async () => { d.open = open; d.dispatchEvent(new Event("toggle")); });
}

afterEach(async () => { await unmount(); mounts = 0; });

describe("Accordion renders its body only once opened", () => {
  it("a closed fold renders and asks nothing", async () => {
    await mount(<Accordion title="Technical details"><Asks /></Accordion>, { lazyFolds: true });
    expect(document.querySelector("summary")?.textContent).toContain("Technical details");
    expect(document.getElementById("inside")).toBeNull();
    expect(mounts).toBe(0);
  });

  it("opening renders the body once; closing keeps it", async () => {
    await mount(<Accordion title="Technical details"><Asks /></Accordion>, { lazyFolds: true });
    await toggle(true);
    expect(document.getElementById("inside")).not.toBeNull();
    await toggle(false);
    await toggle(true);
    expect(document.getElementById("inside")).not.toBeNull();
    expect(mounts).toBe(1);
  });

  it("a fold that starts open renders at once", async () => {
    await mount(<Accordion title="Fill" open><Asks /></Accordion>, { lazyFolds: true });
    expect(document.getElementById("inside")).not.toBeNull();
  });
});
