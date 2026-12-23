// "Enter the code from your email" survives the app being ended by the phone while she reads that e-mail: the address the code
// went to, for the hour in which it works. Kept where the session is kept, gone once she is in or asks for another address.
import { secureStorage } from "../secureStorage";

const KEY = "kb-code-sent", HOUR = 3_600_000;
export const codeSent = (email: string) => secureStorage.setItem(KEY, JSON.stringify({ email: email.trim(), at: Date.now() })).catch(() => {});
export const codeDone = () => secureStorage.removeItem(KEY).catch(() => {});
export async function codeWaits(now = Date.now()): Promise<string | null> {
  try {
    const v = JSON.parse((await secureStorage.getItem(KEY)) ?? "null") as { email?: unknown; at?: unknown } | null;
    return v && typeof v.email === "string" && typeof v.at === "number" && now - v.at < HOUR && now >= v.at ? v.email : null;
  } catch { return null; }
}
