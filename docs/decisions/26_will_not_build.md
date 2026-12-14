# Decision 26: what Kaibot will not build

- **Status:** **Proposed** by Product on 12 Dec 2026 (audit 4, finding P-6, #1263). **The owner accepts or amends
  it**; until she does, every row below is Product's standing default for stories, reviews and merges, because each
  row restates or follows from a rule that already binds (`CLAUDE.md`, decisions 15 to 24) or from an open legal
  question (P-3, #1276).
- **Source:** audit 4's combined report, section 5 "Must not be built", and the product note
  `audit4/P_product_benchmark.md` section 7.4 (sources read on 12 Dec 2026; regulatory points are research, not
  legal advice).
- **What it changes:** nothing in code, configuration, limits or the live engine. It is a list Product checks a
  story and a pull request against before work starts and before a merge.
- **How a row is lifted:** only by a later decision record that names the row, says why, and is taken by the owner.
  A story, a pull request or an agent's message never lifts a row. Rows marked "until" end on the named event and
  a decision record that says so.

## 1. Why a list

The market's pull in 2026 is toward exactly what Kaibot's rules exclude. Robinhood, Interactive Brokers, eToro and
Public gave LLM agents order access; Alpaca markets "Agentic Trading" and an MCP server; an Alpaca paper connector
with order tools already exists in the owner's workspace. One convenience pull request that lets a chat place an
order would bypass `BrokerAdapter`, the journal and the fencing lease in one step. Writing the list down makes the
answer the same every time, and makes a request to cross it visible as a decision, not a story.

## 2. The list

| # | Kaibot will not build | Why | Lifted by |
|---|---|---|---|
| 1 | **A chat, agent or LLM that places, sizes, prices, stops, exits or cancels orders**, including an MCP or connector tool with order rights inside the product path | `CLAUDE.md` rule; FINRA's 2027 oversight report lists "no access to trading systems" as a guardrail for AI agents; IBKR warns its own agents "may submit unintended orders". Agents return `agents/contracts.py` models and can only veto or downgrade | never (a project rule) |
| 2 | **A strategy marketplace, copy trading, leaderboards** or renting out rules | BaFin attributes the activity to the platform (portfolio management or broking); QuantConnect closed its own marketplace because selection overfits; hidden logic sold on win rate is the pattern to avoid | never without a licence and a new decision |
| 3 | **An "optimise" button, parameter sweeps for users, or unlimited backtests** | Each run is a `trial` row and the gate corrects for every idea tried (decisions 16, 21); unlimited runs make the gate unpassable or, if not counted, meaningless. The strategy builder gets a counted test budget instead (decision 25) | never |
| 4 | **Storing a user's raw broker keys** | Failure history (3Commas, Dec 2022); Alpaca Connect (OAuth) exists and can be restricted to paper (#480) | never |
| 5 | **Options, crypto, leverage, short selling, intraday rules** on the live path | Standing rules (`allow_short: false`, no leverage, intraday retired in M10 1.19); the cost arithmetic of audit 1; even Composer, a licensed broker-dealer, dropped crypto and closed options to new customers in 2026 | a decision record per item, after a rule has passed the gate |
| 6 | **Users' own code running on the server** | Sandbox and liability; a constrained rule grammar gives the same value (decision 25) | never |
| 7 | **A TradingView webhook or any inbound order endpoint** | A second, unjournalled order path; audit 1's "three order paths" lesson. Every order starts in the engine's decision core and goes through `BrokerAdapter` | never |
| 8 | **Real money for other people on an operator-run rule** | Automated portfolio management needs authorisation in Germany (section 32 KWG / section 15 WpIG); unlicensed it is a criminal offence (audit 1) | until a written legal opinion and a licence or licensed partner (#1276, #84) |
| 9 | **A public page with named positions or "signals"** | Possible notice duty under section 86 WpHG for public strategy recommendations | until the lawyer answers (#1276) |
| 10 | **Tax-loss harvesting, "advice" wording, performance promises** | Advice needs a licence; the honesty rule: results are shown after costs against SPY, never promised | never for promises; harvesting only with a licence to advise |
| 11 | **Native store apps** (App Store, Play) | Store rules need a company (D-U-N-S); the installable web app covers the owner (audit 4 area M). **Building** a native app for the owner's own devices is lifted by decision 29 (`29_native_app.md`, owner 12 Dec 2026); publishing to a store stays here (the owner: never) | until a company exists (stores); building: decision 29 |
| 12 | **A real-money order path of any kind** (live keys, live base URLs, code around `BrokerAdapter`) | `CLAUDE.md` rule; decision 15: a failed rule never trades real money | until a rule passes the gate and the owner records her go/no-go (audit 4 roadmap stage E) |

## 3. How Product applies it

- **Stories.** A new story that would build a row is not written as a story; Product answers with this record's row
  and, if the ask came from the owner, puts it to her as a decision.
- **Reviews and merges.** Before merging, Product checks the file list: a new order path, a new tool with order
  rights, a new inbound endpoint, or a stored broker secret stops the merge whatever the checks say.
- **Agents.** The team agents' rules already forbid rows 1, 7 and 12; this record adds the product rows (2, 3, 6,
  9, 10, 11) to what a team stops and reports instead of building.
- **Workspace tools.** Order tools that exist for research or operations (for example a paper broker connector in
  the owner's chat) stay outside the product: no code in this repository calls them.

## 4. What this does not decide

- It does not decide what an invited user gets (decision 27, #1260) or what the lawyer is asked (#1276).
- It does not retire anything that exists: everything on the list is absent from `main` today (rows 1, 7 and 12
  are enforced by the existing rules; rows 2 to 6, 8 to 11 have no code).

## References

Audit 4 combined report section 5; product note `audit4/P_product_benchmark.md` sections 6.2, 7.4, 8.2, 9;
`CLAUDE.md`; decisions 15, 16, 21, 22; issues #1263, #1262, #1260, #1276, #480, #84.
