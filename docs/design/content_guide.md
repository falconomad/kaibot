# kaibo content guide: the word list and the rules for words, numbers and times

Issue #1327 (UI-09, audit 5). Status: **Proposal, waits for the owner's approval through Product.** Nothing in the app
changes until it is approved; then one Frontend story applies it to labels (no layout change).

Sources: audit 5 report sections 5.14 and 7.3 (`audit5/kaibot-ui-design-audit.md`, workspace), the screenshots in
`audit5/shots/`, the tone line in [`mobile_first_v4.md`](mobile_first_v4.md) ("short, plain, never promising a
result") and the page "How kaibo decides" (`apps/web/src/pages/HowItDecides.tsx`), which is the model for the tone.

**Not in this guide:** the names of pages in the navigation (Report, Go / no-go, Engine, Strategy, Run & settings).
They change with the page map (#1322, `page_map_v5.md`). Inside running text the replacements below apply already.

## 1. Who reads this

The owner reads kaibo on a phone, in Berlin, usually after the US close. She is not an engineer. Every word on screen
has to make sense to someone who has never opened the code, the decisions or the research notes.

Three rules come before every other one:

1. **Say what it means for her, not how the machine does it.** "kaibo will not buy at the next weekly orders", not
   "entries paused".
2. **One word for one thing, on every page.** If two pages use two words, she will assume two things.
3. **Say when things are fine.** The app is fluent in what is wrong and silent when all is well. A status line always
   has a state, including "All good".

## 2. The word list

Read the table as: when the left column would appear on screen, write the middle column. The right column says where
the old word or a code may still appear. "Technical details" means the closed fold on the Safety (today: Engine) page
and nothing else.

### 2.1 The money, the run, the rule

| On screen today | Write instead | Old word or code still allowed in |
|---|---|---|
| Book: equity, equity, Multi-day book, the book, account value | **pot** (the paper pot on Home's first line: "Paper pot") | Technical details |
| run (for the money) | **pot**; "run" only for the period from start to end ("this run started on 16 Nov"), and mainly on Settings › Runs | Settings |
| trend_momentum, `trend_momentum:` | **Trend momentum** (the rule's plain name) | Technical details |
| strategy (for the live rule) | **rule** ("the rule kaibo follows") | never |
| the day rules, intraday, dip rule (in live text) | "the retired day rules" (one closed row, only where they are listed) | the retired pages, while they exist |
| Experiment · ten-year test being re-run · paper only | keep the words; **say it once per page** in full, never once per row | n/a |
| retires at 27%, run drawdown end, retire_drawdown | "kaibo ends this rule if the pot falls 27% below its peak" (short form in tight places: "ends at 27% below peak") | Technical details |
| drawdown, Run drawdown 2.2 / 12.0% | "**below peak**": "3.2% below its peak" | Technical details |
| exposure, gross, max exposure | "**invested**": "89% of the pot is invested"; a limit: "up to 100% of the pot in stocks" | Technical details |
| max_name_pct, largest position, Size, of the pot | "**share of the pot**"; a limit: "no stock above 20% of the pot" | never |
| sector cap | "no sector above 40% of the pot" | never |
| Sector XLP (a fund ticker) | the sector's name: "Consumer staples" | never |
| sh, 9 sh | **shares**: "9 shares", "1 share" | never |

### 2.2 Testing and evidence

| On screen today | Write instead | Old word still allowed in |
|---|---|---|
| Go / no-go (in text) | "is it good enough for real money" | page name until #1322 |
| the bar | "**the pass mark**" | never |
| cleared the bar | "**passed**" | never |
| Provisional: can only kill | "Too early to pass. It can only fail." | never |
| Keep collecting. | "Still collecting: not enough weeks to judge yet." (a fact, not an order to the owner) | never |
| Gate B, gate | "**the ten-year test**" | Technical details |
| trial, trials | "**idea tested**", "a test": "1 of 14 ideas tested" | never |
| pre-registration, prereg | "**the written test plan**" | link targets only |
| multiple-testing correction, DSR | "every test raises the pass mark" | never |
| hold-out, out of sample, OOS | "**kept unseen**" | never |
| sleeve test / book test | "on its own" / "together with the other rules" | never |
| Engine v3 rules, Engine v3 | "the rules tested" / "kaibo" | Technical details |
| test phase | drop it; the experiment row says what is true | never |
| M0 replay, from M3 on, milestone codes | drop them | never |
| Chapters, chapter, segment, version N | "**since your last change**" | never |
| SPY noise band | "the normal ups and downs of SPY" | never |
| SPY, same start | keep "SPY" (the owner knows it), and say what is compared: "the same amount in SPY" | n/a |

### 2.3 Safety and the machine

| On screen today | Write instead | Old word still allowed in |
|---|---|---|
| Engine (as a thing, in text) | "**kaibo**": "kaibo is running" | page name until #1322 |
| Engine offline, Off | "kaibo is not running" (and while the first answer loads: "Checking…", never "Off") | never |
| Watchdog · waiting | "**Backup guard** · watching" | Technical details |
| Safety net · Armed | "**Last-resort stop** · ready" | Technical details |
| Dead-man check | "last-resort check" | Technical details |
| Pre-open reviewer · observer | "**News check** (watching only)" | Technical details |
| Agent room, room, Room vs rules-only | "**news check**"; the comparison: "with the news check / without it" | Technical details |
| LLM budget · Room on | "**AI cost** this month" | Technical details |
| broker vs shadow | "the broker's price vs kaibo's stricter estimate" | Technical details |
| shadow rules | "rules watched, not traded" | Technical details |
| setups | drop it | never |
| fingerprint, code sha, `news_triage`, `market_closed`, any snake_case word | never on screen | Technical details only |
| Today's scan | "**Next decision**: Tue 15 Dec after the close" (the weekly rule has a decision day, not a daily scan) | never |
| Books: match the broker | "**kaibo's records match the broker**" | n/a |
| reconcile, reconciled | "check against the broker" | Technical details |
| halt, halted (as a noun on its own) | keep "halted", always with the reason and what it means: "Halted: the pot fell 27% below its peak. kaibo sells nothing and buys nothing until you act." | n/a |
| Holding (the normal state on the trading line) | "**Running**"; "Holding" only when kaibo holds and may not buy (a market filter, a reason not reported) | n/a |
| 52.4 bp a session (basis points) | "**0.52% a day**" | Technical details |
| at the broker (an order sent for the close) | "**waiting for the close**" | n/a |
| a ticket number, "(#1349)" | drop it | never |
| paper keys in Vault, data on Supabase, a file path (docs/ops/...), the Mac's host name | drop it; the host name stays in the sheet as "Computer" | Technical details |
| v2 (a chart marker for a settings change) | "**Changed**" | never |

### 2.4 Controls

| On screen today | Write instead | Old word still allowed in |
|---|---|---|
| Flatten and stop, Flatten | "**Sell everything and end the run**" | Technical details (the command name) |
| Pause entries / Resume entries | "**Pause buying**" / "**Resume buying**" | never |
| New run (as a way in) | "**Start over…**" (and it lives only under Settings › Runs) | never |
| Start paper run (when a run is active) | "Sell 24 stocks and start the new run" (it names the count) | n/a |
| Boldness, Careful, Max for Balanced | drop with the retired pages | the retired pages |
| Steady / Balanced / Hunter | keep the three names, **always followed by what they mean** the first time on a page: "Hunter: up to 100% of the pot in stocks, ends at 27% below peak" | n/a |
| Day vs stop, worst allowed day, daily stop | drop: no daily stop applies to the rule that trades | the retired pages |
| trades/mo, max a trade | drop with the retired pages | the retired pages |
| Review & apply, Apply at next open | keep the pattern (verb, object, when); only where a change does something | n/a |

### 2.5 The name

The app is **kaibo**, lowercase, everywhere on screen, including the start of a sentence ("kaibo will sell…").
"Kaibot" is the repository and the documents; it never appears in the app.

## 3. Numbers

| What | Rule | Right | Wrong |
|---|---|---|---|
| Money in text, rows and figures | dollar sign, thousands comma, **two decimals** | $10,177.20 | $10,177.2 · $10177.20 |
| Money on a chart axis | no decimals; `k` from 10,000 up | $88k · $9,500 | $88,000.00 |
| Money in a sentence that estimates | "about" and whole dollars | about $83,007 | ≈ $83,006.97 |
| A change in money | sign and arrow, never colour alone | ▲ +$67.10 · ▼ −$478.97 | −478.97 in red only |
| Per cent | **one decimal, always a sign** when it is a change; no sign when it is a share | ▼ −1.9% · 89% invested | −1.93% · 2.2 / 12.0% |
| Per cent that is small | keep one decimal; under 0.05 write "0.0%" | 0.0% | 0.000% |
| A value against its limit | words, not a slash | 3.2% below peak (ends at 27%) | 3.2 / 27.0% |
| Minus | the true minus sign (−), not a hyphen | −$17.40 | -$17.40 |
| Shares | spelled out, singular for one | 1 share · 140 shares | 1 shares · 140 sh |
| Counts | figures from 10 up, words for one to nine in running text; figures always in tables and rows | two sold, 24 stocks | 2 sold (in a sentence) |
| Ranks | "rank 10 of 500" with the date it was ranked | rank 10 of 500 on Tue 8 Dec | Ranked 10 of 268 |
| Zero | say the fact | no sales this week | $0.00 |
| Unknown | an em dash in a table cell, words in a sentence | — · not known yet | null · NaN · 0 |

Numbers use tabular figures (already the case: Outfit with `tnum`).

## 4. Dates and times

**One date form:** weekday, day, month: **Fri 11 Dec**. Add the year only when it is not the current year:
**Fri 11 Dec 2026** seen in 2027. No commas, no slashes, no capitals: never "Dec 11, 2026", "18/12/2026", "SAT, DEC 12".

**Ranges:** "7–11 Dec", "30 Nov–4 Dec" (en dash, no spaces).

**Clock times:** 24-hour, **the owner's time first, US market time in brackets**: **21:50 (15:50 ET)**. "Your time"
is the phone's time zone, never "CET" written in (the owner travels; the phone knows). When only one time fits (a
table cell, a chart tooltip), use the owner's time and put "your time" in the column header.

**Relative time:** only for what happened in the last hour: "2 min ago". After an hour, the clock time. After
midnight, the date and the clock time. Never "7 s ago" (it changes while she reads).

**Market words:** "the open" and "the close" are fine; always give the day when it is not today: "at Monday's open,
15:30 (09:30 ET)". "Now" is used only when it is true: when the market is closed, an order goes out "at the next
open", with the day and time.

**Owner's option (see "For the owner"):** today the app shows US time first ("15:50 ET (21:50 your time)"). This
guide recommends her time first.

## 5. Button labels

1. **Verb + object (+ when).** "Change to Balanced from Mon 14 Dec", "Download fills (CSV)", "Try again". The model
   already in the app: "Apply at next open".
2. **A destructive button names what it destroys, with the count.** "Sell all 24 and end the run", "Sell 24 stocks and
   start the new run". Red edge and red label (destructive style), never blue.
3. **The confirm button never repeats the trigger's label.** Trigger: "Sell everything and end the run…" (with the
   ellipsis, because a sheet follows). Confirm: "Sell all 24 and end the run".
4. **The safe choice says what stays.** "Keep running", "Keep my run", "Keep as draft". Not "Cancel" when something
   is at stake; "Cancel" is fine for a sheet that changes nothing.
5. **An ellipsis means a second step follows.** "Start over…" opens a sheet; "Start over" would act.
6. **While working, the label says what is happening:** "Sending…", "Saving…". No spinner (design system).
7. **Disabled buttons say why, in words, next to them:** "Enter your e-mail to get a link."
8. **No "OK", "Submit", "Yes", "No", "Proceed".**
9. Sentence case: "Pause buying", not "Pause Buying".

## 6. Status sentences

A status line answers three things in this order: **the state · what happens next · when.** It is one sentence of at
most about twelve words; the details sit one tap away.

| State | Sentence |
|---|---|
| Everything fine, market closed | **All good.** kaibo is running. Next: weekly orders Wed 16 Dec, 21:50 (15:50 ET). |
| Everything fine, market open | **All good.** kaibo is running and watching prices. |
| Loading (no answer yet) | **Checking…** (neutral grey, no dot colour, never "Off") |
| kaibo not running, market closed | **kaibo is not running.** Nothing is due until Wed 16 Dec. |
| kaibo not running, market open | **kaibo is not running.** It cannot send orders until it is back. |
| Halted | **Halted:** \<the reason in words\>. kaibo sells nothing and buys nothing until you act. |
| Buying paused | **Buying paused** since 15:41. kaibo still sells. Next weekly orders: Wed 16 Dec. |
| Sent, waiting | **Sent at 15:41.** Waiting for kaibo to pick it up (usually under a minute). |
| Applied | **Done at 15:41.** \<what changed\>. |
| A notice to read | **2 notices.** (a row, opens the list) |

Rules:

- The chip in the header uses the first words only: "All good · market closed", "Checking…", "Not running",
  "Halted". Never "Holding · Closed" (it reads as "holding is closed").
- The state word comes first and is the one in bold or colour. Colour is never the only cue: the words carry it.
- Do not explain the machine in a status sentence. "Waiting for the engine's next 5-minute check" becomes "Waiting
  for kaibo to pick it up".

## 7. Empty, loading and error text

- **Empty:** say what will appear and when. "No sales this week. The next weekly orders are on Wed 16 Dec." Never
  just "No data".
- **Loading:** skeletons, no text, except the header chip's "Checking…".
- **Error:** what could not load, in plain words; that kaibo keeps trading; "Try again". The server's message goes
  behind "Details", in small type. A slow answer is "kaibo's database is slow to answer", not "Can't reach kaibo's
  database".

## 8. Where codes may appear

- **Technical details** on the Safety (today: Engine) page: codes, process names, fingerprints, commands, raw states.
- **Nowhere else**, including `title` attributes and screen-reader labels: a screen reader reads them aloud.
- A code needed for a support question ("the order id") is shown with its plain label first: "Order reference:
  …".

## 9. A short glossary (for the Help page)

These are the words that stay, with the sentence that explains each. Help (in More on phones, and in the desktop
navigation after #1322) shows this list.

| Word | Meaning |
|---|---|
| **Paper** | Simulated money. No real money is ever used. |
| **Pot** | The paper money kaibo manages: stocks plus cash. |
| **Rule** | The written recipe kaibo follows to pick, keep and sell stocks. Today: Trend momentum. |
| **Experiment** | The rule failed its ten-year test and runs on paper only, to check that live trading matches the test. |
| **Level** | How much room kaibo has: Steady, Balanced or Hunter. It sets how much of the pot may be in stocks and how far the pot may fall before kaibo ends the rule. |
| **Below peak** | How far the pot is under its highest value so far. |
| **The same amount in SPY** | What the pot would show if the money kaibo invested had been in the S&P 500 fund instead. |
| **Weekly orders** | Once a week kaibo decides after Tuesday's close and sends its orders on Wednesday near the close. |
| **The ten-year test** | The rule replayed on ten years of prices, after costs, against the same amount in SPY. |
| **Pass mark** | How much better than SPY a rule must be so that luck cannot explain it. Every idea tested raises it. |
| **Halted** | kaibo has stopped buying and selling because a limit was reached or something failed. |

## 10. How Frontend checks it

- A test in `apps/web` (like `m9copy.test.tsx`) renders the main pages with the test kit and fails when a word from
  the "never" rows of section 2 appears in page text outside the Technical details fold. The list of banned words
  lives in one file (`lib/words.ts` proposed) so the test and this guide can be compared.
- The number and date rules are one set of helpers in `lib/fmt.ts` (#1328, UI-10, covers the daily note's "$10,177.2"
  and the two date forms); every page uses them.
- Strings built in the engine (the daily note, `src/kaibot/agents/daily_note.py`) are a Backend hand-off named in
  #1328.

## For the owner

**What changes for you:** the app stops using our project words. You will read "pot" everywhere (never "book" or
"equity"), "Sell everything and end the run" instead of "Flatten", "Pause buying" instead of "Pause entries", "the
pass mark" instead of "the bar", and a line that says "All good" when nothing is wrong. Dates look the same on every
page ("Fri 11 Dec"), money always has two decimals, and codes like `trend_momentum` disappear.

**Two choices for you:**

1. **Which time comes first.**
   - A. Your time first: "21:50 (15:50 ET)". *(recommended: you read it in Berlin)*
   - B. US market time first, as today: "15:50 ET (21:50 your time)".
   - C. Your time only, with "ET" only on the Safety page.
2. **The word for the money.**
   - A. "Pot", as on Home today. *(recommended: short, friendly, already on the first screen)*
   - B. "Portfolio" (the word other apps use).
   - C. "Account value".

**My recommendation:** 1A and 2A, and approve the rest of the list as written. Page names (Report, Engine, Strategy)
are decided separately with the page map.
