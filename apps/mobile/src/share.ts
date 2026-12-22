// A file handed to the phone's share sheet (save to Files, send, open elsewhere). It is written to the app's own cache
// first, and the last one is replaced.
import { File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";

export async function shareCsv(name: string, body: string): Promise<void> {
  if (!(await Sharing.isAvailableAsync())) throw new Error("this phone cannot share files");
  const f = new File(Paths.cache, name);
  f.create({ overwrite: true });
  f.write(body);
  await Sharing.shareAsync(f.uri, { mimeType: "text/csv", UTI: "public.comma-separated-values-text", dialogTitle: name });
}
