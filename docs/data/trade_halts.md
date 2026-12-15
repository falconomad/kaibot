# Trading halts: Nasdaq Trader's trade-halt RSS feed (#1201)

Source `nasdaq_trader_halts` in `config/sources.yaml`; reader `src/kaibot/ingest/trade_halts.py`.

## Why

The pre-send quote gate (`PreSendGate.check(halted=...)`) had no halt flag. Alpaca's free IEX snapshot and quote carry
no trading status (lane engine4's check on #1201, 15 Dec 2026), so a halt was seen only as a quote older than 300 s.
Product chose Nasdaq Trader's public trade-halt feed (15 Dec 2026).

## The feed

- URL: `https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts` (Nasdaq's page lists it as
  `http://www.nasdaqtrader.com/rss.aspx?feed=tradehalts`; we use HTTPS).
- Nasdaq's page (https://nasdaqtrader.com/Trader.aspx?id=TradeHaltRSS) calls it a "free service" with the same
  trade halt and trade pause information as its Trading Halts page, for Nasdaq-listed and other exchange-listed
  securities. No key.
- Rate: "Data is updated, each trading day once a minute. Please **do not** query the data more than once a minute."
- Fields (https://nasdaqtrader.com/Trader.aspx?id=TradeHaltCodes, "Data Fields & Definitions"): Halt Date, Halt Time,
  Issue Symbol, Issue Name, Mkt, Reason Code, Pause Threshold Price, (Resumption) Date, Resumption Quote Time,
  Resumption Trade Time. "All trade halt and resumption times will be posted in HH:MM:SS format." The page states no
  time zone; we read the times as US/Eastern (Nasdaq's own clock; the 14 Dec 2026 feed's LULD pauses sit inside
  09:30-16:00 only on that reading).
- RSS 2.0, namespace `ndaq` = `http://www.nasdaqtrader.com/`; per item `ndaq:HaltDate` (MM/DD/YYYY),
  `ndaq:HaltTime`, `ndaq:IssueSymbol`, `ndaq:IssueName`, `ndaq:Market`, `ndaq:ReasonCode`,
  `ndaq:PauseThresholdPrice`, `ndaq:ResumptionDate`, `ndaq:ResumptionQuoteTime`, `ndaq:ResumptionTradeTime`;
  channel `pubDate` (rewritten each minute) and `ndaq:numItems`. Empty fields are empty elements.
  Checked through Nasdaq's pages on 15 Dec 2026; the build sandbox cannot reach the host directly, so the
  fixtures in `tests/fixtures/trade_halts/` were written to that structure, and the first run on the Mac confirms it.

## Terms of use (Nasdaq's own wording)

From "Trade Halt RSS Feed Terms and Conditions"
(https://nasdaqtrader.com/content/administrationsupport/agreementstrading/THRSSFeedTermsCond.pdf), as read on
15 Dec 2026:

- The terms apply to "all subscribers" to the Feed; using the Feed accepts them.
- "Subscribers are prohibited from editing, modifying, misrepresenting" the Feed.
- "access to and use of the Feed is subject to all applicable international, federal, state and local laws".
- "The Feed is owned, except as otherwise expressly stated, by NASDAQ OMX."
- "All Content is believed by NASDAQ OMX to be accurate and reliable." / "ALL CONTENT IS PROVIDED "AS IS" WITHOUT
  WARRANTY OF ANY KIND." / "NASDAQ OMX is not responsible for any errors or omissions in any of the Content."
  Its liability clause names "UNAVAILABILITY, DELAY, INACCURACY, ERROR OR OMISSION".
- "NASDAQ OMX reserves the right to revise these Terms and Conditions at any time"; New York law governs.

The terms say nothing about commercial use, redistribution beyond the editing ban, automated access or
attribution. So: `engine: yes` (we read the feed unmodified, as a yes/no flag), nothing stored, and `others: ask`
(showing halt rows to a second user is not reviewed).

## How Kaibot uses it

- At most one request every 60 s (budget `min_seconds_between_requests: 60`), only from 09:25 ET to 5 minutes after
  the close of an NYSE session; never outside that window. User-Agent `kaibo/1.0 (paper-trading trade-halt check; at
  most one request a minute)`. One attempt, 5 s timeout, never waits for the budget: the next pass asks again.
- A symbol is halted now when a row has no resumption trade time yet, or one later than now. A row whose resumption
  cannot be read counts as halted.
- Unknown (never "none halted") when the feed cannot be fetched, is not this RSS, its `pubDate` is missing or more
  than 5 minutes old, its item count disagrees with `ndaq:numItems`, or an item has no readable symbol. Unknown
  means the engine keeps its earlier behaviour.
- This is an official exchange source; the live path still never reads X, Reddit or Yahoo.
