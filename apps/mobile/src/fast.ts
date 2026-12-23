// Two things a browser does at once and a phone does not, made cheap before any other module runs (app/_layout.tsx
// imports this first). Nothing else changes: the same words, the same stored values.
//
// 1. Dates and numbers. In Hermes a new Intl formatter costs far more than using one, and the shared modules make one for
//    every date they write. Here the same locale and options give the same formatter again. One without a time zone of its
//    own is made anew: it follows the phone's, which can change under way. toLocaleString("en-US") is the same formatter.
// 2. localStorage. On a phone every read is a question to a database on the drawing thread, and each moving part reads
//    "Pause animations" each time it is drawn. The values are kept in memory; writes still go to the database at once.

/** The shared modules read a day as "2026-12-23" from the Canadian form, and some versions of these functions have written that
 *  as 12/23/2026. Here the day is put together from its parts, which no version changes. */
function isoDay<F extends object, O>(make: Make<F, O>, locale: unknown, options: O | undefined): F | null {
  const o = options as Intl.DateTimeFormatOptions | undefined;
  if (locale !== "en-CA" || !o?.timeZone || o.hour) return null;
  const f = new make("en-US", { timeZone: o.timeZone, year: "numeric", month: "2-digit", day: "2-digit" } as O) as unknown as Intl.DateTimeFormat;
  const format = (d?: Date | number) => { const p = Object.fromEntries(f.formatToParts(d).map((x) => [x.type, x.value])); return `${p.year}-${p.month.padStart(2, "0")}-${p.day.padStart(2, "0")}`; };
  return { format, formatToParts: (d?: Date | number) => f.formatToParts(d), resolvedOptions: () => f.resolvedOptions() } as unknown as F;
}

type Make<F, O> = new (locale?: string | string[], options?: O) => F;
export function keepFormatters<F extends object, O>(make: Make<F, O>, cacheable: (locale: unknown, options: O | undefined) => boolean): Make<F, O> {
  const kept = new Map<string, F>();
  const get = (locale?: string | string[], options?: O): F => {
    if (!cacheable(locale, options)) return new make(locale, options);
    const key = `${String(locale)}|${options ? JSON.stringify(options) : ""}`;
    let f = kept.get(key);
    if (!f) { f = isoDay(make, locale, options) ?? new make(locale, options); kept.set(key, f); }
    return f;
  };
  const Kept = function (locale?: string | string[], options?: O) { return get(locale, options); } as unknown as Make<F, O>;
  Kept.prototype = make.prototype;
  return Object.assign(Kept, { supportedLocalesOf: (make as unknown as { supportedLocalesOf: unknown }).supportedLocalesOf });
}

export function keepStorage(under: Storage): Storage {
  const kept = new Map<string, string | null>();
  return {
    getItem: (k) => { let v = kept.get(k); if (v === undefined) { v = under.getItem(k); kept.set(k, v); } return v; },
    // the database first: a write it refuses is thrown to the caller and never looks as if it were kept
    setItem: (k, v) => { under.setItem(k, String(v)); kept.set(k, String(v)); },
    removeItem: (k) => { under.removeItem(k); kept.set(k, null); },
    clear: () => { under.clear(); kept.clear(); },
    key: (i) => under.key(i),
    get length() { return under.length; },
  };
}

let done = false;
export function makeFast(g: { Intl: typeof Intl; localStorage?: Storage } = globalThis) {
  if (done) return;
  done = true;
  g.Intl.DateTimeFormat = keepFormatters(g.Intl.DateTimeFormat as never, (l, o: Intl.DateTimeFormatOptions | undefined) => typeof l === "string" && !!o?.timeZone) as never;
  g.Intl.NumberFormat = keepFormatters(g.Intl.NumberFormat as never, (l) => typeof l === "string") as never;
  const plain = Number.prototype.toLocaleString;
  // eslint-disable-next-line no-extend-native -- the shared modules call it; same result, one formatter
  Number.prototype.toLocaleString = function (this: number, l?: string | string[], o?: Intl.NumberFormatOptions) { return typeof l === "string" ? new g.Intl.NumberFormat(l, o).format(this) : plain.call(this, l, o); } as never;
  if (g.localStorage) Object.defineProperty(g, "localStorage", { configurable: true, value: keepStorage(g.localStorage) });
}
