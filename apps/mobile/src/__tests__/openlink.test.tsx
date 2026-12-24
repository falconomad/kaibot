// The button of the sign-in e-mail, on the phone: the website's /open hands the link over as kaibo://open?...
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import { APP_LINK } from "@kaibot/shared/openlink";
import { BAD_LINK } from "@kaibot/shared/signinwords";
import { AuthProvider, useAuth } from "../auth";
import { OpenLink } from "../signin/OpenLink";
import { Register } from "../signin/Register";
import { fakeClient, sessionOf } from "../testkit/client";
import { ThemeProvider } from "../theme";
import { T } from "../ui/Text";

let mockParams: Record<string, string> = {};
const mockTo = jest.fn();
jest.mock("expo-router", () => ({ useFocusEffect: () => {}, router: { dismissTo: (p: string) => mockTo(p) }, useLocalSearchParams: () => mockParams }));
jest.mock("../env", () => ({ ...jest.requireActual<object>("../env"), WEB_URL: "https://kaibo.example" }));

let qc: QueryClient;
const Send = () => { const { sendCode } = useAuth(); return <T accessibilityRole="button" onPress={() => void sendCode("owner@example.com")}>send</T>; };
const show = (o: ReturnType<typeof fakeClient>, ui = <OpenLink />) => {
  qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  return render(<ThemeProvider scheme="dark"><QueryClientProvider client={qc}><AuthProvider client={o.client}>{ui}</AuthProvider></QueryClientProvider></ThemeProvider>);
};
beforeEach(() => { mockTo.mockClear(); });
afterEach(() => { qc?.clear(); });
const owner = { rpc: { kb_claim_owner: true } };

test("the app's own e-mail leads to the page that opens the app", async () => {
  mockParams = {};
  const o = fakeClient(owner);
  await show(o, <Send />);
  await fireEvent.press(screen.getByRole("button", { name: "send" }));
  expect(o.auth.signInWithOtp).toHaveBeenCalledWith({ email: "owner@example.com", options: { shouldCreateUser: false, emailRedirectTo: `https://kaibo.example${APP_LINK}` } });
});
test("a code signs in, once, and the app opens", async () => {
  mockParams = { code: "code-one-1" };
  const o = fakeClient(owner);
  await show(o);
  await waitFor(() => expect(mockTo).toHaveBeenLastCalledWith("/"));
  expect(o.auth.exchangeCodeForSession.mock.calls).toEqual([["code-one-1"]]);
});
test("a token_hash signs in too", async () => {
  mockParams = { token_hash: "pkce_abcdef12" };
  const o = fakeClient(owner);
  await show(o);
  await waitFor(() => expect(mockTo).toHaveBeenLastCalledWith("/"));
  expect(o.auth.verifyOtp).toHaveBeenCalledWith({ token_hash: "pkce_abcdef12", type: "email" });
});
test("the second factor is still asked for: the link goes on to its page, not inside", async () => {
  mockParams = { code: "code-two-2" };
  const o = fakeClient(owner);
  o.auth.exchangeCodeForSession.mockImplementationOnce(async () => { o.emit("SIGNED_IN", sessionOf({ factor: true })); return { error: null }; });
  await show(o);
  await waitFor(() => expect(mockTo).toHaveBeenLastCalledWith("/sign-in"));
  expect(mockTo).not.toHaveBeenCalledWith("/");
  expect(o.calls).toEqual([]);
});
test("a used link, one asked for elsewhere, or a refused one: said in words, with the way to sign-in", async () => {
  for (const p of [{ code: "code-old-3" }, { error: "link" }]) {
    mockParams = p as never;
    const o = fakeClient(owner);
    o.auth.exchangeCodeForSession.mockResolvedValue({ error: { message: "PKCE code verifier not found in storage" } });
    const v = await show(o);
    expect(await screen.findByText(BAD_LINK)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Go to sign-in" })).toBeTruthy();
    await v.unmount();
  }
});
test("signed in already: the link stays unused; no link at all: the sign-in page", async () => {
  mockParams = { token_hash: "pkce_unused99" };
  const o = fakeClient({ session: sessionOf(), ...owner });
  const v = await show(o);
  await waitFor(() => expect(mockTo).toHaveBeenLastCalledWith("/"));
  expect(o.auth.verifyOtp).not.toHaveBeenCalled();
  await v.unmount();
  mockParams = {};
  await show(fakeClient(owner));
  await waitFor(() => expect(mockTo).toHaveBeenLastCalledWith("/sign-in"));
});
test("a member who has just registered goes on to their own page, not a card that says Checking…", async () => {
  mockParams = {};
  const o = fakeClient({ rpc: { kb_claim_owner: false, kb_me: { member: true, name: "Sam", can_invite: false } } });
  await show(o, <Register />);
  await screen.findByText("Register with an invite");
  expect(mockTo).not.toHaveBeenCalled();
  await act(async () => { o.emit("SIGNED_IN", sessionOf()); });
  await waitFor(() => expect(mockTo).toHaveBeenLastCalledWith("/sign-in"));
});
