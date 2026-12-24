# Decision 32: when the engine is dead, the held shares ride (interim)

- **Status:** interim, owner's choice open. Product decided on 23 Dec 2026 to write down and test what the code does
  today (option a), and asks the owner whether something should act after a long silence (option b).
- **What this record changes by itself:** the documents and the weekly drill. No safety code, limit or migration.
- **Applies to:** the paper account. Before real money this question must be answered.

## What happens today

When the engine stops answering while the market is open:

1. The watchdog (after 90 seconds, on the same Mac) and the dead-man (after 3 minutes, in the database, also with the
   Mac off) cancel every open buy. Nothing new is bought.
2. Neither sells anything, and neither places a stop. Today's rule, `trend_momentum`, sells by its weekly list and was
   tested without stops, so no stop of it rests at Alpaca.
3. The line that ends the book (13, 21 or 27 % below its peak, by level) is watched only by the engine. It does not work
   while the engine is dead.
4. The held shares therefore move with the market until the engine is back or somebody sells at Alpaca by hand. How the
   book was sized when it was bought limits the loss, but is no bound: about 24 % on a day like 19 Oct 1987.
5. A person is told: the push "kaibo is not running" comes from the database, from 09:30 New York to the close. Outside
   those hours only the dead-man's Healthchecks check says it, if its address is set.

## How it came to this

Until 21 Dec 2026 both fail-safes put a stop 10 % below the last price under every holding of a silent engine. Audit 6
(E36-2, #1539) showed that such a stop stayed for up to a weekend after the engine was back, and sold at market into a
gap although the engine was healthy. #1867 and migration 0094 removed it for rules without a stop. That was a choice of
the engine team; #1539 asked Product to decide, and no decision was written. The documents and the weekly drill went on
promising the stop until audit 8 found it (T9-1).

## The two options

| | (a) As today | (b) Something acts after a long silence |
|---|---|---|
| What | The held shares ride; a person is told | For example: the dead-man sells the book when it falls through its own end line while the engine is silent, or after a set time |
| For it | The rule stays the one that was tested. A short stall never sells the book | A fall while the engine is dead for hours or days has an end, also when nobody reads the push |
| Against it | With nobody at hand the loss has no floor | New code that can sell everything, in the one place nobody watches. A wrong price or a late book could sell a healthy book. It needs its own tests, a second reviewer and a pre-registered line |

QA-Ops' advice: keep (a) while this is paper money, decide (b) before any real money, and make sure that the push really
arrives.

## Held to it by

`tests/drills/drills.py`, "engine dead: held shares ride" (every Sunday), and `docs/ops/failsafe.md`. When the owner
chooses, this record gets her answer and its date, and the drill changes with it.
