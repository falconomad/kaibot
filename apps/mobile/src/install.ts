// Runs before every other module of the app: storage first, then src/fast.ts over it.
import "expo-sqlite/localStorage/install";
import { makeFast } from "./fast";

makeFast();
