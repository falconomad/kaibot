// Audit 4, area W polish (#1267, W4-14): a missing session is said on the chart; an HTML error page in an engine
// reason is shown as words; offline, the browser's "TypeError: Failed to fetch" is not printed.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { PotChart } from "./components/PotChart";
import { ErrorState } from "./components/States";
import { engineWords } from "./lib/enginewords";
import { isTradingDay, missingNote, missingSessions, nyseHolidays } from "./lib/sessions";
import type { Curve } from "./lib/model";

describe("trading days and the missing ones", () => {
  it("the NYSE's 2026 holidays", () => {
    expect([...nyseHolidays(2026)].sort()).toEqual(["2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
      "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25"]);
    expect(nyseHolidays(2022).has("2021-12-31")).toBe(false); // New Year's Day 2022 on a Saturday: not moved
  });
  it("2 Dec 2026 (a Wednesday) missing between 1 and 3 Dec; weekends and Thanksgiving are not", () => {
    expect(missingSessions(["2026-12-01", "2026-12-03"])).toEqual(["2026-12-02"]);
    expect(missingSessions(["2026-11-25", "2026-11-27", "2026-11-30"])).toEqual([]);
    expect(isTradingDay("2026-12-05")).toBe(false);
    expect(missingNote(["2026-12-02"], (s) => s)).toBe("No close in the record for 2026-12-02: the line joins the days either side.");
    expect(missingNote([], (s) => s)).toBeNull();
  });
  it("the chart says so under the legend", () => {
    const data: Curve[] = ["2026-11-30", "2026-12-01", "2026-12-03", "2026-12-04"].map((s, i) => ({ session: s, pot: 100000 + i, spy: 100000 - i }));
    const html = renderToStaticMarkup(<PotChart data={data} start={100000} />);
    expect(html).toContain('data-note="missing-session"');
    expect(html.replace(/<[^>]+>/g, " ")).toMatch(/No close in the record for [^:]*(?:2 Dec|Dec[^:]*2)[^:]*: the line joins the days either side\./);
    const whole = renderToStaticMarkup(<PotChart data={data.filter((d) => d.session !== "2026-12-03").concat()} start={100000} />);
    expect(whole).toContain('data-note="missing-session"'); // 2 and 3 Dec now both missing
  });
});

describe("an engine reason that is an HTML page", () => {
  it("becomes its title, after the engine's own words", () => {
    const page = "alpaca: 401 <html><head><title>401 Authorization Required</title></head><body><center><h1>401 Authorization Required</h1></center><hr><center>nginx</center></body></html>";
    expect(engineWords(page)).toBe("alpaca: 401 Authorization Required");
    expect(engineWords("<html><body><h1>Bad &amp; gateway</h1><p>try later</p></body></html>")).toBe("Bad & gateway try later");
  });
  it("plain text is unchanged; long text is cut", () => {
    expect(engineWords("Repeated engine errors: entries halted")).toBe("Repeated engine errors: entries halted");
    expect(engineWords("x".repeat(400))).toHaveLength(300);
    expect(engineWords(null)).toBe("");
  });
});

describe("error states without a connection", () => {
  it("a failed fetch is not printed as the browser's words", () => {
    const html = renderToStaticMarkup(<ErrorState what="Positions" error={new TypeError("Failed to fetch")} />);
    expect(html).not.toContain("Failed to fetch");
    const other = renderToStaticMarkup(<ErrorState what="Positions" error={new Error("permission denied for function kb_book")} />);
    expect(other).toContain("permission denied for function kb_book");
  });
});
