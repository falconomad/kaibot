// The one way back (owner, 23 Dec 2026): seen, hit and named the same on every page.
import { fireEvent, screen } from "@testing-library/react-native";
import { readFileSync, readdirSync } from "fs";
import { join } from "path";
import { router } from "expo-router";
import { StyleSheet } from "react-native";
import { draw } from "../testkit/render";
import { makeTheme } from "../theme";
import { Back } from "../ui/Back";
import { T } from "../ui/Text";

const can = router.canGoBack as jest.Mock;
beforeEach(() => { (router.back as jest.Mock).mockClear(); (router.replace as jest.Mock).mockClear(); can.mockReturnValue(false); });

test("a 40 px disc in a 44 px target; the title stands beside it, not the page's name", async () => {
  await draw(<Back label="Rules" to="/rule/rules"><T accessibilityRole="header">New rule</T></Back>);
  const link = screen.getByRole("link", { name: "Back to Rules" }), size = StyleSheet.flatten(link.props.style);
  expect([size.minWidth, size.minHeight]).toEqual([44, 44]);
  expect(StyleSheet.flatten(screen.getByTestId("back-disc").props.style)).toMatchObject({ width: 40, height: 40, backgroundColor: makeTheme("dark").c.raised, boxShadow: makeTheme("dark").shadow.lift });
  expect(screen.getByRole("header", { name: "New rule" })).toBeTruthy();
  expect(screen.queryByText("Rules")).toBeNull();
});
test("it goes to where the owner came from, or to the page it names when opened on its own", async () => {
  await draw(<Back label="Portfolio" to="/positions" />);
  expect(screen.getByText("Portfolio")).toBeTruthy();
  await fireEvent.press(screen.getByRole("link", { name: "Back to Portfolio" }));
  expect(router.replace).toHaveBeenCalledWith("/positions");
  can.mockReturnValue(true);
  await fireEvent.press(screen.getByRole("link", { name: "Back to Portfolio" }));
  expect(router.back).toHaveBeenCalledTimes(1);
});
test("no page draws an arrow or a cross as a character", () => {
  const files = (d: string): string[] => readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.name === "__tests__" ? [] : e.isDirectory() ? files(join(d, e.name)) : e.name.endsWith(".tsx") ? [join(d, e.name)] : []));
  const bad = files(join(__dirname, "..")).filter((f) => /‹|›["`<]|×</.test(readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "")));
  expect(bad).toEqual([]);
});
