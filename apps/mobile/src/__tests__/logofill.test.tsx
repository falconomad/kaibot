// The colour under a company's logo (owner, 22 Dec 2026): the logo's own background fills the tile; a stock outside the
// table asks only the dashboard's own address, once.
import { act, screen } from "@testing-library/react-native";
import { StyleSheet } from "react-native";
import colours from "../../../web/src/data/logo_colors.json";
import { tickerLogo } from "@kaibot/shared/logos";
import { META, TILES } from "@kaibot/shared/tile";
import { draw } from "../testkit/render";
import { CompanyTile } from "../ui/CompanyTile";

jest.mock("../env", () => ({ ...jest.requireActual<object>("../env"), WEB_URL: "https://kaibo.example" }));
jest.mock("expo-image", () => { const { View } = jest.requireActual<typeof import("react-native")>("react-native"); return { Image: (p: object) => <View testID="logo" {...p} /> }; });

const calls: string[] = [];
let answer: () => Promise<Response>;
const reply = (body: object, status = 200) => () => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) } as Response);
beforeEach(() => { calls.length = 0; answer = reply({}); globalThis.fetch = ((u: string) => { calls.push(u); return answer(); }) as typeof fetch; });
const drawTile = async (symbol: string) => { await draw(<CompanyTile symbol={symbol} size={50} label />); await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
const box = () => StyleSheet.flatten(screen.getByLabelText(/^[A-Z]+$/).props.style) as { backgroundColor: string };
const logo = () => StyleSheet.flatten(screen.getByTestId("logo").props.style) as { width: number };
/** A stock with a logo of its own domain and no colour in the table. */
const stock = (s: string) => { META[s] = { domain: `${s.toLowerCase()}.com` }; delete TILES[s]; };

test("a stock of the table: its colour at once, edge to edge, and nothing is asked", async () => {
  stock("QA");
  TILES.QA = { bg: "#C8102E", pad: 0, sampled: true, from: tickerLogo("qa.com") };
  await drawTile("QA");
  expect(box().backgroundColor).toBe("#C8102E");
  expect(logo().width).toBe(54);
  expect(calls).toEqual([]);
});
test("a colour is used for its own image only", async () => {
  stock("QB");
  TILES.QB = { bg: "#C8102E", pad: 0, sampled: true, from: "https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/QB.png" };
  await drawTile("QB");
  expect(box().backgroundColor).toBe("#F4F5F7");
});
test("any other stock: the dashboard is asked once, the answer is kept; below 0 the logo is larger than the tile", async () => {
  stock("QC");
  answer = reply({ bg: "#0052CC", pad: -10 });
  await drawTile("QC");
  expect(calls).toEqual(["https://kaibo.example/api/logo?t=qc.com&tile=1"]);
  expect(box().backgroundColor).toBe("#0052CC");
  expect(logo().width).toBeCloseTo(54 * 1.2);
  await screen.unmount();
  await drawTile("QC");
  expect(calls).toHaveLength(1);
  expect(JSON.parse(localStorage.getItem("kb.logo-fills.v1")!)).toEqual({ [tickerLogo("qc.com")]: { bg: "#0052CC", pad: -10 } });
});
test.each([["no colour", {}], ["not a colour", { bg: "url(x)", pad: 0 }], ["a wild size", { bg: "#0052CC", pad: -400 }]])("%s in the answer: the soft white tile", async (_, body) => {
  const s = "QD" + "XYZ"[Object.keys(body).length];
  stock(s);
  answer = reply(body);
  await drawTile(s);
  expect(box().backgroundColor).toBe("#F4F5F7");
});
test("offline: the soft white tile, asked again by the next tile", async () => {
  stock("QE");
  answer = () => Promise.reject(new TypeError("offline"));
  await drawTile("QE");
  expect(box().backgroundColor).toBe("#F4F5F7");
  await screen.unmount();
  answer = reply({ bg: "#0052CC", pad: 0 });
  await drawTile("QE");
  expect(box().backgroundColor).toBe("#0052CC");
});
test("every stock whose tickerlogos image was read knows its domain, so that image is the one shown", () => {
  for (const [s, t] of Object.entries(colours as Record<string, { from?: string }>))
    if (t.from?.startsWith("https://cdn.tickerlogos.com/")) expect(tickerLogo(META[s].domain!)).toBe(t.from);
});
