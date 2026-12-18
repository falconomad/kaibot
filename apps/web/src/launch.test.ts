// D7-8 (#1667, docs/design/launch_v5.md, owner approved 17 Dec 2026): the iOS launch images. Every tag in index.html
// names a file in public/launch whose pixel size is the tag's device size times its pixel ratio, both themes for every
// size, and the service worker never precaches them (iOS keeps its own copy; 20 images would add megabytes).
import { describe, expect, it } from "vitest";
import html from "../index.html?raw";
import { shellFiles } from "./pwa/sw";

/** public/launch, file name to bytes (read as data URLs, so the test needs no Node types). */
const PNG = Object.fromEntries(Object.entries(import.meta.glob<string>("../public/launch/*", { query: "?inline", import: "default", eager: true }))
  .map(([k, v]) => [k.split("/").pop()!, Uint8Array.from(atob(v.split(",")[1]), (c) => c.charCodeAt(0))]));
const tags = [...html.matchAll(/<link rel="apple-touch-startup-image" media="([^"]+)" href="([^"]+)" \/>/g)].map((m) => {
  const q = m[1];
  const n = (re: RegExp) => Number(re.exec(q)?.[1]);
  return { w: n(/device-width: (\d+)px/), h: n(/device-height: (\d+)px/), dpr: n(/-webkit-device-pixel-ratio: (\d+)/),
    theme: /prefers-color-scheme: (dark|light)/.exec(q)?.[1], portrait: /orientation: portrait/.test(q), href: m[2] };
});
/** A PNG's width and height, from its IHDR chunk. */
const size = (b: Uint8Array) => { const v = new DataView(b.buffer); return [v.getUint32(16), v.getUint32(20)]; };

describe("iOS launch images", () => {
  it("ten iPhone sizes, each in dark and light, portrait", () => {
    expect(tags).toHaveLength(20);
    const sizes = new Set(tags.map((t) => `${t.w}x${t.h}@${t.dpr}`));
    expect(sizes.size).toBe(10);
    for (const s of sizes) expect(tags.filter((t) => `${t.w}x${t.h}@${t.dpr}` === s).map((t) => t.theme).sort(), s).toEqual(["dark", "light"]);
    expect(tags.every((t) => t.portrait)).toBe(true);
    expect(sizes).toContain("390x844@3");
  });

  it("each tag's file exists at the device's own pixel size, and is small (at most 160 kB)", () => {
    expect(Object.keys(PNG).sort()).toEqual(tags.map((t) => t.href.replace("/launch/", "")).sort()); // no file without a tag
    for (const t of tags) {
      const f = PNG[t.href.replace("/launch/", "")];
      expect(t.href).toBe(`/launch/launch-${t.w}x${t.h}-${t.theme}.png`);
      expect(size(f), t.href).toEqual([t.w * t.dpr, t.h * t.dpr]);
      expect(f.length, t.href).toBeLessThanOrEqual(160_000);
    }
  });

  it("the service worker's shell never holds a launch image", () => {
    const files = shellFiles(["assets/index-a1.js", "assets/index-b2.css", "launch/launch-390x844-dark.png", "icons/icon-192.png"]);
    expect(files.some((f) => f.includes("launch"))).toBe(false);
  });

  it("the status bar stays black in both themes, as the images draw it", () => {
    expect(html).toContain('<meta name="apple-mobile-web-app-status-bar-style" content="black" />');
  });
});
