// The builder's state (lib/hooks/useRuleDraft.ts, shared with the native app) on the web's own calls and storage.
import { makeUseRuleDraft } from "./hooks/useRuleDraft";
import { deviceStore, library, saveDraft } from "./rulesApi";
import { rulesRpc } from "./rulesRpc";
import { useListCheck, useSavedList } from "./webLists";

export const useRuleDraft = makeUseRuleDraft({ store: { library: () => library(), saveDraft: (...a) => saveDraft(...a) }, linkDraft: (r, l) => rulesRpc.linkDraft(r, l), kv: deviceStore,
  useSavedList, useListCheck });
