import { HomeScreen } from "@/home/HomeScreen";
import { useKb } from "@/kb";

export default function Home() {
  return <HomeScreen kb={useKb()} />;
}
