// R46-PHONE-4: "Back to Settings", and Android's back button, lead from a part of Settings to Settings, not to More.
import { at, go, open } from "../testkit/realapp";
import { fireEvent, screen } from "@testing-library/react-native";
import { router } from "expo-router";

test("the way back from a part of Settings is Settings", async () => {
  await open(); await go(() => router.navigate("/more")); await go(() => router.navigate("/settings"));
  await go(() => router.navigate("/settings?s=levels" as never)); expect(at()).toBe("/settings?s=levels");
  await fireEvent.press(screen.getAllByRole("link", { name: /Back to Settings/ }).at(-1)!); await go(() => {});
  expect(at()).toBe("/settings");
  await go(() => router.back()); expect(at()).toBe("/more");
}, 20_000);
