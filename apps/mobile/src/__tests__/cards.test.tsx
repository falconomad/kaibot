// The clean-up's shared cards (ui/Cards.tsx): a row's whole width is the target, a state is never told by colour alone,
// the status card keeps its place while it loads.
import { fireEvent, screen } from "@testing-library/react-native";
import { FactStrip, ListCard, ListLoading, ListRow, SectionHead, StateCard, StatusCard } from "../ui/Cards";
import { draw } from "../testkit/render";

const { router } = jest.requireMock("expo-router");
test("a row opens its page or its sheet; without either it is no button", async () => {
  const open = jest.fn();
  await draw(<ListCard><ListRow icon="gauge" tone="blue" title="Level: Hunter" sub="Changed on the Rule page" to="/rule" /><ListRow icon="eye" title="Backup guard" state={{ tone: "green", word: "Watching", time: "12 s ago" }} onPress={open} /><ListRow icon="stops" title="Stop orders" state={{ tone: "grey", word: "Not in use" }} /></ListCard>);
  await fireEvent.press(screen.getByRole("link", { name: /Level: Hunter/ }));
  expect(router.push).toHaveBeenCalledWith("/rule");
  await fireEvent.press(screen.getByRole("button", { name: /Backup guard.*Watching/ }));
  expect(open).toHaveBeenCalledTimes(1);
  expect(screen.getAllByRole("button")).toHaveLength(1);
});
test("the status card says its word and sentence, its facts are read as pairs; loading says so", async () => {
  await draw(<><StatusCard tone="red" icon="warn" title="Halted" line="No new buys." facts={[{ label: "Run started", value: "Fri 11 Dec" }]} /><StatusCard loading tone="green" icon="shieldTick" title="Running" label="Loading the status" /></>);
  expect(screen.getByRole("alert", { name: "Halted. No new buys." })).toBeTruthy();
  expect(screen.getByLabelText("Run started: Fri 11 Dec")).toBeTruthy();
  expect(screen.getByRole("progressbar", { name: "Loading the status" })).toBeTruthy();
  expect(screen.queryByText("Running")).toBeNull();
});
test("section head, empty card and loading rows", async () => {
  const act = jest.fn();
  await draw(<><SectionHead count="5 working" action={{ label: "See all", onPress: act }}>Safety checks</SectionHead><StateCard title="No stocks yet">What it buys shows here.</StateCard><ListLoading rows={2} label="Loading the checks" /><FactStrip facts={[{ label: "In stocks", value: "60%" }]} /></>);
  await fireEvent.press(screen.getByRole("button", { name: "See all" }));
  expect(act).toHaveBeenCalled();
  expect(screen.getByText("5 working")).toBeTruthy(); expect(screen.getByRole("header", { name: "No stocks yet" })).toBeTruthy(); expect(screen.getByLabelText("Loading the checks")).toBeTruthy();
});
