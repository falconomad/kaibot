// The list hooks (lib/hooks/useLists.ts, shared with the native app) on the web's own calls.
import { api } from "./api";
import { makeListHooks } from "./hooks/useLists";
import { library } from "./rulesApi";

export const { useListCheck, useSavedList, useListEditor, useThemePick } = makeListHooks({
  tickerLists: () => api.tickerLists(), saveTickerList: (n, s) => api.saveTickerList(n, s), deleteTickerList: (n) => api.deleteTickerList(n),
  checkTicker: (s) => api.checkTicker(s), runTickerCheck: (s) => api.runTickerCheck(s),
}, () => library());
