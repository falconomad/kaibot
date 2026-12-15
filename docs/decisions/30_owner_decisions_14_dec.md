# Decision 30: the owner's answers of 14 Dec 2026 (audit 4's open owner decisions, decision 25, the native app)

- **Status:** **taken by the owner** on 14 Dec 2026 at 21:13 Berlin, in chat with Product, and recorded by Product
  on each issue (#1273, #1274, #1275 and #1276 are closed with her answer; #1468 carries her approval). This record
  writes them down and says where each one is carried out. It decides nothing itself.
- **What it does not do.** It changes no code, configuration, risk limit, live setting or pre-registration, and
  logs no trial row. Paper only, as everywhere. Where an answer needs work, the issue that does it is named and
  follows its own rules (tests first, two keys where they apply, merges outside market hours).

## 1. The answers

| # | Subject | The owner's answer | Where it is carried out |
|---|---|---|---|
| 1 | What the 31 Jan 2027 review judges (#1273; audit 4 R-2, S-6, R-3, R-8) | **B + C + D.** The review judges whether the live book tracked its own test and stayed inside its risk lines (drawdown, cash, exposure); SPY stays on every page as a comparison, not pass/fail. Rules tested after the review name one primary hypothesis. B2 gets a drawdown ceiling (1.1 × SPY's) | Decision 24 section 8 (amendment 1); `experiment_verdict_template.md`; #1288 (the review); #1475 (primary line required); #1247 (B2's drawdown in the gate code) |
| 2 | A second pair of eyes before order-path code reaches the Mac (#1274; audit 4 O-2) | **A now, B in January** | Section 2 below; #1473 (M29) |
| 3 | The agents' database access (#1275; audit 4 O-3) | **A, keep the current access.** The risk is accepted; revisit at the January cloud move | Section 3 below |
| 4 | A lawyer before any second user gets a pot (#1276; audit 4 P-3) | **C, never offer pots to others.** Invited people only watch the owner's run | Decision 27 section 0; the M13 and M29 issues that assumed member pots carry "out of scope by owner decision #1276" |
| 5 | Decision 25's "both versions" (which rules may run as a paper experiment) | **Only rules that PASS their test may run as a paper experiment** | Decision 25 (status, section 2 point 6, section 4, section 6); #1474 |
| 6 | The native app (decision 29, M33) | **Claude starts it before 10 Jan 2027 and leaves her a clear guide** | Decision 29 status; milestone M33's description |
| 7 | The research runner may run the rule tests (#1468) | **Approved**: `kaibot.evaluation.rule_tests` on its weekday schedule (the `ops/runner/allowed.yaml` change) | Section 4 below; #1468 merges after #1458 when green |

## 2. A second pair of eyes (#1274): accepted for v1, then the agents' own identity in January

Owner ([comment 7712509029](https://github.com/falconomad/kaibot/issues/1274#issuecomment-7712509029)): "**A now,
B in January.** Accepted in writing for v1 while the account is paper only; in January agents get their own GitHub
identity and the owner's approval is required on the sensitive paths (engine order path, broker, risk gate, release
scripts, workflows)."

- **Accepted risk, in writing, until January.** Today one GitHub login writes, approves and merges every change, and
  the release then runs on the Mac next to the paper keys; main requires no approval and `CODEOWNERS` enforces
  nothing. A misled agent session could weaken a check, pass every test and ship. The owner accepts this for v1
  **only while the account is paper only**.
- **January (#1473, milestone M29), before the cloud move and before anyone else gets an account:** the agents get
  their own GitHub identity (a GitHub App or a separate machine user, never Admin), and main's ruleset requires the
  owner's approval on the sensitive paths only (engine order path, broker, risk gate, release scripts, workflows),
  through `.github/CODEOWNERS` (`docs/ops/github_identity.md` steps 2 and 3). Everything else keeps merging as
  today. Creating the identity and switching the ruleset on are the owner's steps.
- **This reverses decision 24 section 7 row A7** ("(b) no: one identity; #840's second half is dropped") from
  January on.
- **No real money before B.** The accepted risk does not extend to real money or to anyone else's keys on that
  machine: those need B first (audit 4 O-2).

## 3. The agents' database access (#1275): kept, risk accepted

Owner ([comment 7712509354](https://github.com/falconomad/kaibot/issues/1275#issuecomment-7712509354)): "**A, keep
as is.** Agent sessions keep the current database connection; the risk is accepted and recorded. No key rotation
planned for this. (Revisit at the January cloud move.)"

- **The accepted risk.** The connection agent sessions use is the database superuser: a session could read the paper
  trading keys in the database vault and change production tables. No one has misused it; the risk is a session
  talked into one query. Alpaca paper keys cannot be limited in scope.
- **What still holds.** Agents read production with SELECT only; migrations are written in `migrations/` and applied
  by Product with the owner's OK; agents never read a secret, and keys live only in the owner's secrets folder on the
  Mac. These are working rules, not a technical barrier.
- **Revisit at the January cloud move** (milestone M20/M29): the read-only connection without vault access and the
  dead-man's copy of the keys in the cloud's secret store (options B and C of #1275) come back to the owner then.
  No key rotation is planned for this risk (decision 24 row A9's December rotation is a separate step).

## 4. The rule tests on the research runner (#1468)

Owner ([comment 7712510082](https://github.com/falconomad/kaibot/pull/1468#issuecomment-7712510082)): "yes, the
research runner may run kaibot.evaluation.rule_tests on its weekday schedule (allowed.yaml change)."

- This is the owner's word that `ops/runner/allowed.yaml`'s header asks for ("a change to it widens what Product can
  run on the owner's Mac: it needs the QA-Ops key and the owner"); #1468 carries the QA-Ops key. It approves exactly
  #1468's entry: `kaibot.evaluation.rule_tests`, heavy, 120 min, `--max` 1 to 3, no `env`, no `writes`, no lease, no
  engine, and the five weekday `rule-tests-*` queue entries. A later widening needs the owner again.
- The runner's documentation (`docs/ops/research_runner.md`, the allowed-scripts table) gains the row with this
  approval in QA-Ops's folder, with #1468.
- Every rule test still logs its `trial` row and counts against the user's 3 tests a month (decision 25).

## References

Issues #1273, #1274, #1275, #1276, #1468, #1247, #1242, #1288, #1473, #1474, #1475; audit 4 findings R-2, R-3,
R-8, S-6, O-2, O-3, P-3; decisions 23, 24, 25, 26, 27, 29; `docs/ops/github_identity.md`.
