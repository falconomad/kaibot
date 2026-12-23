// Large text (the walk at 360 px and 1.3x, 22 Dec 2026): a halt keeps all its words, and a closed trade's rule and reason
// each get their line instead of half of one.
import { screen } from "@testing-library/react-native";
import { Dimensions } from "react-native";
import { HaltBar } from "../ui/AppHeader";
import { StockRow } from "../ui/StockParts";
import { draw } from "../testkit/render";

afterEach(() => { jest.restoreAllMocks(); });
test("the halt line may take two lines", async () => {
  await draw(<HaltBar items={["kaibo halted buying for today"]} />);
  expect(screen.getByText("kaibo halted buying for today").props.numberOfLines).toBe(2);
});
test.each([[1, "nowrap"], [1.3, "wrap"]])("text size %s: the rule and the reason are set to %s", async (fontScale, flexWrap) => {
  jest.spyOn(Dimensions, "get").mockReturnValue({ width: 360, height: 800, scale: 2, fontScale });
  await draw(<StockRow symbol="JPM" name="JPMorgan Chase" rule="Trend momentum" sub="stopped out" end={null} label="JPM" />);
  expect(JSON.stringify(screen.toJSON())).toContain(`"flexWrap":"${flexWrap}"`);
});
