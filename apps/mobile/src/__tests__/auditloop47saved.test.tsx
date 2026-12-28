// R47-PHONE-1: a draft that was saved after its page was left: its address opens the saved rule, never an empty copy.
import { at, go, open } from "../testkit/realapp";
import { finishDraft } from "@kaibot/shared/profiles/builder/drafts";
import { router } from "expo-router";

test("the address of a draft that was saved meanwhile opens the saved rule", async () => {
  await open(); finishDraft("mine", 21); await go(() => router.push("/profiles/custom?d=mine&s=review" as never));
  expect(at()).toContain("/profiles/custom/21");
}, 20_000);
