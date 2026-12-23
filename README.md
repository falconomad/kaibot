# kaibot

**A paper-trading experiment for US stocks, built to find out honestly whether a simple rule works.** Kaibot runs
one weekly rule on an Alpaca **paper** account, journals every decision before it acts, and reports the result after
costs against SPY. It does not day-trade, it handles no real money, and it promises no return.

> **Status (December 2026).** The one live rule, `trend_momentum`, **failed its pre-registered test (Gate B)** and
> runs on paper as a labelled **experiment** until 31 Jan 2027, when the owner reviews it
> ([decision 22](docs/decisions/22_owner_decisions_4_dec.md), [decision 23](docs/decisions/23_owner_research_decisions.md)).
> It exists to measure tracking, fills and stops, not to show a profit. No rule has passed the gate so far. Paper
> only: the broker's base URL is fixed to Alpaca's paper endpoint, and no live path is planned before a rule passes
> the gate.

## What it does
- **One weekly rule on daily closes.** Trend-filtered momentum on the S&P 500: once a week (Wednesday) it ranks
  stocks by the steadiness of their 90-day trend, buys from the top while SPY is above its 200-day average, and
  sells names that drop out of the top fifth, close below their 100-day average or make a one-day move above
  15%. Holdings last days to weeks.
  Construction, frozen before the first run: [`docs/prereg/trend_momentum.md`](docs/prereg/trend_momentum.md).
- **Orders near the close.** Decisions read data up to the previous close only (point-in-time). Orders are day
  market orders sent between 15:50 and 15:57 ET through `BrokerAdapter` to Alpaca paper. This rule has no
  protective stop at the broker: it sells by its own list, near a close.
- **Sizing and limits are not the rule's.** Position size, caps and the run's drawdown line come from the level
  (Steady / Balanced / Hunter) and the hard ceilings in `src/kaibot/risk/`; a user setting can only tighten them.
- **No model trades.** No LLM sets a price, size, stop or exit. The intraday rules and the agent room of the first
  design are retired and off the live loop (`config/profiles.yaml`, `intraday.enabled: false`).

## The honesty gate
A rule may trade on paper only after it is written down and tested the same way every time:
- **Pre-registration** in [`docs/prereg/`](docs/prereg/) before its first run; changes are dated amendments.
- **Every test counts.** Each run is a `trial` row, and the pass mark corrects for every idea tried
  ([decision 16](docs/decisions/16_gate_v3.md), [decision 18](docs/decisions/18_gate_v3_1.md),
  [decision 21](docs/decisions/21_reruns.md)).
- **One engine for test and live.** Go/no-go numbers come only from the live engine's decision core run against
  `SimBroker`; there is no second simulator ([decision 15](docs/decisions/15_engine_v3.md)).
- **A hard bar.** The book must beat SPY's total return outright over the judged period, also at doubled costs
  ([decision 24](docs/decisions/24_b2_beat_spy.md)). A rule that fails stays off, or runs only as a labelled,
  dated paper experiment.

## Fail-safes
From the inside out (details: [`docs/ops/failsafe.md`](docs/ops/failsafe.md)):
- a **journal** written before every order, and a start that is refused, or runs "reducing only", when the engine
  cannot trust its state;
- an **engine lease with a fencing token**, so two engines can never trade at once;
- a **watchdog** process that cancels open buys and raises the alarm when the heartbeat stops;
- a **dead-man** in the database that does the same when the whole machine is off or offline;
- **alarms** that reach the owner off the machine.

**While the engine is dead, nothing sells or stops the shares it holds.** The rule's sales and the line that ends the
book run only inside the engine, and the watchdog and the dead-man place no stop for a rule without one. There is no
new risk, but the held shares move with the market until the engine is back or the owner sells at Alpaca by hand. A
rule that was pre-registered with a stop has it resting at the broker; the watchdog and the dead-man then put a missing
one back.

## The dashboard
`apps/web` (Vite, React, TypeScript, installable on a phone) shows the pot against SPY and cash, holdings and
closed trades, every decision and why, the gate's verdicts, the engine's health, and the controls: pause, flatten
and stop, and the level. It is private: one owner, one paper pot. There are no other users today.

## Decisions
The why behind all of the above is in [`docs/decisions/`](docs/decisions/), in particular decisions 15 to 24 (engine
v3, gate v3 and v3.1, the book stop, the judged fill, re-runs, and the owner's decisions of 4 and 8 Dec 2026).
Documents 01 to 14 describe the first, intraday design and are kept for history.

Not investment advice. Nothing here is an offer to manage anyone's money.

## Repo map
| Path | What |
|---|---|
| `src/kaibot/` | engine packages: `ingest`, `features`, `strategies`, `agents`, `risk`, `broker`, `engine`, `evaluation`, `replay`, `common` |
| `apps/web` | Vite + React + TS dashboard |
| `config/` | `profiles.yaml` (levels, the live rule, tighten-only limits), `sources.yaml` (free sources + request budgets) |
| `docs/prereg/` | the pre-registration of every rule, written before its first run |
| `docs/research/` | data-source and strategy-evidence reports, engine v3 research, published results |
| `docs/decisions/` | numbered decision records (15 onward: the current engine and gate) |
| `docs/ops/` | running the engine, fail-safes, drills, releases |
| `docs/debate/` | every team agent's position and rebuttal memo |

## Quick start
```bash
uv sync --locked        # uv.lock: the one locked dependency set (see docs/ops/hygiene.md)
uv run pytest -q
cp .env.example .env   # fill in free keys; paper keys only
```
