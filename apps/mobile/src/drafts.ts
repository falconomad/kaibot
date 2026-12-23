// Rules that are not saved yet stay on this phone, in its own storage (src/install.ts), under the web's key.
import { setDraftStore } from "@kaibot/shared/profiles/builder/drafts";

setDraftStore({ getItem: (k) => localStorage.getItem(k), setItem: (k, v) => { localStorage.setItem(k, v); } });
