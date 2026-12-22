// The owner-only profile RPCs the Custom screens call (#1905 contract). Kept out of lib/api.ts so they stay in the Custom
// chunk (size budget, #297). Each read answers null while its function is not in the database yet (PR #1920 not
// applied): the screens feature-detect on that. A save throws the server's refusal ({code, message, hint}).
import { optionalRpc as call } from "../../lib/api";
import type { Capabilities, ProfileDetail, ProfileTrial, SaveArgs, SaveResult } from "./contract";

export const profilesRpc = {
  capabilities: async () => (await call("kb_profile_capabilities")) as Capabilities | null,
  profile: async (id: number) => (await call("kb_profile_get", { p_id: id })) as ProfileDetail | null,
  trials: async (id: number) => { const v = await call("kb_profile_trials", { p_id: id }); return Array.isArray(v) ? v as ProfileTrial[] : null; },
  testNow: async (id: number, version: number) => call("kb_profile_test_now", { p_id: id, p_version: version }),
  save: async (args: SaveArgs) => (await call("kb_profile_save", { ...args })) as SaveResult | null,
};
