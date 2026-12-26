# Read-only answers for Results, the Rule page and the stock chart (#1349, #1353, #1354)

Owner: backend-quant. Migrations 0070 (`kb_results`, `kb_level_limits`), 0071 (`kb_rule_card`) and 0072
(`kb_price_history`). Every function is owner-only (`kaibot.is_owner()`, else error 42501 "not authorised"),
`security definer`, empty `search_path`, STABLE, callable by `authenticated` only. Nothing here changes trading.
Until Product applies a migration the call fails with "function ... does not exist" (PostgREST 404 / PGRST202):
the page shows its "not available yet" state, never invented figures. Status: [migrations_pending.md](migrations_pending.md).

Conventions: money in dollars (numbers, 2 decimals), `*_ret` are fractions (0.012 = +1.2%), `*_pct` are percent,
dates are `YYYY-MM-DD` (ET sessions). Point in time: only sessions with a closed `ledger_day` row.

## `kb_results(p_run bigint, p_from date default null, p_to date default null)` (0070, #1349)

The range is the run's closed sessions between `p_from` and `p_to` (both optional, inclusive). The range starts from
the close before its first session (or the run's amount when it starts with the run). `null` for an unknown run.

```jsonc
{
  "run_id": 7, "from": "2026-11-16", "to": "2026-12-08", "sessions": 17,
  "so_far": true,                 // the range ends at the run's latest close and that is not a Friday
  "level": "aggressive",
  "limits": { /* one entry of kb_level_limits().levels, for the run's level */ },
  "total": {                      // null when the range has no closed session
    "start_equity": 100000, "end_equity": 98184.17, "pot_usd": -1815.83, "pot_ret": -0.018158,
    "spy_ret": -0.065, "same_spy_ret": -0.029, "same_spy_usd": -2900.0,
    "max_below_peak_pct": 3.2,    // deepest fall below the running peak since the run began (peak >= the pot), in the range
    "sold": 4, "bought": 27,      // orders (one per client order id, not per fill)
    "other_usd": 1.2              // pot change not explained by the stocks: cash interest, fees, cash for fractional shares
  },
  "weeks": [                      // newest first; Mon-Fri weeks with a closed session in the range
    { "week_of": "2026-12-07", "from": "2026-12-07", "to": "2026-12-08", "sessions": 2, "so_far": true,
      "start_equity": 100650.0, "end_equity": 98184.17, "end_equity_reported": 98180.0,
      "pot_usd": -2465.83, "pot_ret": -0.0245, "spy_ret": -0.031, "same_spy_ret": -0.028, "same_spy_usd": -2818.2,
      "max_below_peak_pct": 3.2, "sold": 2, "bought": 0,
      "sales": [ { "rule": "trend_momentum", "symbol": "BIIB", "session": "2026-12-09", "qty": 8, "avg_px": 301.11,
                   "avg_cost": 245.3, "pnl_usd": 446.69,
                   "closed": true,      // false: a partial sale (a resize down)
                   "reason": "big_move" } ],  // the sell code (decision's sell map, a stop, watchdog_close, ...) or null
      "buys": [ { "rule": "trend_momentum", "symbol": "HCA", "session": "2026-12-09", "qty": 3, "avg_px": 410.2 } ] }
  ],
  "stocks": [                     // every stock held or traded in the range, best contribution first
    { "symbol": "BIIB", "state": "sold",            // "open": still held at the range's last close
      "contribution_usd": 446.69, "contribution_pct": 22.8,   // % of (value at the start + bought in the range)
      "start_value": 1958.0, "end_value": 0, "bought_usd": 0, "sold_usd": 2408.88, "dividends": 0,
      "qty": 0, "realized_usd": 446.69, "open_gain_usd": null }
  ]
}
```

- `spy_ret`: `daily_result.spy_ret` compounded. `same_spy_ret`: each session's SPY return times the share invested at
  the close before (`ledger_day.gross`; 0 before the first close), compounded: the formula of `lib/book.mtmCurve`.
- `start_equity` / `end_equity`: `close_equity_venue` (as `kb_book.mtm.equity`); `end_equity_reported`: `close_equity`
  (as `kb_equity_series`, the chart's pot line).
- `contribution_usd` = value at the range's end + sales in the range − value at the start − buys in the range +
  dividends in the range. The contributions add up to `total.pot_usd − total.other_usd`.
- Sales are the `multi_day_fill` sells and the watchdog's sales booked to a sleeve (`watchdog_close_booked`); fees
  are not in the fill events (they land in `other_usd`). The sale's `pnl_usd` is against the average cost of the
  last close that held the shares (buy fees included), dividends excluded, as `kb_book_closed`.

## `kb_level_limits(p_run bigint default null)` (0070, #1349 H2, #1353 item 4)

The one source for Settings, the Rule page, the Change level sheet and the wizard: the multi-day book's limits per
level, as the live engine enforces them (a test compares them with `engine/daily_engine.rules_for` on
`config/profiles.yaml`). A frontend constant (`BOOK_LEVELS`, #1362) may stay as the fallback before 0070 is applied.

```jsonc
{
  "rule": "trend_momentum", "source": "config/profiles.yaml multi_day, as the engine enforces it",
  "levels": [   // always these three, in this order
    { "level": "conservative", "label": "Steady", "rule": "trend_momentum", "max_exposure_pct": 30,
      "max_name_pct": 10, "max_sector_pct": 40, "max_names": 30, "min_cash_pct": 1, "cash_reserve_pct": 3,
      "retire_drawdown_pct": 13 },
    { "level": "balanced", "label": "Balanced", ..., "max_exposure_pct": 60, "max_name_pct": 15, "retire_drawdown_pct": 21 },
    { "level": "aggressive", "label": "Hunter", ..., "max_exposure_pct": 100, "max_name_pct": 20, "retire_drawdown_pct": 27 }
  ],
  "run": null | {               // with p_run
    "run_id": 7, "level": "aggressive", "limits": { /* that level's entry */ },
    "next": null | { "level": "balanced", "from_session": "2026-12-14", "limits": { ... } }  // a change already sent
  }
}
```

`max_exposure_pct`: money in stocks (gross and overnight cap); `max_name_pct`: one stock; `retire_drawdown_pct`: the
end line below the pot's peak; `cash_reserve_pct`: what each decision's buys leave in cash (Amendment 3).

## `kb_rule_card(p_run bigint default null)` (0071, #1353)

```jsonc
{
  "rule": "trend_momentum", "name": "Trend momentum", "prereg": "docs/prereg/trend_momentum.md",
  "lines": [ { "key": "picks_from", "label": "Picks from", "text": "the S&P 500 stocks that cost at least $5 ..." },
             { "key": "looks_for", ... }, { "key": "holds", ... }, { "key": "decides", ... }, { "key": "stays_out_when", ... } ],
  "test": { "passed": false, "verdict": "did_not_pass", "decided": "2026-11-13", "rerun_same_result": "2026-11-27",
            "beat_same_spy_by_more_than_luck": false, "marks_failed": [2, 3, 4, 5],
            "reason": "Over ten years it made money, but after costs ...", "source": "docs/decisions/15_engine_v3.md section 11" },
  "experiment": { "paper_only": true, "ends_on": "2027-01-31", "why": "A paper experiment to check ..." },
  "ideas_tested": { "count": null, "configurations": null, "reason": "The trial registry has not been copied ... (0068, #1246)." }
              // after the copy: { "count": 14, "configurations": 1234, "as_of": "<timestamptz>", "reason": null }
  "level_change": { "applies_from": "the next session", "holdings": "<one sentence>", "end_line": "<one sentence>",
                    "levels": [ /* kb_level_limits().levels */ ] },
  "run": null | { "run_id": 7, "level": "aggressive", "limits": { ... } }
}
```

`ideas_tested.count`: distinct rules in `kaibot.trial_registry` (a neighbour `rule~x` counts as its rule);
`configurations`: the sum of `n_trials` (what the gate deflates by).

## `kb_price_history(p_symbol text, p_sessions int default 90)` (0072, #1354; 0076, #1375)

```jsonc
{
  "symbol": "XOM", "held": true,        // false (and no points) for a stock no run holds or held
  "sessions": 90, "from": "2026-08-10", "to": "2026-12-08",   // the last p_sessions closed ledger sessions (1 to 400)
  "points": [ { "session": "2026-11-18", "close": 151.2, "sma100": null } ],   // oldest first
  "complete": false, "adjusted": false, "source": "ledger_marks",
  "missing": "Closes before the buy and the 100-day average are not in the database yet (#1375): ..."
}
```

`null` for an empty or over-long symbol. Under 0072 the database holds a close only for the sessions a run held the
stock (the ledger's marks, raw prices of each day). **0076 (#1375)** adds `kaibot.daily_close`, written each night by
the data job (`scripts/fetch_daily_close.py`, from the daily store, up to its fetch-complete marker): the last 200
sessions of every stock any run holds or held, and SPY, split-adjusted as the rule sees them, with the 100-session
average. When the table has rows for the stock the answer has the same shape with `source: "daily_close"`,
`adjusted: true`, `sma100` filled (null before 100 closes), `from`/`to` the last `p_sessions` sessions of SPY's rows,
and `complete: true` when every one of them has a point (else `missing` says how many; the table keeps about 200
sessions). Without rows (before the first night) the answer is 0072's. Draw the line only through the points; mark the buy and sale sessions
from `kb_book` / `kb_book_closed`.

## `kb_tracking(p_run bigint, p_rule text default null)` (0078, #1363 / #1291)

Live against the same rule replayed in SimBroker, from the newest weekly tracking report loaded into
`kaibot.tracking_day` (`python -m kaibot.evaluation.tracking_load <report.json>`; 0079 holds the report of 4 Dec 2026).

```jsonc
{
  "run_id": 1283812969414991, "rule": "trend_momentum", "computed_at": "2026-12-04T00:00:00+00:00",
  "tolerance_bp": 10, "rolling_sessions": 20, "breach_sessions": 10,
  "verdict": "not_judged",            // no_data | not_judged | tracking | not_tracking (decision 15 stop rule 2)
  "reason": "3 of 20 sessions so far since the stock list changed.", "longest_breach": 0,
  "compared": 13, "newer_sessions": 5,  // closed ledger sessions after the report's last one
  "first": "2026-11-16", "last": "2026-12-04", "mean_abs_bp": 52.1,
  "sessions": [ { "session": "2026-12-01", "live_ret": -0.00117, "replay_ret": -0.00566, "diff_bp": 44.85,
                  "mad_bp": null, "segment": 2, "targets_match": false, "cause": null } ],   // oldest first
  "rolling_bp": [ { "session": "...", "mad_bp": 12.3 } ],    // only sessions with a rolling-20 value
  "segments": [ { "segment": 1, "universe": "the 288 plain keys (before #817)", "first": "2026-11-16", "last": "2026-11-30",
                  "compared": 10, "mean_abs_bp": 42.61, "cumulative_bp": -60.81, "live_ret": 0.00202, "replay_ret": 0.007918 } ]
}
```

`verdict: "no_data"` with empty lists when no report is loaded. A session with `live_ret: null` had no ledger row
before it (#1250) and is not compared. `cause` stays null until #1241 splits the gap.

## `kb_statement(p_run bigint, p_month date default null)` (0078, #1290)

The month of `p_month` (null: this month in New York) from the ledger. Fills after the month's last closed session
are not read.

```jsonc
{
  "run_id": 1, "month": "2026-11", "from": "2026-11-01", "to": "2026-11-30", "closed": true,
  "months": ["2026-12", "2026-11"],   // the run's months with a ledger session, newest first
  "sessions": 10, "first": "2026-11-16", "last": "2026-11-30",
  "start_usd": 95000, "end_usd": 95191.91, "deposits_usd": 0, "withdrawals_usd": 0,
  "flows_note": "A paper pot has no deposits or withdrawals.",
  "pnl_usd": 191.91, "realized_usd": -34.56, "dividends_usd": 0, "held_change_usd": 226.47,
  "fees_usd": 0, "bought_usd": 15328.21, "sold_usd": 3177.24,
  "spy_ret": 0.012, "same_spy_ret": 0.002, "same_spy_usd": 190.0,
  "check": { "reconciles": true, "diff_usd": 0 },   // end - (start + deposits - withdrawals + pnl)
  "breaks": [],                                     // sessions whose start value is not the previous close
  "cash_check": { "start_usd": 95000, "end_usd": 82848.94, "expected_end_usd": 82849.03, "diff_usd": -0.09 },
  "fills": [ { "ts": "...", "filled_at": "...", "session": "2026-11-18", "rule": "trend_momentum", "symbol": "XOM",
               "side": "buy", "qty": 10, "px": 120.5, "value_usd": 1205, "fees_usd": 0, "order_id": "kb...", "reason": null } ],
  "corporate_actions": [ { "ts": "...", "session": "...", "type": "split_booked", "symbol": "XYZ", "detail": "..." } ]
}
```

With no closed session in the month: `sessions: 0` and nulls. The cash check is information: the paper venue's
own fees and rounding move cash by cents that no fill carries.
