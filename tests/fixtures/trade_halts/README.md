Trade-halt RSS samples for tests/unit/test_trade_halts_1201.py (#1201). The build sandbox cannot reach
www.nasdaqtrader.com, so `tradehalts.xml` was written to the structure and values of the live feed as read
through Nasdaq's page on 14-15 Dec 2026 (the first three rows are real rows of 14 Dec 2026); the still-halted,
future-resumption and class-share rows were added for the tests. `numitems_mismatch.xml` is a cut-short copy,
`stale.xml` has an old pubDate, `error_page.html` is what a proxy or outage page looks like.
