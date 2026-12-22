// @vitest-environment jsdom
// P7-7 (#1638): the first paint is the app's frame (boot/frame.ts), written into index.html by the build, and React's
// first render draws the same markup (components/BootFrame.tsx), so nothing changes on screen when the script starts.
import { describe, expect, it, vi } from "vitest";
import html from "../index.html?raw";
import mainSrc from "./main.tsx?raw";
import viteSrc from "../vite.config.ts?raw";
import css from "./app.css?raw";
import { FRAME_NAV, FRAME_SLOT, FRAME_TABS, frameHtml } from "./boot/frame";
import { mark } from "./components/Logo";
import { Shell } from "./components/Shell";
import { paperRun, render } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const frame = frameHtml(mark("word", "dark").box);
const run = paperRun();
const shell = render(<Shell />, { path: "/", route: "*", seeds: [
  { key: ["runs"], data: [run] },
  { key: ["overview", run.id], data: { run, daily: [], pending_commands: [], ledger: null, today: null, segments: [], halts_today: [],
    heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "trading" } }] } },
] });
const part = (s: string, open: string) => s.slice(s.indexOf(open), s.indexOf("</nav>", s.indexOf(open)));
const labels = (nav: string) => [...nav.matchAll(/<a\b[^>]*>(?:<span class="tab-ico">[\s\S]*?<\/span>)?([^<]+)/g)].map((m) => m[1]);
const icons = (nav: string) => [...nav.matchAll(/<path d="([^"]+)"/g)].map((m) => m[1]);

describe("the app's frame in the first paint (P7-7, #1638)", () => {
  it("index.html's #root has the slot the build fills, and the build fills it", () => {
    expect(html).toContain(`<div id="root">${FRAME_SLOT}</div>`);
    expect(viteSrc).toMatch(/appFrame\(\)/);
    expect(viteSrc).toMatch(/html\.replace\(FRAME_SLOT, frameHtml\(/);
  });
  it("the frame has the shell's places: the logo's box, PAPER, the links, the Checking chip, the tab bar", () => {
    expect(frame).toContain('<svg class="logo logo-word" viewBox="' + mark("word", "dark").box.join(" ") + '"></svg>');
    expect(frame).toContain('<span class="pill">PAPER</span>');
    expect(frame).toContain("<b>Checking…</b>");
    expect(frame).toMatch(/<div class="body body-pending"><main><div class="boot-sk">(<span class="sk"><\/span>){6}<\/div><\/main><\/div><nav class="tabbar">/);
  });
  it("its links and tabs are the shell's, in the same order, with the same icons", () => {
    expect(labels(part(frame, '<nav class="topnav"'))).toEqual(labels(part(shell, '<nav class="topnav"')).slice(0, FRAME_NAV.length));
    expect(labels(part(frame, '<nav class="tabbar"'))).toEqual(labels(part(shell, '<nav class="tabbar"')));
    expect(icons(part(frame, '<nav class="tabbar"'))).toEqual(icons(part(shell, '<nav class="tabbar"')));
    expect(FRAME_TABS.map(([l]) => l)).toEqual(labels(part(shell, '<nav class="tabbar"')));
  });
  it("no inline style or script (the CSP is unchanged), nothing focusable, one Loading status", () => {
    expect(frame).not.toMatch(/style=|<script|on[a-z]+=|href=/);
    expect(frame).toMatch(/^<div class="shell shell-pending boot-frame" aria-hidden="true" inert="">/);
    expect(frame.match(/role="status"/g)).toHaveLength(1);
    expect(css).toMatch(/\.boot-host \{ display: contents; \}/);
    expect(css).toMatch(/\.boot-dot \{/);
  });
  it("the gate keeps the frame while it waits for the session and the owner check", () => {
    expect(mainSrc).toMatch(/if \(session === undefined\) return <BootFrame \/>;/);
    expect(mainSrc).toMatch(/if \(owner\.isPending\) return <BootFrame \/>;/);
  });
});

describe("BootFrame draws the page's own frame again (no change on screen when React starts)", () => {
  it("reads #root's markup before the first render and puts it back as it was", async () => {
    document.body.innerHTML = `<div id="root">${frame}</div>`;
    const painted = document.getElementById("root")!.innerHTML;
    vi.resetModules();
    const { BOOT_HTML, BootFrame } = await import("./components/BootFrame");
    expect(BOOT_HTML).toBe(painted);
    const { createRoot } = await import("react-dom/client");
    const { act } = await import("react");
    const root = document.getElementById("root")!;
    await act(async () => { createRoot(root).render(<BootFrame />); });
    expect(root.querySelector(".boot-host")!.innerHTML).toBe(painted);
  });
  it("without a frame in the page it is the centred skeleton, as before", async () => {
    document.body.innerHTML = `<div id="root"></div>`;
    vi.resetModules();
    const { BOOT_HTML } = await import("./components/BootFrame");
    expect(BOOT_HTML).toBe("");
  });
});
