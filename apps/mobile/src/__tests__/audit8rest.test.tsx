// Audit 8, phones, what was left: a logo that never answers, and no mail app on the phone (#2031, #2035).
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { Linking } from "react-native";
import { META, TILES } from "@kaibot/shared/tile";
import { READ_MS } from "../patient";
import { PeopleCard } from "../settings/People";
import { draw } from "../testkit/render";
import { CompanyTile } from "../ui/CompanyTile";
import { api } from "../webapi";

jest.mock("../env", () => ({ ...jest.requireActual<object>("../env"), WEB_URL: "https://kaibo.example" }));

describe("PH8-1: a logo that never answers", () => {
  const was = global.fetch, asked: string[] = [];
  const never = (u: unknown) => { asked.push(String(u)); return new Promise<never>(() => {}); };
  beforeEach(() => { asked.length = 0; jest.useFakeTimers(); });
  afterEach(() => { global.fetch = was; jest.useRealTimers(); });
  const wait = (ms: number) => act(async () => { await jest.advanceTimersByTimeAsync(ms); });
  test("its colour is given up after 15 seconds, and the next tile asks again", async () => {
    META.QZ = { domain: "qz.com" }; delete TILES.QZ;
    global.fetch = never as never;
    await draw(<CompanyTile symbol="QZ" label />);
    await wait(READ_MS + 100);
    await screen.unmount();
    await draw(<CompanyTile symbol="QZ" label />);
    expect(asked.filter((u) => u.includes("t=qz.com"))).toHaveLength(2);
  });
  test("a phone without AbortSignal.timeout: many unknown companies do not keep the later ones waiting for ever", async () => {
    const timeout = AbortSignal.timeout;
    delete (AbortSignal as { timeout?: unknown }).timeout;
    try {
      global.fetch = never as never;
      const names = Array.from({ length: 12 }, (_, i) => `ZQ${String.fromCharCode(65 + i)}`);
      await draw(<>{names.map((s) => <CompanyTile key={s} symbol={s} />)}</>);
      await wait(READ_MS * 12 + 1000);
      expect(new Set(asked.filter((u) => u.includes("logo-domain"))).size).toBe(names.length);
    } finally { Object.defineProperty(AbortSignal, "timeout", { configurable: true, value: timeout }); }
  });
});

test("PH8-13: a phone without a mail app says so, and the link can still be copied", async () => {
  jest.spyOn(api, "inviteList").mockResolvedValue({ invites: [], cap: 5, taken: 0 } as never);
  jest.spyOn(api, "inviteCreate").mockResolvedValue({ email: "a@example.com", code: "ABCD-1234", link: "/register?code=ABCD-1234", reused: false } as never);
  const open = jest.spyOn(Linking, "openURL").mockRejectedValue(new Error("No Activity found to handle Intent"));
  await draw(<PeopleCard />);
  await waitFor(() => expect(screen.getByText(/5 of 5 places left/)).toBeTruthy());
  await fireEvent.press(screen.getByText("Invite someone"));
  await fireEvent.changeText(screen.getByLabelText("Their email"), "a@example.com");
  await fireEvent.press(screen.getByRole("button", { name: "Create invite" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Share by email" }));
  expect(open.mock.calls[0][0]).toMatch(/^mailto:/);
  expect(await screen.findByText("This phone has no mail app to open. Copy the link and send it another way.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Copy link" })).toBeTruthy();
});
