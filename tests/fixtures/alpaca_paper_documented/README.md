# Alpaca paper answers as Alpaca documents them (audit 6, T-5, #1686)

**These are not recordings.** QA-Ops may not call Alpaca. Each file here was written field by field from Alpaca's
API reference, read on 17 Dec 2026:

- orders: the `Order` schema and status list of `POST /v2/orders` / `GET /v2/orders`
  (https://docs.alpaca.markets/us/reference/postorder.md, https://docs.alpaca.markets/us/reference/getallorders-1.md)
- activities: `TradeActivity` (FILL: `cum_qty`, `leaves_qty`, `type` fill / partial_fill) and `NonTradeActivity`
  (DIV, DIVNRA: `net_amount`, `qty`, `per_share_amount`) (https://docs.alpaca.markets/us/docs/account-activities.md)
- account: the `Account` schema of `GET /v2/account` (https://docs.alpaca.markets/us/reference/getaccount-1.md);
  `shorting_enabled` is `false` here (the docs' example has `true`), as the engine needs it
- positions: the `Position` schema of `GET /v2/positions` (https://docs.alpaca.markets/us/reference/getallopenpositions.md)

Values (ids, prices, times) are made up in the documented types: numbers as decimal strings, times ISO-8601 with `Z`,
ids as UUIDs, an activity id as `<time>::<uuid>`. `{coid}` is filled in by the test with the engine's client order id.
`session_partial_then_fill.json` is one buy's day as the venue would answer it, step by step (which order view and
which FILL rows each read returns); it is not a journal export.

Wanted from the owner's Mac (Product): real answers recorded from the paper account (sanitised: no keys, no account
number) into a sibling folder, and the journals of 4, 5 and 12 Dec exported with
`scripts/replay_session.py export` into `tests/replay/sessions/` (docs/ops/replay.md). The test
`tests/contract/test_alpaca_documented_payloads_t6_5.py` is written to run over such a folder as well.
