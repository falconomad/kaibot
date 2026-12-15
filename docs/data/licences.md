# Source licences and display rules (#1239, audit 4 D4-5)

Every source in `config/sources.yaml` carries one `licence:` line (`tests/unit/test_source_licences_1239.py` fails on
a source without one):

- `terms`: the licence or terms the source is used under, in one line;
- `engine`: may the engine's decision path read it (yes/no);
- `owner`: may the owner's own dashboard show it (yes/no);
- `others`: may a second user see it: `no` (owner only), `ask` (terms not reviewed for display to others: ask the
  vendor or a lawyer first) or `yes` (public data, with attribution where the terms ask for it);
- `store`: where its data may be kept.

The terms are summarised from the vendors' published plans as the team knows them (12 Dec 2026); they were not re-read
for this page. Before any second user, each `no` and `ask` below is checked against the vendor's current terms.

## Rules for a second user (none today)

1. Nothing whose `others` is `no` is shown to anyone but the owner: Alpaca market data (prices, bars, quotes,
   real-time SIP in `apps/web/api/extended.ts`), Benzinga headlines through Alpaca (`kaibot.headline`), Alpha
   Vantage and Finnhub rows (`kaibot.earnings_calendar`, by its `source` column), and every free-plan source.
2. Rows already stored stay where they are: nothing is deleted for this. A second user's view filters by source.
3. Real-time consolidated prices for anyone but the subscriber need exchange agreements and a per-user
   professional / non-professional declaration; delayed prices shown to others still need the vendor's permission.
4. S&P 500 membership and GICS sectors are the index provider's property: fine inside the engine; showing "S&P 500
   member" or a GICS sector to other users is a licensing question (`ask`).
5. The web layer reads the `others` flag per source before it shows a row to anyone but the owner (team:frontend;
   today the dashboard has one user, the owner, so nothing changes yet).

## The sources

| source | terms | engine | owner | others | store |
|---|---|---|---|---|---|
| `alpaca` | Alpaca market data agreement (subscriber's own use; SIP history only when at least 15 min old; no redistribution) | yes | yes | no | own stores only |
| `alpaca_trading` | Alpaca brokerage (paper account): the account holder's own data | yes | yes | no | own database |
| `alpaca_daily_bars` | Alpaca market data agreement (subscriber's own use; SIP history only when at least 15 min old; no redistribution) | yes | yes | no | data/daily on the owner's machine |
| `alpaca_minute_pit` | Alpaca market data agreement (subscriber's own use; SIP history only when at least 15 min old; no redistribution) | no | yes | no | data/bars_1550, research only |
| `alpaca_corporate_actions` | Alpaca market data agreement (subscriber's own use; SIP history only when at least 15 min old; no redistribution) | yes | yes | no | data/daily |
| `alpaca_assets` | Alpaca trading API asset list: account holder's own use | no | yes | no | data/alt/listings |
| `alpaca_first_bar` | Alpaca market data agreement (subscriber's own use; SIP history only when at least 15 min old; no redistribution) | no | yes | no | data/listings |
| `finnhub` | Finnhub free plan: personal, non-commercial use; no redistribution | no | yes | no | none |
| `massive` | Massive (Polygon) free plan: personal, non-commercial use; no redistribution | no | no | no | report numbers only |
| `tiingo` | Tiingo free plan: personal use; no redistribution | no | yes | no | none |
| `databento` | Databento historical licence: internal use of the licensee; no redistribution | no | yes | no | data/databento |
| `allinvestview_logo_search` | AllInvestView public endpoint: terms not published; logo domains only | no | yes | ask | symbol to domain map |
| `ishares_holdings` | BlackRock iShares website terms: information use; no redistribution | no | no | no | the day's file and a report |
| `yfinance` | Yahoo terms of service: personal use; unofficial access | no | no | no | offline research files only |
| `sec_edgar` | SEC EDGAR: US government public data; fair-access rules | yes | yes | yes | any |
| `sec_earnings_8k` | SEC EDGAR: US government public data; fair-access rules | no | yes | yes | any |
| `sec_filings_8k` | SEC EDGAR: US government public data; fair-access rules | no | yes | yes | any |
| `finnhub_earnings_calendar` | Finnhub free plan: personal, non-commercial use; no redistribution | no | yes | no | data/earnings; Supabase rows with source finnhub |
| `alphavantage` | Alpha Vantage free key: personal, non-commercial use; no redistribution | no | yes | no | data/earnings; Supabase rows with source alphavantage |
| `sec_spinoff_8k` | SEC EDGAR: US government public data; fair-access rules | no | yes | yes | any |
| `sec_headline_8k` | SEC EDGAR: US government public data; fair-access rules | no | yes | yes | any |
| `sec_companyfacts` | SEC EDGAR: US government public data; fair-access rules | no | yes | yes | any |
| `sec_edgar_atom` | SEC EDGAR: US government public data; fair-access rules | yes | yes | yes | any |
| `sec_listings` | SEC EDGAR: US government public data; fair-access rules | no | yes | yes | any |
| `nasdaq_trader` | Nasdaq Trader symbol directory: public files; Nasdaq's terms not reviewed for display | no | yes | ask | data/alt/listings |
| `nasdaq_trader_halts` | Nasdaq Trader Trade Halt RSS Feed terms and conditions: free service, used as published, no editing or modifying; provided as is (docs/data/trade_halts.md) | yes | yes | ask | none (read in memory each pass) |
| `fred` | FRED terms: series by their owners' terms (many public domain, some copyrighted) | yes | yes | ask | own stores |
| `fred_vixcls` | VIX is Cboe's index (through FRED): Cboe's terms for display | yes | yes | ask | own stores |
| `fred_dtb3` | FRED DTB3: Federal Reserve H.15, public domain | no | yes | yes | any |
| `gdelt_pacing` | GDELT open data: free use with attribution | yes | yes | yes | any, with attribution |
| `alpaca_news_ws` | Benzinga news through Alpaca: subscriber's own use; no redistribution | yes | yes | no | kaibot.headline (owner only) |
| `alpaca_news_rest` | Benzinga news through Alpaca: subscriber's own use; no redistribution | yes | yes | no | kaibot.headline (owner only) |
| `finnhub_news` | Finnhub free plan: personal, non-commercial use; no redistribution | no | yes | no | none |
| `pr_newswire_rss` | PR Newswire RSS: headline and link for personal reading; publisher's terms | yes | yes | ask | headline and link |
| `globenewswire_rss` | GlobeNewswire RSS: headline and link for personal reading; publisher's terms | yes | yes | ask | headline and link |
| `gdelt_doc` | GDELT open data: free use with attribution | yes | yes | yes | any, with attribution |
| `finbert_local` | FinBERT model weights: licence noted as non-commercial here; review before live or a second user | yes | yes | ask | scores only |
| `claude` | Anthropic commercial terms (API): outputs usable by the customer | yes | yes | yes | own database |
