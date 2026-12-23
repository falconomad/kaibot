// The "Soft" buttons (owner, 23 Dec 2026; docs/design/buttons_soft.md): the web's faces and shadows, read by React Native.
import { screen } from "@testing-library/react-native";
import { StyleSheet, type ViewStyle } from "react-native";
import { draw } from "../testkit/render";
import { makeTheme } from "../theme";
import { Button } from "../ui/Button";
import { Chip } from "../ui/Pill";
import { Segmented } from "../ui/Segmented";
import { type Face, face } from "../ui/soft";

// what React Native itself makes of the words before they reach the phone (it ships no types for these two)
type Read = (words: unknown) => unknown[];
const processBoxShadow = jest.requireActual<{ default: Read }>("react-native/Libraries/StyleSheet/processBoxShadow").default;
const processBackgroundImage = jest.requireActual<{ default: Read }>("react-native/Libraries/StyleSheet/processBackgroundImage").default;
const FACES: Face[] = ["raised", "main", "end", "on", "thumb"];
const drawn = (role: string, name: string) => StyleSheet.flatten(screen.getByRole(role as "button", { name }).props.style) as ViewStyle;

test.each(["dark", "light"] as const)("%s: a phone can read every shadow and gradient of the web's buttons", (scheme) => {
  const t = makeTheme(scheme);
  for (const [k, v] of Object.entries(t.shadow)) expect([k, processBoxShadow(v).length]).toEqual([k, v.split(/,(?![^(]*\))/).length]);
  // Android empties the hole of an inner shadow by the button's width alone: the pressed shade must pass half of any button
  expect(Number(/inset 0 0 0 (\d+)px/.exec(t.shadow.press)?.[1])).toBeGreaterThan(600);
  for (const f of FACES) {
    const up = face(t, f), down = face(t, f, true);
    expect(up.borderWidth).toBe(0);
    expect(up.boxShadow).not.toBe(down.boxShadow);
    if (up.backgroundImage) expect(processBackgroundImage(up.backgroundImage)).toHaveLength(1);
    expect(face(t, f, false, true).boxShadow).toBeUndefined();
  }
});
test("the kinds: a blue face, a red face, red words on the plain face; not available has no shadow", async () => {
  const { c, shadow } = makeTheme("dark");
  await draw(<><Button label="Go" primary /><Button label="Sell" kind="destructive" /><Button label="Sell everything" kind="danger" /><Button label="Wait" disabled /></>);
  expect(drawn("button", "Go")).toMatchObject({ backgroundColor: c.main2, boxShadow: shadow.liftMain });
  expect(drawn("button", "Sell")).toMatchObject({ backgroundColor: c.end2, boxShadow: shadow.liftEnd });
  expect(drawn("button", "Sell everything")).toMatchObject({ backgroundColor: c.raised, boxShadow: shadow.lift });
  expect(StyleSheet.flatten(screen.getByText("Sell everything").props.style)).toMatchObject({ color: c.loss });
  expect(drawn("button", "Wait")).toMatchObject({ backgroundColor: c.surface2, opacity: 0.45 });
  expect(drawn("button", "Wait").boxShadow).toBeUndefined();
});
test("a picker is a thumb in a groove, a chosen filter is ink", async () => {
  const { c, shadow } = makeTheme("dark");
  await draw(<><Segmented label="Period" items={[["d", "Day"], ["w", "Week"]] as const} value="d" onChange={() => {}} /><Chip label="Sales" on /><Chip label="Buys" /></>);
  expect(drawn("radio", "Day")).toMatchObject({ backgroundColor: c.thumb, boxShadow: shadow.lift });
  expect(drawn("radio", "Week").boxShadow).toBeUndefined();
  expect(drawn("button", "Sales")).toMatchObject({ backgroundColor: c.text });
  expect(drawn("button", "Buys")).toMatchObject({ backgroundColor: c.raised });
});
