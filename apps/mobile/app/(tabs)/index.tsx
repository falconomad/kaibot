import { HomeScreen } from "@/home/HomeScreen";
import { useKb } from "@/kb";

export default function Page() {
  return <HomeScreen kb={useKb()} />;
}
