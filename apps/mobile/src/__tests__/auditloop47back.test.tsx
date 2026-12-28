// R47-PHONE-2: Settings left by Home; More opens Settings again; its button "Back to More" leads to More, not Home.
import { at, open, tab } from "../testkit/realapp";
import { act, fireEvent, screen } from "@testing-library/react-native";
import { router } from "expo-router";

test("Back to More leads to More, also when the tab opened Settings again", async () => {
  await open(); await tab(/^More/); await act(async () => { router.push("/settings" as never); await new Promise((r) => setTimeout(r, 700)); });
  expect(await tab(/^Home/)).toBe("/"); expect(await tab(/^More/)).toBe("/settings");
  await act(async () => { await fireEvent.press(screen.getByLabelText("Back to More")); await new Promise((r) => setTimeout(r, 700)); });
  expect(at()).toBe("/more");
}, 20_000);
