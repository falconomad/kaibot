import { Screen } from "./Screen";
import { Empty } from "./States";

/** A destination whose native screen is not built yet: says so, and where it is on the web app meanwhile. */
export function NotYet({ title, web }: { title: string; web: string }) {
  return (
    <Screen>
      <Empty title={title}>{`This screen comes to the app with the M33 native-app issues. Until then it is on the web app, at ${web}.`}</Empty>
    </Screen>
  );
}
