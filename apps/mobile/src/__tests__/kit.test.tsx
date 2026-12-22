// The kit's behaviour that a screenshot cannot show, once as an iPhone and once as an Android phone.
import { act, fireEvent, screen } from "@testing-library/react-native";
import { BackHandler, Platform, StyleSheet } from "react-native";
import { router } from "expo-router";
import { overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import TabsLayout from "../../app/(tabs)/_layout";
import { AppHeader, HaltBar } from "../ui/AppHeader";
import { Button } from "../ui/Button";
import { ConfirmSheet, TypedConfirm } from "../ui/ConfirmSheet";
import { LevelGauge } from "../ui/LevelGauge";
import { Toggle } from "../ui/Toggle";
import { Segmented } from "../ui/Segmented";
import { Sheet } from "../ui/Sheet";
import { TabBar } from "../ui/TabBar";
import { Pill } from "../ui/Pill";
import { T } from "../ui/Text";
import { useBackCloses } from "../ui/platform";

test("the header: logo, PAPER, the run and one status line, which opens Safety", async () => {
  await draw(<AppHeader />, { frame: makeFrame() });
  expect(screen.getByLabelText("kaibo")).toBeTruthy();
  expect(screen.getByText("PAPER")).toBeTruthy();
  expect(screen.getByRole("button", { name: /^Run: .*Change run$/ })).toBeTruthy();
  await fireEvent.press(screen.getByRole("link", { name: /^Trading: / }));
  expect(router.navigate).toHaveBeenCalledWith("/safety");
});
test("offline: the figures' time, and that nothing below is live", async () => {
  await draw(<AppHeader />, { frame: makeFrame(overview(), undefined, { online: false, readAt: Date.UTC(2026, 11, 12, 15) }) });
  expect(screen.getByText(/This device is offline:/)).toBeTruthy();
  expect(screen.getByText(/do not update until the connection is back/)).toBeTruthy();
});
test("the halt bar shows the first problem, counts the rest, and lists all of them", async () => {
  await draw(<HaltBar items={["Daily loss limit", "Books disagree"]} />);
  expect(screen.getByText("+1")).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: "Daily loss limit, and 1 more" }));
  expect(screen.getByText("Limit or safety halt in force")).toBeTruthy();
  expect(screen.getByText("Books disagree")).toBeTruthy();
});
test("the tab bar: the web's five, the open one selected", async () => {
  await draw(<TabBar />, { frame: makeFrame() });
  expect(screen.getAllByRole("tab").map((x) => x.props.accessibilityLabel.split(",")[0])).toEqual(["Home", "Portfolio", "Rules", "Safety", "More"]);
  expect(screen.getByRole("tab", { name: "Home", selected: true })).toBeTruthy();
});
test("a sheet closes by its button and by Android's back, never while something is being sent", async () => {
  const close = jest.fn();
  const r = await draw(<Sheet open onClose={close} title="Pause buying"><T>Words</T></Sheet>);
  await fireEvent.press(screen.getAllByRole("button", { name: "Close" }).at(-1)!);
  expect(close).toHaveBeenCalledTimes(1);
  const back = () => act(() => { r.root!.queryAll((n) => typeof n.props.onRequestClose === "function")[0]?.props.onRequestClose(); });
  await back();
  expect(close).toHaveBeenCalledTimes(2);
  await r.again(<Sheet open busy onClose={close} title="Pause buying"><T>Words</T></Sheet>);
  await back();
  expect(close).toHaveBeenCalledTimes(2);
});
test("Android's back closes a layer first and waits while it is busy", async () => {
  let press: (() => boolean) | undefined;
  const spy = jest.spyOn(BackHandler, "addEventListener").mockImplementation((_e, f) => { press = f as () => boolean; return { remove: () => { press = undefined; } }; });
  const close = jest.fn();
  const Layer = ({ busy }: { busy: boolean }) => { useBackCloses(true, close, busy); return null; };
  const r = await draw(<Layer busy={false} />);
  expect(press!()).toBe(true);
  await r.again(<Layer busy />);
  expect(press!()).toBe(true);
  expect(close).toHaveBeenCalledTimes(1);
  // another page lies on top ("New paper run" from the header, over an open list): back is that page's, not ours
  await r.again(<Layer busy={false} />);
  const route = (jest.requireMock("expo-router") as { __route: { focused: boolean } }).__route;
  route.focused = false;
  expect(press!()).toBe(false);
  route.focused = true;
  expect(close).toHaveBeenCalledTimes(1);
  spy.mockRestore();
});
test("text: each weight is its own font file; Android gets no extra line padding", async () => {
  await draw(<T weight="600">Outfit</T>);
  const s = StyleSheet.flatten(screen.getByText("Outfit").props.style);
  expect(s.fontFamily).toBe("Outfit_600SemiBold");
  expect(s.fontWeight).toBeUndefined();
  expect(s.includeFontPadding).toBe(Platform.OS === "android" ? false : undefined);
});
test("a loss is said with its sign and an arrow, not by colour alone; a control says its state", async () => {
  await draw(<><Pill v={-3}>−$3.00 today</Pill><Segmented label="View" items={[["a", "$"], ["b", "%"]]} value="a" onChange={() => {}} /><Button label="Send" busy /></>);
  expect(screen.getByText(/\u25BC.*−\$3\.00 today/)).toBeTruthy();
  expect(screen.getByRole("radio", { name: "$", selected: true })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
});
test("a typed confirmation unlocks only on its words, in any case, and says how many letters are left", async () => {
  const send = jest.fn();
  await draw(<TypedConfirm open onClose={() => {}} title="Save with 1 safety net off?" words="turn off" confirm="Save with 1 net off" keep="Keep the nets on" onConfirm={send}><T>Risk</T></TypedConfirm>);
  const go = () => screen.getByRole("button", { name: "Save with 1 net off" });
  expect(go()).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Type turn off to confirm"), "turn");
  expect(screen.getByText("4 to go")).toBeTruthy();
  expect(go()).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Type turn off to confirm"), " Turn OFF ");
  await fireEvent.press(go());
  expect(send).toHaveBeenCalledWith(" Turn OFF ");
});
test("a confirmation that is being sent cannot be closed or sent twice", async () => {
  const close = jest.fn(), send = jest.fn();
  await draw(<ConfirmSheet open busy onClose={close} title="Sell everything" confirm="Sell everything" onConfirm={send}><T>All of it</T></ConfirmSheet>);
  await fireEvent.press(screen.getByRole("button", { name: "Sending…" }));
  await fireEvent.press(screen.getByRole("button", { name: "Cancel" }));
  expect(send).not.toHaveBeenCalled();
  expect(close).not.toHaveBeenCalled();
});
test("a switch says what it switches and its state; the gauge moves by VoiceOver's and TalkBack's own gesture", async () => {
  const flip = jest.fn(), pick = jest.fn();
  await draw(<><Toggle name="Market filter" on onChange={flip} /><LevelGauge level="balanced" onChange={pick} hue="#5CD5E5" /></>);
  await fireEvent.press(screen.getByRole("switch", { name: "Market filter", checked: true }));
  expect(flip).toHaveBeenCalledWith(false);
  await fireEvent(screen.getByLabelText("How bold"), "accessibilityAction", { nativeEvent: { actionName: "increment" } });
  expect(pick).toHaveBeenCalledWith("aggressive");
});
test("the warm-up builds the other tabs, never the one that is open: it would forget its address", async () => {
  jest.useFakeTimers();
  const mock = jest.requireMock("expo-router") as { __route: { path: string }; router: { prefetch: jest.Mock } };
  mock.router.prefetch.mockClear();
  mock.__route.path = "/positions"; // opened at once, at "Closed", by a notification or a quick tap
  await draw(<TabsLayout />, { frame: makeFrame() });
  await act(async () => { jest.advanceTimersByTime(5000); });
  expect(mock.router.prefetch.mock.calls.map((c) => c[0])).toEqual(["/rule/rules", "/safety", "/more"]);
  mock.__route.path = "/";
  jest.useRealTimers();
});
