// The Notifications card: on an iPhone and in Expo Go it says where they do come; in the installed Android app it is the web's.
import { fireEvent, screen } from "@testing-library/react-native";
import { PUSH_NOT_SET_UP } from "@kaibot/shared/pushkinds";
import { NotificationsCard, WHY_NOT } from "../settings/NotificationsCard";
import { draw } from "../testkit/render";

const mockWhere = jest.fn(() => "ok"), mockSaved = jest.fn((): unknown => null), mockTurnOn = jest.fn(async (_: unknown): Promise<unknown> => ({ ok: true, endpoint: "ExponentPushToken[a]" })), mockSave = jest.fn(async (_: unknown) => {}), mockTurnOff = jest.fn(async () => {});
jest.mock("../notify", () => ({ where: () => mockWhere(), saved: () => mockSaved(), turnOn: (p: unknown) => mockTurnOn(p), save: (p: unknown) => mockSave(p), turnOff: () => mockTurnOff() }));
const web = { endpoint: "https://web.push.apple.com/abc", channel: "webpush", device: "iPhone", categories: [], active: true, created_at: "2026-12-01T10:00:00Z", last_ok: null };
const mine = { ...web, endpoint: "ExponentPushToken[a]", channel: "expo", device: "Android phone" };
let mockStatus: unknown;
const mockOff = jest.fn(async (_: string) => ({ ok: true }));
jest.mock("../webapi", () => ({ api: { notifyStatus: async () => mockStatus, notifyUnsubscribe: (e: string) => mockOff(e), notifyTest: async () => ({ ok: true }) } }));
const answer = (devices: unknown[]) => ({ vapid_public: "k", dry_run: false, sender_seen: null, devices, recent: [] });
const mocks = [mockTurnOn, mockSave, mockTurnOff, mockOff];
beforeEach(() => { mocks.forEach((m) => m.mockClear()); mockWhere.mockReturnValue("ok"); mockSaved.mockReturnValue(null); mockStatus = answer([]); });

test.each(["iphone", "expo-go", "no-project"] as const)("%s: why not here and where instead, with no switch that does nothing; other devices can still be removed", async (w) => {
  mockWhere.mockReturnValue(w);
  mockStatus = answer([web]);
  await draw(<NotificationsCard />);
  expect(await screen.findByText(WHY_NOT[w])).toBeTruthy();
  expect(screen.queryByRole("switch")).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: /^Remove iPhone/ }));
  expect(mockOff).toHaveBeenCalledWith(web.endpoint);
});
test("the database is not ready: said, nothing offered", async () => {
  mockStatus = null;
  await draw(<NotificationsCard />);
  expect(await screen.findByText(PUSH_NOT_SET_UP)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});
test("all kinds on by default; what is switched off and the quiet hours go along", async () => {
  await draw(<NotificationsCard />);
  await screen.findByText("Turn on for this device");
  expect(screen.getAllByRole("switch", { checked: true })).toHaveLength(6);
  await fireEvent.press(screen.getByRole("switch", { name: /^Each order/ }));
  await fireEvent.press(screen.getByRole("switch", { name: /^Quiet hours/ }));
  await fireEvent.changeText(screen.getByLabelText("Quiet hours until"), "6");
  expect(screen.getByRole("button", { name: "Turn on for this device" })).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Quiet hours until"), "06:30");
  await fireEvent.press(screen.getByRole("button", { name: "Turn on for this device" }));
  expect(mockTurnOn).toHaveBeenCalledWith({ categories: ["plan", "reminder", "summary", "rule_test", "safety"], quietFrom: "22:00", quietUntil: "06:30" });
});
test("refused in the phone's settings: how to allow them", async () => {
  mockTurnOn.mockResolvedValueOnce({ ok: false, why: "denied" });
  await draw(<NotificationsCard />);
  await fireEvent.press(await screen.findByRole("button", { name: "Turn on for this device" }));
  expect(await screen.findByRole("button", { name: "Open this phone's settings" })).toBeTruthy();
});
test("on: save, test, off; stopped without a word: said", async () => {
  mockSaved.mockReturnValue({ endpoint: mine.endpoint, categories: ["safety"], quietFrom: null, quietUntil: null });
  mockStatus = answer([mine]);
  await draw(<NotificationsCard />);
  await fireEvent.press(await screen.findByRole("button", { name: "Save" }));
  expect(mockSave).toHaveBeenCalledWith({ categories: ["safety"], quietFrom: null, quietUntil: null });
  await fireEvent.press(screen.getByRole("button", { name: "Turn off on this device" }));
  expect(mockTurnOff).toHaveBeenCalled();
  await screen.unmount();
  mockStatus = answer([{ ...mine, active: false }]);
  await draw(<NotificationsCard />);
  expect(await screen.findByText(/They were on, but the phone no longer accepts them/)).toBeTruthy();
});
test("R4-APP-2, -3: taken off the list elsewhere: said so; a device that is off can be removed as well", async () => {
  mockSaved.mockReturnValue({ endpoint: mine.endpoint, categories: ["safety"], quietFrom: null, quietUntil: null, removed: true });
  mockStatus = answer([{ ...web, active: false }]);
  await draw(<NotificationsCard />);
  expect(await screen.findByText(/They were on, but this device was taken off the list of devices\. Nothing arrives here until you turn them on again\./)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Turn on for this device" })).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: /^Remove iPhone/ }));
  expect(mockOff).toHaveBeenCalledWith(web.endpoint);
});
test("safety can be switched off, and no word says that it comes anyway; with every kind off Save says that nothing comes (R2-APP-3)", async () => {
  mockSaved.mockReturnValue({ endpoint: mine.endpoint, categories: ["safety"], quietFrom: null, quietUntil: null });
  mockStatus = answer([mine]);
  await draw(<NotificationsCard />);
  await screen.findByRole("button", { name: "Save" });
  expect(screen.queryByText(/always comes/i)).toBeNull();
  expect(screen.getByRole("switch", { name: /^Quiet hours \(urgent safety messages still come\)/ })).toBeTruthy();
  await fireEvent.press(screen.getByRole("switch", { name: /^Safety/ }));
  expect(screen.queryByText(/still come/)).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Save" }));
  expect(mockSave).toHaveBeenCalledWith({ categories: [], quietFrom: null, quietUntil: null });
  expect(await screen.findByText("Saved. Every kind is off: only a rule with “Tell me when it trades” still sends its message.")).toBeTruthy();
});
