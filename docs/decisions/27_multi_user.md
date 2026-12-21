# Decision 27: one plan for other users (replaces M6 and decision 13's precondition; consolidates M6, M13, M29)

- **Status:** **Proposed** by Product on 12 Dec 2026 (audit 4, finding P-2, #1260). **The owner accepts or amends
  it in January**, which is when decision 22 row 12 ("read-only viewers or a pot per person, and the data
  licences: decide in January") falls due. Sections 2 and 3 are the owner's to take; section 4 (one milestone, no
  duplicates) is backlog housekeeping that Product does now, because it holds whatever she decides.
- **Amended by the owner on 14 Dec 2026, 21:13 Berlin (#1276, option C): never offer pots to others.** Invited
  people only watch the owner's run (step A). Step B (a member's own paper pot, a member's paper account) is **out
  of scope**, so Alpaca Connect is not needed for members and no lawyer's opinion is commissioned for this shape.
  Section 0 below says what this changes; where the sections after it still describe step B, section 0 applies.
- **Supersedes:** the draft precondition of `13_multi_user_launch.md` ("only after the engine passes the M4
  go/no-go bar") and the M6 milestone. Decision 13's list of what other users need stays valid as a checklist.
- **What it changes:** nothing in code, configuration or the live engine. It names the product for invited users,
  states the gates in order, and leaves one milestone for the build work.
- **Related:** decision 26 (what will not be built), decision 25 (strategy builder, which also waits for tenancy),
  #1276 (owner decision: the lawyer), #1261 (Alpaca Connect's conditions on #480 and #479; section 6, checked
  against Alpaca's pages on 14 Dec 2026).

## 0. The owner's decision of 14 Dec 2026 (#1276)

Owner, 14 Dec 2026 ([comment 7712509730](https://github.com/falconomad/kaibot/issues/1276#issuecomment-7712509730)):
"**C, never offer pots to others.** Invited people only watch the owner's run. No lawyer's opinion needed for that
shape; multi-user stories that give others a pot are out of scope."

| Before | Now |
|---|---|
| Step A (viewer), then step B (own paper pot) | **Step A only.** Step B is out of scope, not deferred |
| Members connect their own Alpaca paper account by Alpaca Connect (#480) | **Out of scope.** No member pots and no member paper accounts, so Alpaca Connect is **not needed for members**. Section 6 is kept as research for the record; the owner's Connect steps there are not needed |
| A worker per member account (#479), member runs in every table (#478's carried-over line), "consent before a run can start" (#91), "revokes broker access" (#90), "engine health per customer" (#92) | **Out of scope** for members. The single owner's run is the only run. #478's access rules and #477 fencing still protect the owner and the viewer screens |
| The lawyer's opinion before any build work (#84) | **Not commissioned** for the viewer-only shape (the owner's words above) |
| Named positions on the viewer screen "only if the lawyer's answer allows it" | **Stay off**: with no opinion, viewers see aggregate figures only (decision 26 row 9; audit 4 P-3 on section 86 WpHG). Turning them on would need the opinion first, which is the owner's call |
| Real money for anyone but the owner | Unchanged: excluded (decision 26 rows 8 and 12) |

The M13 and M29 issues that assumed member pots carry the comment "out of scope by owner decision #1276"; they are
not closed. Gates for step A in section 3 are unchanged.

## 1. Why one record

Three milestones each described "other users": M6 (draft, 10 stories #84-#93), M13 (#475-#487, the engine audit's
stage 4) and M29 (#895, #896, January). Four M6 stories duplicated M13 tickets. M6 and decision 13 required a
passed M4 bar, which no rule has met: the only live rule failed Gate B and runs as an experiment to 31 Jan 2027.
Meanwhile the January plan already lists invited users. Without one record, a team picks up #478 or #480 in
January because it is the next open story, while nobody has decided what an invited user gets and the legal
question is open.

## 2. What an invited user gets (for the owner)

**Proposal: "a paper lab that shows an experiment honestly", not "an engine that passed".** Two steps, each with its
own gate:

| Step | What the member gets | What it is not |
|---|---|---|
| **A. Viewer** | A private, read-only view of the owner's run: the pot against SPY and cash, the gate's verdicts, the experiment label and end date on every screen. No commands. Named positions only if the lawyer's answer to question 2 allows it (decision 26 row 9); until then aggregate figures only | Not a pot, not advice, not a signal service |
| **B. Own paper pot** | Her own Alpaca **paper** account, connected by Alpaca Connect (OAuth, paper scope), running the same rule as the owner's, labelled "Experiment: failed its test" with its end date | Not real money, not a rule that passed, not a promise |

Both steps: by invitation only, at most about 10 people, free, EU residents only (no US persons), consent and
risk text before the first screen (#91). Real money for anyone but the owner stays excluded (decision 26 rows 8
and 12).

## 3. The precondition, restated (for the owner)

Decision 13's "only after the engine passes the M4 go/no-go bar" is **replaced** by the gates below. The proposal
lifts the passed-gate condition for **paper** steps A and B, because the product named in section 2 is honest about
the failed test, and keeps it, stricter, for anything with money.

| Before this | Needed first |
|---|---|
| Any build work for step A starts | This record accepted; the owner's decision on the lawyer (#1276): **taken 14 Dec 2026, option C**, no opinion commissioned for the viewer-only shape (section 0) |
| **Step A, viewer** goes live | #895 (owner's second factor for commands, a licence line per data source, the stray account settled); #896 (what a member sees, with cross-member tests); the experiment label on every member screen |
| ~~**Step B, own paper pot** goes live~~ **Out of scope (#1276, section 0)** | Kept for the record: the lawyer's written answers to questions 1 and 2; Alpaca's Connect application accepted for paper, and its written answers on invited members' paper accounts and on showing derived data on file (#1261; conditions and the owner's steps in section 6); M13's conditions before a second user of any kind: #478 tenancy, #479 worker per account, #477 fencing, #480 OAuth, the order-rate and exposure kill switches fired deliberately; consent and terms (#91); privacy (#90) |
| Charging money | A company; Alpaca's written approval for a commercial app; pricing only if the owner chooses to charge (#93) |
| Real money for anyone but the owner | Out of scope of this record: a rule that passed the gate, a written opinion, a licence or licensed partner, Alpaca live approval, licensed data (decision 26 rows 8 and 12) |

## 4. One milestone, ordered work (Product, now)

- **M13 "Server and multi-user paper" is the one build milestone.** M29 keeps its January items (the cloud dry run
  and #895/#896, which are step A's gate). M6 is closed; nothing in it is deleted.
- **Duplicates closed into M13** (each closed as not planned, with a comment naming its replacement; any acceptance
  line the M13 ticket lacked is carried over in a comment on that ticket):

  | Closed | Kept | Carried over |
  |---|---|---|
  | #86 data separation | #478 tenant column and row-level security | tests include hand-crafted requests; every run, trade, config, report and command row carries the member id |
  | #87 broker connection | #480 Alpaca OAuth, paper, tokens in Vault | no withdrawal rights; disconnect revokes access and stops that member's worker |
  | #88 worker per customer | #479 signals once, worker per account | each worker has its own limits, heartbeat, watchdog and kill switch; one lease per account |
  | #89 hosting | #475 Linux server build (and M29's cloud items) | cost estimate per N members; any paid service approved by the owner first |

- **Moved, not closed:** #84 (regulatory position) to M29, first in order; #85 accounts and roles, #90 privacy,
  #91 terms and consent, #92 admin view, #93 pricing (optional) to M13.
- **Order of work:** (1) #84 with the owner's #1276; (2) #895, then #896 (step A); (3) M13 in this order: #477
  fencing, #478 tenancy, #85 accounts and roles, #480 OAuth, #479 worker per account, #91 consent, #90 privacy, #92
  admin view, #476 phone alerts, #487 large-transaction approval; #93 only if the owner chooses to charge. #475 runs
  with the cloud move, independently.
- **No M13 story for step B starts** before the step's gates in section 3 except as design notes; #478 and #477 may
  start once this record is accepted, because they also protect the single owner.
- **Since 14 Dec 2026 (#1276):** #480 (OAuth), #479 (worker per account) and the member-pot parts of #478, #90, #91
  and #92 are out of scope and leave the order of work; their issues stay open with the comment "out of scope by
  owner decision #1276" until Product re-scopes or closes them.

## 5. Open for the owner when accepting

1. Step A only, or A then B? **Answered 14 Dec 2026 (#1276): step A only; B is out of scope.** A in February if
   #895/#896 are done.
2. Named positions on the viewer screen: **off** (no opinion is commissioned, section 0); aggregate figures only.
3. The number of invited members (proposal: at most 10) and EU-only.
4. Confirm that the passed-gate precondition is lifted for paper and kept for money (section 3).

## 6. Alpaca Connect's conditions (checked by Product on 14 Dec 2026, re-checked 21 Dec 2026, #1261)

> **Not needed for members (owner decision #1276, 14 Dec 2026).** Member pots and member paper accounts are out of
> scope, so Kaibot does not register a Connect app and the owner's steps below are not to be done. The research is
> kept for the record, in case the owner ever reopens step B by a new decision.

Step B places paper orders in other people's Alpaca accounts. Alpaca allows that only through **Alpaca Connect**, its
OAuth programme. What Alpaca's own pages say today (each page read on 13-14 Dec 2026; "modified" is the page's own
date). Research, not legal advice; where a page is silent, the row says so.

| Topic | What Alpaca says | What it means for Kaibot | Source |
|---|---|---|---|
| Who may build | "Non-registered firms, individual developers, and fintech companies can all build on Connect." Apps can serve every Alpaca user, international accounts included | A solo developer without a company may apply | [Alpaca Connect](https://alpaca.markets/connect) |
| Registration | Register before using the APIs; all clients authenticate with OAuth 2.0. Steps: Alpaca dashboard, Alpaca Connect page, "My Developed Apps", submit the app; Alpaca's team **reviews** the application, issues a Client ID and Client Secret, and e-mails to finish the process | Registration is a review, not a form. Nothing for members can be built against real accounts until it is done | [About Connect API](https://docs.alpaca.markets/us/docs/about-connect-api) (modified 21 Oct 2026); [Registering Your App](https://docs.alpaca.markets/us/docs/registering-your-app) (modified 24 Nov 2026) |
| Approval and listing | "After review your app is approved and listed in Connect"; apps go on the Connect Marketplace "once they are approved by Alpaca Compliance" | Ask for the app to stay **unlisted** (invited members only); the pages do not say whether that is possible | same two pages |
| Paper vs live | "To allow live trading for other users, the app needs to be approved by Alpaca." Paper: "Build and test against paper accounts using the same OAuth flow." The pages do **not** say whether other people's paper accounts may connect before approval | Kaibot asks only for paper. Whether an approved, paper-only app is enough for invited members is a question for Alpaca (owner step 3) | [About Connect API](https://docs.alpaca.markets/us/docs/about-connect-api); [Alpaca Connect](https://alpaca.markets/connect) |
| Paper scope in the consent | `env=paper` makes the consent screen ask for a paper account only; without it the user is asked for a live **and** a paper account. One token covers one live, one paper, or one of each; each further paper account needs its own consent | Kaibot always sends `env=paper` (#480); a live account can then never be in the token | [Using OAuth2 and Trading API](https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api) (modified 2 Mar 2026) |
| Scopes | `account:write` (account settings, watchlists), `trading` (place, cancel, change orders), `data` (Data API); read-only by default | Ask for `trading` only; no `account:write`, no `data` (members' figures come from their own account reads) | same page |
| Commercial use | An app that makes money in any way (ads, in-app purchases, fees) must say so in the application and receive Alpaca's **written approval**; it may not imply it was made by Alpaca | Apply as **non-commercial**. Charging (section 3, "Charging money") needs a new written approval first | [About Connect API](https://docs.alpaca.markets/us/docs/about-connect-api) |
| Secrets | Never expose the client secret or access tokens publicly; handle tokens with good practice | Client secret and member tokens only in Vault (#480); never in the repository, issues or logs | same page |
| Streams | "Most users can have only 1 active stream connection"; a second app gets error 406, "connection limit exceeded" | No stream per member: poll orders and positions on the member's account (#479). The order-update stream of #1396 is for the owner's own account only | [Using OAuth2 and Trading API](https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api) |
| Rate limit | Trading API: "200 requests per minute, per account"; over it, HTTP 429; raised only on request by e-mail. Nothing specific to OAuth apps | Each member's worker has that member's own 200 a minute; the worker polls well below it and backs off on 429 | [Alpaca support: usage limit](https://alpaca.markets/support/usage-limit-api-calls) |
| Market data | Free Basic plan: IEX only, 30 websocket symbols, 200 historical calls a minute, no historical data from the latest 15 minutes. Algo Trader Plus: $99 a month, all US exchanges, 10,000 calls a minute. Trading API plans are for "individual traders ... building a personal trading app"; businesses that integrate Alpaca use the Broker API tiers. The pages say nothing about showing data to other users | Decisions run on Kaibot's own daily data; no close or figure from the owner's plan is shown to members until Alpaca answers in writing (owner step 4) | [About Market Data API](https://docs.alpaca.markets/us/docs/about-market-data-api) (modified 24 Nov 2026) |
| Token lifetime and revocation | Not stated on the Connect or OAuth pages | Treat every token as revocable at any time: a 401 stops that member's worker and asks the member to reconnect (#480) | none found |

**Re-checked on 21 Dec 2026 (#1261), nothing in the table changed.** The pages' own dates are the same (About Connect
API 21 Oct 2026, Registering Your App 24 Nov 2026, Using OAuth2 and Trading API 2 Mar 2026, About Market Data API
24 Nov 2026). Two points the table now records more exactly:
- About Connect API carries its conditions under a heading **"Terms of Access and Use"**: create the app in the
  dashboard's Alpaca Connect tab; an app that makes money "must disclose it in the registration form and receive
  written approval"; live trading for other users "needs to be approved by Alpaca"; approved apps "are published on
  the Alpaca Connect Marketplace once they are approved by Alpaca Compliance". That is the whole of Connect's own
  terms; there is no separate Connect agreement on the pages.
- The [Alpaca Connect](https://alpaca.markets/connect) page links only to Alpaca's general Terms of Service and
  disclosures, and does not say which of them bind a Connect app. That would be a third question to Alpaca if step B
  is ever reopened. Token lifetime and revocation are still not documented.

**Not re-checked:** the audit's partner data plan prices ($500-$2,000 a month, Broker API); they matter only if
Kaibot ever became a Broker API business, which decision 26 excludes.

### The owner's steps, in plain words

Only you can do these: they are made in your name with Alpaca. None of them costs money. Do them in January, after
you accept this record and before any step B build work (section 3).

1. **Log in to your Alpaca account** in a browser and open the **Alpaca Connect** page in the dashboard, then the
   tab **My Developed Apps**.
2. **Submit the app.** Name: Kaibot. Describe it as: "non-commercial, paper trading only, for at most about 10
   invited people in the EU, free, no ads, no fees; it places paper orders for each member from their own paper
   account; no live trading." Answer **no** to making money. Give the redirect address that Backend names in #480
   (the dashboard's sign-in return page). Do not ask to be listed on the Marketplace.
3. **Wait for Alpaca's e-mail.** Alpaca's team reviews the application and writes to finish the process. When it
   arrives, put the **Client ID and Client Secret straight into the secrets folder on your Mac** (the same way as the
   paper keys); never paste them into a chat, an issue or a file in the repository. Tell Product "Connect app
   approved" (or what Alpaca asked for) on #1261.
4. **Ask Alpaca two questions in writing**, by reply to that e-mail or to the contact on the Connect page:
   > We are registering a non-commercial Connect app, paper only, for at most about 10 invited users. (a) May
   > invited users connect their own **paper** accounts to our app once it is approved, without live-trading
   > approval, and can the app stay unlisted? (b) Members' orders would use their own OAuth token. May we show
   > invited members daily closing prices, or figures derived from them (a ranking, a return against SPY), that come
   > from our own market-data plan, or must each member's figures come only from their own account? If a different
   > plan is required, which one?
5. **Paste Alpaca's answers on #1261** (no codes or keys). Product then updates this section and the gates in
   section 3; #1261 closes when both answers are on file.

If Alpaca says no to (a), step B waits; step A (viewer) does not need Connect at all. If Alpaca says no to (b), members
see only figures from their own accounts, which is already the plan.

## References

Audit 4 combined report sections 5-7; product note `audit4/P_product_benchmark.md` P-2, P-3, P-4, sections 7.2, 9,
10; decisions 13, 22 (row 12), 25, 26; issues #84-#93, #475-#480, #487, #895, #896, #1260, #1261, #1276.
