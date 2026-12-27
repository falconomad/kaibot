// Audit loop, round 20 on the phones.
import { screen } from "@testing-library/react-native";
import { draw } from "../testkit/render";
import { PriceChart } from "../ui/PriceChart";

test("R20, remark R1: the label has the first buy's own day, also when that day's close is missing", async () => {
  const pts = ["2026-11-17", "2026-11-19", "2026-11-20"].map((session, i) => ({ session, close: 100 + i, avg: null }));  // no close of 18 Nov
  await draw(<PriceChart pts={pts} mark={{ session: "2026-11-18", price: 106.92 }} />);
  expect(screen.getByRole("image").props.accessibilityLabel).toBe("Price $102.00 at the last close; first bought 18 Nov, average $106.92");
});
