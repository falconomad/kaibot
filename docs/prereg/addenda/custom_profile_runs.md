# Pre-registered addendum: replays and paper runs of Custom profiles (family `custom`)

- **Ticket:** M38 B5, issue #1909 (decision 31 G6, G7, guardrail 6). Backend-quant, 22 Dec 2026.
- **Status:** frozen when committed. Append-only: a later change is a new section `## Amendment n` at the end.
- **Committed before the first run** of any Custom configuration: the engine reads these settings only from the code of
  #1909 and migration 0107.
- **What it does not change:** any rule's pre-registration, construction, marks or verdict; decision 25; gate v3; the
  hard ceilings of every other run.

## 1. What a Custom configuration is

One of two registered rules, `trend_momentum` or `mom_12_1_band`, with the owner's own values for these settings and
no other: at most N stocks (1 to 50), buy from the top 5 to 50%, keep while in the top 5 to 100% (never less than the
buy band), size per stock 0.05 to 1% of the pot per ATR, weekly or monthly, the market filter, the trend exit, the
book's limits (`gate.CUSTOM_PAPER_CEILINGS`), the S&P 500's sectors and a never-hold list. Weekly means the rule's
Wednesday; monthly means the first session of the month. The rule still resizes only in even weeks. With
`mom_12_1_band` every setting not chosen has the value the dashboard shows, not that rule's registered one. The
configuration is the owner's choice, not a hypothesis of the programme.

## 2. The replay of each saved version

- `python -m kaibot.evaluation.profile_trials`: the engine's decision core with SimBroker (`engine/daily.run_daily`), the
  point-in-time S&P 500, cost model v2, 15:50 fills where minute prices exist, gate v3's research window only. The
  hold-out is never opened for a Custom configuration.
- One trial row per version: `strategy` `custom_profile_<id>`, `family` `custom`, `variant` `config_replay`,
  `n_trials` 1. No other family counts it, and it is outside the three-a-month budget of rule tests.
- Not simulated, and said with the result when set: the daily loss cap, the run end and the live nets.
- Sectors are today's sector of each stock; a past member without one is left out and counted in the row.

## 3. How a result is read

It is labelled "Custom paper run: not tested". It has no verdict, is never a pass, never evidence for or against a
registered rule, and never starts a paper experiment (decision 25).
