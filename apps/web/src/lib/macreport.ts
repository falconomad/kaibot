// What the Mac's own service tells through the engine's heartbeat (engine/mac_report.py, audit 8 O8-4, #2042): whether its
// alarms are on and how the last nightly job ended, as notes for the Safety page. Pure and defensive: the heartbeat is
// untrusted jsonb, and an engine without the block (or one that runs somewhere else) shows nothing.
import { NAME } from "../brand/brand";
import { day, timeBoth } from "./fmt";

export interface MacNote { key: string; title: string; sub: string; head: string; text: string[]; steps: string[] }
type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : null);
const words = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

const STEP: Record<string, string> = { backup: "the backup", fetch_daily: "the daily prices", custom_history: "prices for your own lists",
  av_earnings: "the earnings dates", migration_record: "the database check" };
/** The Mac's three alarms (engine/mac_report.py CHECKS), in the words of the push (migration 0112). */
const CHECK: Record<string, string> = { engine: `${NAME} itself`, daily: "the nightly job", release: `updates of ${NAME}` };
/** What each reason means and what to do about it; the ones with a second text are the owner's to mend. */
const WHY: Record<string, [string, string?]> = {
  offbox_permission: ["The backup is on the Mac only: macOS does not let the nightly job write to iCloud Drive. If the Mac is lost, the copy is lost with it.",
    "On the Mac, open System Settings, Privacy & Security, Full Disk Access. Press +, then Cmd+Shift+G, type /bin/bash, press Open and switch bash on. The next night's backup then reaches iCloud."],
  offbox: ["The backup is on the Mac only: the copy to iCloud Drive or the external disk was not written.",
    "Check that the Mac is signed in to iCloud Drive with free space, or that the disk is plugged in."],
  runner: ["The research files are missing from the backup: the Mac does not let the nightly job read them.",
    "In Terminal on the Mac, in the project's folder: sudo ./scripts/install_runner.sh --fix-perms --user followed by the research runner's user name. The full line is in the nightly log, daily.log."],
  archive: ["The backup itself could not be written. The older backups are still there.", "The Mac's disk is probably full: make some room on it."],
  records: [`Some of ${NAME}'s own records could not be read, so they are missing from the backup. Nobody can make them again. Everything else is in it.`,
    "The nightly log on the Mac, daily.log, names them. In Terminal on the Mac, in the project's folder, run the line that stands there after the word Fix, once for each of them."],
  database: ["The copy of the database was not made."],
  prices_held: [`The data vendor changed many past prices at once, so ${NAME} waits for a person to look before it uses them.`],
};

export function macNotes(detail: unknown): MacNote[] {
  const m = obj(obj(detail)?.mac), out: MacNote[] = [];
  if (!m) return out;
  const off = words(m.alarms_off), names = Object.keys(CHECK).filter((k) => off.includes(k)).map((k) => CHECK[k]), all = names.length === 3;
  if (names.length) out.push({ key: "mac-alarms", title: all ? "The Mac's alarms are off" : "Some of the Mac's alarms are off", sub: all ? "You are not told when something fails there" : `Not covered: ${names.join(", ")}`,
    head: "Alarms from the Mac",
    text: [all ? `If ${NAME} cannot start, the disk fills up or the nightly job fails, no message reaches you. Only this page shows it.` : `No message reaches you when these fail: ${names.join(", ")}. Only this page shows it.`,
      "Trading and its limits do not depend on these alarms."],
    steps: ["Make a free account at healthchecks.io, add one check and copy its ping address.",
      "On the Mac, open the file .env in the secrets folder (under Projects in your home folder) and add a line: HEALTHCHECKS_PING_URL= followed by the address.",
      "Outside market hours, restart: ./scripts/service.sh restart in Terminal on the Mac, in the project's folder."] });
  const d = obj(m.daily), failed = words(d?.failed), at = typeof d?.at === "string" && Number.isFinite(Date.parse(d.at)) ? d.at : null;
  if (at && failed.length) {
    const why = words(d?.why).flatMap((w) => (Object.hasOwn(WHY, w) ? [WHY[w]] : []));
    const names = failed.map((f) => (Object.hasOwn(STEP, f) ? STEP[f] : f.replace(/_/g, " ")));
    out.push({ key: "mac-daily", title: "The Mac's nightly job failed", sub: `${names.join(", ")} · ${day(at)}`, head: "Nightly job",
      text: [`Not done: ${names.join(", ")}. Last run: ${day(at)}, ${timeBoth(at)}.`, ...why.map(([t]) => t), ...(why.length ? [] : ["The reason is in daily.log on the Mac."])],
      steps: why.flatMap(([, s]) => (s ? [s] : [])) });
  }
  return out;
}
