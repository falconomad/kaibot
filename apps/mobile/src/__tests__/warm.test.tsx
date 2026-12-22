import { act, render } from "@testing-library/react-native";
import { Warm } from "../warm";

const mockAt = { path: "/" }, mockPrefetch = jest.fn();
jest.mock("expo-router", () => ({ usePathname: () => mockAt.path, router: { prefetch: (to: string) => mockPrefetch(to) } }));
beforeEach(() => { jest.useFakeTimers(); mockPrefetch.mockClear(); mockAt.path = "/"; });
afterEach(() => jest.useRealTimers());

it("builds the four other tabs ahead, one after another", async () => {
  await render(<Warm ready />);
  await act(async () => { jest.advanceTimersByTime(5000); });
  expect(mockPrefetch.mock.calls.flat()).toEqual(["/positions", "/rule/rules", "/safety", "/more"]);
});
it("a tab the owner is on or has been to is left as it is (Closed stays Closed)", async () => {
  mockAt.path = "/positions";
  const r = await render(<Warm ready />);
  mockAt.path = "/safety";
  await r.rerender(<Warm ready />);
  await act(async () => { jest.advanceTimersByTime(5000); });
  expect(mockPrefetch.mock.calls.flat()).toEqual(["/rule/rules", "/more"]);
});
