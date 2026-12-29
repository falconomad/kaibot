// A file handed to the phone's share sheet (save to Files, send, open elsewhere). It is written to the app's own cache
// first, and the last one is replaced.
import { File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";

async function share(name: string, body: string, mimeType: string, UTI: string): Promise<void> {
  if (!(await Sharing.isAvailableAsync())) throw new Error("this phone cannot share files");
  const f = new File(Paths.cache, name);
  f.create({ overwrite: true });
  f.write(body);
  await Sharing.shareAsync(f.uri, { mimeType, UTI, dialogTitle: name });
}
export const shareCsv = (name: string, body: string) => share(name, body, "text/csv", "public.comma-separated-values-text");
export const shareText = (name: string, body: string) => share(name, body, "text/plain", "public.plain-text");
